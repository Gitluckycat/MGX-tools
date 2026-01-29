#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""因果链驱动的专利技术交底书生成器。"""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from pydantic import Field, PrivateAttr
from metagpt.exp_pool import exp_cache
from metagpt.exp_pool.context_builders import RoleZeroContextBuilder
from metagpt.exp_pool.serializers import SimpleSerializer
from metagpt.llm import LLM
from metagpt.logs import logger
from metagpt.prompts.csair.patent_prompts import (
    PATENT_QUALITY_CHECK_PROMPT,
    PATENT_REPORT_TEMPLATE,
    PATENT_SECTION_PROMPTS,
    PATENT_SLIDING_WINDOW_REFINE_PROMPT,
    PATENT_SYSTEM_PROMPT,
)
from metagpt.tools.libs.editor import Editor
from metagpt.tools.tool_registry import register_tool
from metagpt.utils.csair.base_report_generator import BaseReportGenerator


EXCEL_BASE_COLUMNS = [
    "内容目录",
    "内容目录_说明",
    "示例（few-shot）",
    "MC动作（Prompt）",
]
EXCEL_OPTIONAL_COLUMNS = [
    "1级目录",
    "2级目录",
    "3级目录",
    "4级目录",
    "MC标准建模任务不涉及",
    "关联-3级业务经验",
    "关联-3级算法经验",
]

PATENT_EXCEL_TO_TEMPLATE_PROMPT = """
你是航空工业文档编排专家。请根据以下 Excel 数据构建报告模板。

**列名说明**：
- `内容目录`：目录编号及标题，如 "一. 缩略语" 或 "3.5 现有技术"
- `内容目录_说明`：该目录的说明/要求
- `示例（few-shot）`：示例文本
- `MC动作（Prompt）`：章节写作指令模板
- `1级目录`~`4级目录`：层级信息
- `关联-3级业务经验`、`关联-3级算法经验`：可复用的经验内容

**Excel 数据**：
{excel_data}

**构建规则**：

1. **目录结构**：
   - 中文编号（"一."）转为阿拉伯数字（"1"）作为 key
   - 若 `内容目录` 为空，从层级列获取最深非空层级的值

2. **generation_instruction 构建**（重要）：
   以 `MC动作（Prompt）` 为模板，完成以下处理：

   **占位符替换**：
   - `{{示例}}`、`示例` → 使用 `示例（few-shot）` 列内容
   - `{{内容目录说明}}` → 使用 `内容目录_说明` 列内容
   - `【业务范围】`、`【业务价值】`、`【现有方法】`、`【现有方法的缺陷】` 等 → 使用 `关联-3级业务经验` 列内容
   - `【业务对象捕捉模式】`、`【数据模型实例的上游数据】` 等技术类 → 使用 `关联-3级算法经验` 列内容
   - 若对应列为空，删除该占位符

   **-->|改写| 标记处理**：
   当遇到 `内容-->|改写|` 格式时，表示需要基于前面内容进行改写：
   - 例如：`【现有方法】+【现有方法的缺陷】+示例-->|改写|`
   - 处理方式：先将占位符替换为实际内容，然后转换为：
     ```
     请基于以下内容进行改写：
     [替换后的内容]
     ```
   - 删除 `-->|改写|` 或 `-->｜改写｜` 标记本身

3. **输出格式**：
{{
    "1": {{
    "title": "一级目录标题",
    "subsections": {{
            "1.1": {{
            "title": "子目录标题",
                "requirements": "来自 内容目录_说明",
                "generation_instruction": "处理后的完整写作指令"
            }}
        }}
    }}
}}

**输出要求（严格）**：
1. 仅输出 JSON，不要 Markdown 代码块、不要解释说明、不要多余文本。
2. 必须是严格 JSON：所有键和字符串值都用双引号包裹。
3. 不允许出现：注释、尾随逗号、单引号字符串、未加引号的键。
4. 顶层必须是对象（字典），结构必须符合下方示例。
5. 如果无法生成完整内容，也必须返回结构正确的 JSON。
"""


@register_tool(include_functions=["generate_patent_report"])
class PatentReportGenerator(BaseReportGenerator):
    """专利技术交底书生成器（基于因果链骨架）。"""

    editor: Editor = None
    llm: LLM = None
    report_template: Dict = Field(default_factory=lambda: json.loads(json.dumps(PATENT_REPORT_TEMPLATE)))
    _leaf_sections_cache: Optional[List[Tuple[str, Dict]]] = PrivateAttr(default=None)

    def __init__(self, **data):
        super().__init__(**data)
        self.editor = Editor()
        self.llm = LLM()
        if "report_template" not in data:
            self.report_template = json.loads(json.dumps(PATENT_REPORT_TEMPLATE))
        self._invalidate_leaf_cache()

    def _invalidate_leaf_cache(self):
        self._leaf_sections_cache = None

    @exp_cache(
        context_builder=RoleZeroContextBuilder(),
        serializer=SimpleSerializer(),
        tag="PatentReportGenerator.llm_cached_aask",
    )
    async def _inject_experiences(self, *, req: list, **kwargs) -> list:
        """使用经验池注入经验内容（无LLM调用）。"""
        return req

    async def generate_patent_report(
        self,
        context_path: Optional[str] = None,
        agent_memory=None,
        input_documents: Optional[List[str]] = None,
        intermediate_docs_dir: Optional[str] = None,
        output_path: Optional[str] = None,
        excel_path: Optional[str] = None,
        export_pdf: bool = True,
        pdf_path: Optional[str] = None,
        pandoc_pdf_engine: str = "xelatex",
        keep_md: bool = False,
    ) -> Dict[str, Any]:
        """生成专利技术交底书。
        不提供输出路径时，默认输出到工作区根目录下的 "patent_disclosure.md"。

        Returns:
            dict: 包含 `success`, `output_file`, `work_dir`, `message` 字段。
        """

        logger.debug("=" * 80)
        logger.debug("Starting Patent Disclosure Generation")
        logger.debug("=" * 80)

        out = (
            Path(os.path.abspath(output_path))
            if output_path
            else self._default_output_path("patent_disclosure.md")
        )
        if out.suffix.lower() != ".md":
            out = out.with_suffix(".md")
        out.parent.mkdir(parents=True, exist_ok=True)
        work_dir = self._create_work_directory(str(out), use_workspace_root=output_path is None)
        report_path = str(out)

        try:
            if excel_path and os.path.exists(excel_path):
                logger.info(f"Loading dynamic report template from Excel: {excel_path}")
                try:
                    self.report_template = await self._load_template_from_excel(excel_path)
                    self._invalidate_leaf_cache()
                    logger.info("Successfully loaded and compiled dynamic template from Excel")
                except Exception as e:
                    logger.error(f"Failed to load Excel template, falling back to default: {e}")

            # Phase 1: 多源上下文
            logger.debug("[Phase 1] Collecting multi-source context ...")
            context_content = await self._collect_all_context(
                context_path=context_path,
                agent_memory=agent_memory,
                input_documents=input_documents,
                intermediate_docs_dir=intermediate_docs_dir,
            )
            context_content = await self._inject_experiences_into_context(context_content)
            logger.debug("  ✓ Context length: {} chars", len(context_content))

            # Phase 2: 因果链骨架
            logger.debug("[Phase 2] Extracting P→S→A causal chain ...")
            causal_chain = await self._extract_causal_chain_parallel(context_content)
            logger.debug(
                "  ✓ P:{} S:{} A:{}",
                len(causal_chain.get("problems", [])),
                len(causal_chain.get("solutions", [])),
                len(causal_chain.get("advantages", [])),
            )

            # Phase 3: 完整性验证
            logger.debug("[Phase 3] Validating causal chain ...")
            validation_report = await self._validate_causal_chain(causal_chain)
            validation_file = os.path.join(work_dir, "causal_chain_validation.md")
            self.editor.write(validation_file, validation_report)
            logger.debug("  ✓ Validation report: {}", validation_file)

            # Phase 4: 六章初稿
            logger.debug("[Phase 4] Generating section drafts ...")
            initial_sections = await self._generate_all_sections_parallel(context_content)
            logger.debug("  ✓ Draft sections: {}", len(initial_sections))

            # Phase 5: 因果链润色
            logger.debug("[Phase 5] Refining sections with causal chain ...")
            refined_sections = await self._refine_sections_with_chain(initial_sections, causal_chain)

            # Phase 6: 质量检查
            logger.debug("[Phase 6] Running quality check ...")
            refined_sections = await self._quality_check_and_deduplicate(refined_sections)

            # Phase 7: Markdown 输出
            logger.debug("[Phase 7] Integrating final report ...")
            final_report = await self._integrate_final_report(refined_sections)
            self.editor.write(report_path, final_report)

            md_out = Path(str(report_path))

            if export_pdf:
                pdf_out_path = (
                    self._normalize_pdf_path(pdf_path, md_out.parent) if pdf_path else None
                )
                try:
                    pdf_out = self._export_pdf(md_out, pdf_out_path)
                except Exception as e:
                    logger.error(f"PDF export failed: {e}")
                    raise RuntimeError(f"PDF导出失败，请检查字体/路径/依赖：{e}") from e
                return {
                    "success": True,
                    "output_file": str(pdf_out),
                    "md_file": str(md_out),
                    "pdf_file": str(pdf_out),
                    "work_dir": work_dir,
                    "message": "PatentReportGenerator finished (PDF exported)",
                }

            return {
                "success": True,
                "output_file": str(md_out),
                "md_file": str(md_out),
                "pdf_file": None,
                "work_dir": work_dir,
                "message": "PatentReportGenerator finished (MD only)",
            }

        except Exception as exc:  # pragma: no cover - logging
            return {
                "success": False,
                "error": str(exc),
                "work_dir": work_dir,
            }

    # --------------------------------------------------------------------- #
    # Phase 1: 多源上下文
    # --------------------------------------------------------------------- #
    async def _collect_all_context(
        self,
        context_path: Optional[str] = None,
        agent_memory=None,
        input_documents: Optional[List[str]] = None,
        intermediate_docs_dir: Optional[str] = None,
    ) -> str:
        context_parts: List[str] = []

        if agent_memory:
            logger.debug("  → Aggregating agent memory")
            memory_content = await self._get_full_memory_context(agent_memory)
            if memory_content:
                context_parts.append("# Agent记忆上下文\n")
                context_parts.append(memory_content)
                context_parts.append("\n---\n")

        if context_path:
            logger.debug("  → Reading main context: {}", context_path)
            main_context = await self._read_context(context_path)
            context_parts.append("# 主要上下文\n")
            context_parts.append(main_context)
            context_parts.append("\n---\n")

        if input_documents:
            logger.debug("  → Reading {} input documents (async)", len(input_documents))
            doc_tasks = [self._read_context(path) for path in input_documents]
            doc_results = await asyncio.gather(*doc_tasks, return_exceptions=True)

            context_parts.append("# 输入文档内容\n")
            for path, result in zip(input_documents, doc_results):
                doc_name = os.path.basename(path)
                if isinstance(result, Exception):
                    logger.warning("    ✗ {} failed: {}", doc_name, result)
                    continue
                context_parts.append(f"## 文档: {doc_name}\n")
                context_parts.append(result)
                context_parts.append("\n")
            context_parts.append("\n---\n")

        if intermediate_docs_dir and os.path.exists(intermediate_docs_dir):
            logger.debug("  → Smart filtering intermediate docs from {}", intermediate_docs_dir)
            filtered_docs = await self._discover_intermediate_docs_smart(intermediate_docs_dir)
            if filtered_docs:
                tasks = [self._read_context(path) for path in filtered_docs]
                doc_results = await asyncio.gather(*tasks, return_exceptions=True)
                context_parts.append("# 中间过程文档\n")
                for path, result in zip(filtered_docs, doc_results):
                    name = os.path.basename(path)
                    if isinstance(result, Exception):
                        logger.warning("    ✗ {} failed: {}", name, result)
                        continue
                    context_parts.append(f"## 中间文档: {name}\n")
                    context_parts.append(result)
                    context_parts.append("\n")
                context_parts.append("\n---\n")

        if not context_parts:
            raise ValueError("No valid context sources provided")

        return "".join(context_parts)

    async def _read_context(self, path: str) -> str:
        try:
            result = await self.editor.read(path)
            return result.content if hasattr(result, "content") else str(result)
        except Exception as exc:
            logger.error("Failed to read context file {}: {}", path, exc)
            raise

    async def _get_full_memory_context(self, agent_memory) -> str:
        try:
            if isinstance(agent_memory, dict):
                chunks = []
                for key, value in agent_memory.items():
                    if isinstance(value, list):
                        chunks.append(f"**{key}**:")
                        chunks.extend([f"- {item}" for item in value])
                    else:
                        chunks.append(f"**{key}**: {value}")
                    chunks.append("")
                return "\n".join(chunks)

            all_messages = agent_memory.get(0)
            if not all_messages:
                return ""

            context_lines = []
            for idx, msg in enumerate(all_messages, start=1):
                role = getattr(msg, "role", "unknown")
                prefix = "用户需求" if role == "user" else "系统回应" if role == "assistant" else "记录"
                context_lines.append(f"**{prefix} {idx}**: {msg.content}")
                context_lines.append("")
            return "\n".join(context_lines)

        except Exception as exc:
            logger.error("Failed to extract agent memory: {}", exc)
            return ""

    def _create_work_directory(self, output_path: str) -> str:
        base_name = os.path.splitext(output_path)[0]
        work_dir = f"{base_name}_work"
        os.makedirs(work_dir, exist_ok=True)
        return work_dir

    # --------------------------------------------------------------------- #
    # Phase 2: 因果链骨架
    # --------------------------------------------------------------------- #
    async def _extract_causal_chain_parallel(self, context_content: str) -> Dict:
        tasks = [
            self._extract_problems(context_content),
            self._extract_solutions(context_content),
            self._extract_advantages(context_content),
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        problems = self._ensure_unique_ids(results[0] if not isinstance(results[0], Exception) else [], prefix="P")
        solutions = self._ensure_unique_ids(results[1] if not isinstance(results[1], Exception) else [], prefix="S")
        advantages = self._ensure_unique_ids(results[2] if not isinstance(results[2], Exception) else [], prefix="A")

        causal_chain = await self._integrate_causal_chain(problems, solutions, advantages)
        return causal_chain

    async def _extract_problems(self, context_content: str) -> List[Dict]:
        prompt = f"""你是专利撰写专家。请从以下上下文中提取"现有技术的问题/缺陷"。

上下文内容：
{context_content}

任务：
识别并提取所有与"问题、缺点、不足、局限、痛点、困难"相关的内容，每个问题包含：
- id: 问题编号（P1, P2, ...）
- description: 问题的详细描述
- reason: 产生该问题的原因

输出严格的JSON数组，不要包含Markdown：
[{{"id":"P1","description":"...","reason":"..."}}]
"""
        return await self._extract_list_via_llm(prompt)

    async def _extract_solutions(self, context_content: str) -> List[Dict]:
        prompt = f"""你是专利撰写专家。请从以下上下文中提取"技术解决方案"。

上下文内容：
{context_content}

任务：
识别所有与"方法、方案、流程、模块、系统"相关的内容，每个方案包含：
- id: 方案编号（S1, S2, ...）
- description: 方案核心要点
- key_steps: 关键步骤列表

输出严格的JSON数组：
[{{"id":"S1","description":"...","key_steps":["步骤1","步骤2"]}}]
"""
        return await self._extract_list_via_llm(prompt)

    async def _extract_advantages(self, context_content: str) -> List[Dict]:
        prompt = f"""你是专利撰写专家。请从以下上下文中提取"有益效果/优势"。

上下文内容：
{context_content}

任务：
识别所有与"效果、优势、改进、性能、效率"相关的内容，每个效果包含：
- id: 效果编号（A1, A2, ...）
- description: 效果描述
- evidence: 支撑该效果的证据

输出严格的JSON数组：
[{{"id":"A1","description":"...","evidence":"..."}}]
"""
        return await self._extract_list_via_llm(prompt)

    async def _extract_list_via_llm(self, prompt: str) -> List[Dict]:
        try:
            response = await self._aask(prompt)
            cleaned = self._clean_json_response(response)
            data = json.loads(cleaned)
            if isinstance(data, list):
                return data
        except Exception as exc:
            logger.error("Extraction failed: {}", exc)
        return []

    async def _integrate_causal_chain(
        self, problems: List[Dict], solutions: List[Dict], advantages: List[Dict]
    ) -> Dict:
        prompt = f"""你是专利撰写专家。请将问题(P)、方案(S)、有益效果(A)整合为完整因果链。

问题列表：
{json.dumps(problems, ensure_ascii=False, indent=2)}

解决方案列表：
{json.dumps(solutions, ensure_ascii=False, indent=2)}

有益效果列表：
{json.dumps(advantages, ensure_ascii=False, indent=2)}

任务：
1. 为每个方案补充 solves_problems 字段（解决的P编号列表）
2. 为每个效果补充 from_solution 与 solves_problem 字段
3. 确保 P→S→A 映射完整且合理
4. 保持JSON结构：{{"problems": [...], "solutions": [...], "advantages": [...]}}

直接输出JSON。
"""
        try:
            response = await self._aask(prompt)
            cleaned = self._clean_json_response(response)
            data = json.loads(cleaned)
            return data
        except Exception as exc:
            logger.error("Integrating causal chain failed: {}", exc)
            return {"problems": problems, "solutions": solutions, "advantages": advantages}

    def _ensure_unique_ids(self, items: List[Dict], prefix: str) -> List[Dict]:
        seen = set()
        for idx, item in enumerate(items, start=1):
            item_id = item.get("id") or f"{prefix}{idx}"
            while item_id in seen:
                idx += 1
                item_id = f"{prefix}{idx}"
            seen.add(item_id)
            item["id"] = item_id
        return items

    # --------------------------------------------------------------------- #
    # Phase 3: 因果链验证
    # --------------------------------------------------------------------- #
    async def _validate_causal_chain(self, causal_chain: Dict) -> str:
        prompt = f"""你是专利审查专家。请验证以下因果链的完整性并输出Markdown：

{json.dumps(causal_chain, ensure_ascii=False, indent=2)}

输出格式：
## 因果链完整性验证报告
### 1. 问题→方案
- ...
### 2. 方案→效果
- ...
### 3. 效果→问题
- ...
### 4. 孤立节点
- ...
### 5. 总体评估
- ...
"""
        try:
            return await self._aask(prompt)
        except Exception as exc:
            logger.error("Validation failed: {}", exc)
            return "因果链验证失败"

    # --------------------------------------------------------------------- #
    # Phase 4: 初稿生成
    # --------------------------------------------------------------------- #
    async def _generate_all_sections_parallel(self, context_content: str) -> Dict[str, Dict]:
        leaf_sections = self._get_ordered_leaf_sections()
        if not leaf_sections:
            logger.warning("No leaf sections available in report template")
            return {}

        tasks = [
            self._generate_single_section(section_id, section_info, context_content)
            for section_id, section_info in leaf_sections
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)
        sections: Dict[str, Dict] = {}

        for (section_id, section_info), result in zip(leaf_sections, results):
            if isinstance(result, Exception):
                title = section_info.get("title", "")
                requirements = section_info.get("requirements", "")
                logger.error("  ✗ Section generation failed for {} {}: {}", section_id, title, result)
                fallback = f"根据要求「{requirements}」生成的内容待补充..." if requirements else "内容生成失败，待补充..."
                sections[section_id] = {
                    "title": title,
                    "requirements": requirements,
                    "content": fallback,
                }
                continue
            section_id, data = result
            sections[section_id] = data

        return sections

    async def _generate_single_section(self, section_id: str, section_info: Dict, context_content: str):
        title = section_info.get("title", "")
        requirements = section_info.get("requirements", "")
        instruction = section_info.get("generation_instruction", "")
        logger.debug("  → Generating {} {}", section_id, title)

        final_prompt_content = instruction.strip() if instruction else requirements
        content = await self._generate_section_content(context_content, final_prompt_content, section_id)
        content = self._sanitize_section_content(content, section_id, title)

        data = {
            "title": title,
            "requirements": requirements,
            "content": content,
        }
        return section_id, data

    async def _generate_section_content(self, context_content: str, requirements: str, section_id: str = None) -> str:
        """与 Context 工具对齐的章节内容生成逻辑：MC 动作优先，其次 requirements，默认模板时可用预置 prompt。"""
        if not context_content:
            return f"根据要求「{requirements}」生成的内容待补充..."

        context_content = self._filter_context_for_section(context_content, requirements)

        if section_id and section_id in PATENT_SECTION_PROMPTS and self.report_template == PATENT_REPORT_TEMPLATE:
            try:
                prompt = PATENT_SECTION_PROMPTS[section_id].format(context_content=context_content)
            except Exception as exc:
                logger.warning("Section prompt format failed for {}: {}", section_id, exc)
                prompt = ""
        else:
            prompt = f"""
根据以下要求撰写章节内容：
"{requirements}"

综合利用输入文档、中间过程文档和上下文信息，直接提取相关内容。

上下文内容（包含输入文档、中间过程文档和对话记录）：
{context_content}

要求：优先引用文档中的具体数据和事实，简洁专业，避免套话，突出核心价值。
"""
        prompt = f"{prompt}\n\n{self._section_output_guard(section_id, requirements)}"

        try:
            content = await self._aask(prompt)
            return content.strip()
        except Exception as exc:
            logger.error("LLM content extraction failed: {}", exc)
            return f"根据要求「{requirements}」生成的内容待补充..."

    # --------------------------------------------------------------------- #
    # Phase 5: 因果链润色
    # --------------------------------------------------------------------- #
    async def _refine_sections_with_chain(self, sections: Dict[str, Dict], causal_chain: Dict) -> Dict[str, Dict]:
        if not sections:
            return sections

        chain_str = json.dumps(causal_chain, ensure_ascii=False, indent=2)
        ordered_ids = [sid for sid, _ in self._get_ordered_leaf_sections() if sid in sections]
        if not ordered_ids:
            return sections

        async def refine(idx: int, section_id: str):
            neighbor_blocks = []
            if idx > 0:
                prev_id = ordered_ids[idx - 1]
                prev = sections[prev_id]
                neighbor_blocks.append(f"## {prev_id}. {prev['title']}\n{prev['content']}")
            if idx + 1 < len(ordered_ids):
                next_id = ordered_ids[idx + 1]
                nxt = sections[next_id]
                neighbor_blocks.append(f"## {next_id}. {nxt['title']}\n{nxt['content']}")

            neighbor_context = "\n\n".join(neighbor_blocks).strip() or "无相邻章节"
            combined_context = f"【因果链骨架】\n{chain_str}\n\n【相邻章节】\n{neighbor_context}"

            prompt = self._build_refine_prompt(
                section_id=section_id,
                title=sections[section_id]["title"],
                requirements=sections[section_id].get("requirements", ""),
                current_content=sections[section_id]["content"],
                neighbor_context=combined_context,
            )
            try:
                refined = await self._aask(prompt)
                refined = refined.strip()
                if refined:
                    sections[section_id]["content"] = self._sanitize_section_content(
                        refined, section_id, sections[section_id].get("title", "")
                    )
            except Exception as exc:
                logger.error("Section {} refinement failed: {}", section_id, exc)
            return section_id, sections[section_id]

        tasks = [refine(idx, sid) for idx, sid in enumerate(ordered_ids)]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        refined: Dict[str, Dict] = {}
        for result in results:
            if isinstance(result, Exception):
                continue
            section_id, data = result
            refined[section_id] = data
        return refined

    # --------------------------------------------------------------------- #
    # Phase 6: 质量检查
    # --------------------------------------------------------------------- #
    async def _quality_check_and_deduplicate(self, sections: Dict[str, Dict]) -> Dict[str, Dict]:
        """复用 Context 工具的质检&去重流程，保持目录输出一致。"""
        sections_content = []
        for section_id, section_info in self._get_ordered_leaf_sections():
            data = sections.get(section_id)
            if not data or not data.get("content"):
                continue
            title = data.get("title") or section_info.get("title", "")
            sections_content.append(f"\n### {section_id} {title}\n{data['content']}\n")

        if not sections_content:
            return sections

        prompt = PATENT_QUALITY_CHECK_PROMPT.format(sections_content="".join(sections_content))
        try:
            response = await self._aask(prompt)
        except Exception as exc:
            logger.error("Quality check failed: {}", exc)
            return sections

        if "## 优化后的内容" not in response:
            return sections

        optimized_part = response.split("## 优化后的内容", 1)[1]
        chunks = re.split(r"\n###\s+([^\s]+)\s+([^\n]+)\n", optimized_part)

        for idx in range(1, len(chunks), 3):
            if idx + 2 >= len(chunks):
                break
            sec_id = chunks[idx].strip()
            content = chunks[idx + 2].strip()
            if sec_id in sections and content:
                sections[sec_id]["content"] = self._sanitize_section_content(
                    content, sec_id, sections[sec_id].get("title", "")
                )

        return sections

    # --------------------------------------------------------------------- #
    async def _integrate_final_report(self, sections: Dict[str, Dict]) -> str:
        """整合最终报告：与 Context 工具保持同样的目录清洗与渲染策略。"""
        parts: List[str] = [self._generate_header()]

        def render_node(section_id: str, section_info: Dict, depth: int):
            heading_level = min(depth + 2, 6)
            heading = "#" * heading_level

            # 获取标题：优先使用 section_info 中的 title，然后尝试从层级映射获取
            raw_title = section_info.get("title", "")
            if not raw_title or raw_title == section_id:
                # 尝试从层级标题映射获取
                if hasattr(self, "_level_title_mapping") and self._level_title_mapping:
                    raw_title = self._level_title_mapping.get(section_id, raw_title)

            title = self._strip_duplicate_number_prefix(section_id, raw_title)

            # 确保标题不为空
            if not title:
                title = raw_title if raw_title else section_id

            # 输出章节标题（确保一级目录也被输出）
            parts.append(f"\n{heading} {section_id}. {title}\n")
            logger.debug("Rendering section {}: {} (depth={})", section_id, title, depth)

            data = self._find_section_content(sections, section_id)
            has_subsections = bool(section_info.get("subsections"))

            # 输出内容（如果有）
            if data and data.get("content"):
                parts.append(f"{self._sanitize_section_content(data['content'], section_id, title)}\n")
            elif not has_subsections:
                # 叶子节点没有内容时显示占位符
                parts.append("内容生成中...\n")
            # 注意：有子章节但没有直接内容的节点（如一级目录）不输出占位符

            # 递归处理子章节
            if has_subsections:
                for raw_id, child_id, child_info in self._iter_nodes_in_order(section_info["subsections"], section_id):
                    render_node(child_id, child_info, depth + 1)

        for raw_id, section_id, section_info in self._iter_nodes_in_order(self.report_template, ""):
            render_node(section_id, section_info, 0)

        parts.append(self._generate_footer())
        report = "".join(parts)
        return report

    def _find_section_content(self, refined_sections: Dict[str, Dict], section_id: str) -> Optional[Dict]:
        """与 Context 工具完全一致的章节检索逻辑。"""
        # 直接查找
        if section_id in refined_sections:
            return refined_sections[section_id]

        # 尝试按父子级查找（用于容错的 ID 兼容）
        parts = section_id.split(".")
        if len(parts) >= 2:
            parent_id = parts[0]
            child_id = ".".join(parts[1:])
            if parent_id in refined_sections:
                if section_id in refined_sections[parent_id]:
                    return refined_sections[parent_id][section_id]
                if child_id in refined_sections[parent_id]:
                    return refined_sections[parent_id][child_id]

        return None

    def _generate_header(self) -> str:
        return "# 专利技术交底书\n\n---\n"

    def _generate_footer(self) -> str:
        return "\n---\n"

    def _is_default_template(self) -> bool:
        return self.report_template == PATENT_REPORT_TEMPLATE

    def _build_refine_prompt(
        self,
        section_id: str,
        title: str,
        requirements: str,
        current_content: str,
        neighbor_context: str,
    ) -> str:
        """根据模板类型生成优化提示词，避免跨章节混写。"""
        if self._is_default_template():
            prompt = PATENT_SLIDING_WINDOW_REFINE_PROMPT.format(
                current_title=f"{section_id}. {title}",
                current_content=current_content,
                neighbor_context=neighbor_context,
            )
        else:
            prompt = f"""你是专利撰写专家。请基于因果链骨架与相邻章节内容，优化当前章节内容。

当前章节：{section_id}. {title}
章节要求：{requirements}

当前内容：
{current_content}

相邻章节内容（含因果链骨架）：
{neighbor_context}

优化要求：
1. 仅在当前章节主题内补充或改写，不引入其他章节主题内容
2. 术语与因果链命名保持一致
3. 去除重复表述，补全必要的过渡语
4. 不输出章节标题，不输出编号行，正文可用 `####` 小标题

输出优化后的正文内容（无需附加标题）。"""

        return f"{prompt}\n\n{self._section_output_guard(section_id, requirements)}"

    # --------------------------------------------------------------------- #
    # 通用工具
    # --------------------------------------------------------------------- #
    def _preprocess_excel_for_hierarchy(self, df: pd.DataFrame) -> pd.DataFrame:
        """预处理Excel数据，确保层级信息完整。"""
        level_cols = ["1级目录", "2级目录", "3级目录", "4级目录"]

        # 确保层级列存在
        for col in level_cols:
            if col not in df.columns:
                df[col] = ""

        # 构建层级标题映射
        self._level_title_mapping: Dict[str, str] = {}
        level_df = df[level_cols].astype(str).apply(lambda col: col.str.strip())

        # 1) 收集一级目录集合（用于补全纯父目录）
        level1_titles = set(level_df["1级目录"][level_df["1级目录"].ne("")].unique().tolist())

        # 2) 从所有层级标题中解析“编号→纯标题”映射（去重）
        unique_titles = pd.unique(level_df.values.ravel("K"))
        for raw in unique_titles:
            if not raw:
                continue
            num_str, pure_title = self._parse_title_number(str(raw))
            if num_str and pure_title and num_str not in self._level_title_mapping:
                self._level_title_mapping[num_str] = pure_title

        # 3) 向量化补全“内容目录”：取最深非空层级列（右侧优先）
        content_series = df["内容目录"].astype(str).str.strip()
        deepest = level_df.replace("", pd.NA).ffill(axis=1).iloc[:, -1].fillna("")
        mask_empty_content = content_series.eq("")
        if mask_empty_content.any():
            df.loc[mask_empty_content, "内容目录"] = deepest[mask_empty_content]

        # 补全遗漏的一级目录（使用补全后的内容集合，避免漏检）
        content_set = set(df["内容目录"].astype(str).str.strip().tolist())
        missing_level1 = [
            {**{col: "" for col in df.columns}, "内容目录": title, "1级目录": title}
            for title in level1_titles
            if title not in content_set
        ]
        if missing_level1:
            df = pd.concat([pd.DataFrame(missing_level1), df], ignore_index=True)

        # 过滤：保留有效信息的行
        content_series2 = df["内容目录"].astype(str).str.strip()
        level_df2 = df[level_cols].astype(str).apply(lambda col: col.str.strip())
        has_content = content_series2.ne("")
        has_level_info = level_df2.ne("").any(axis=1)
        df = df[has_content | has_level_info].reset_index(drop=True)

        logger.debug("Level title mapping: {}", self._level_title_mapping)
        return df

    async def _load_template_from_excel(self, excel_path: str) -> Dict:
        """从 Excel 加载并编译报告模板 (Adapted from ContextReportGenerator)

        Args:
            excel_path: Excel 文件路径

        Returns:
            Dict: 符合 PATENT_REPORT_TEMPLATE 结构的字典
        """
        try:
            df = pd.read_excel(excel_path, dtype=str).fillna("")
            missing = [col for col in EXCEL_BASE_COLUMNS if col not in df.columns]
            if missing:
                raise ValueError(f"Excel模板缺少必要列: {', '.join(missing)}")

            for col in EXCEL_OPTIONAL_COLUMNS:
                if col not in df.columns:
                    df[col] = ""

            # 预处理：补全内容目录信息，保留有层级信息的行
            df = self._preprocess_excel_for_hierarchy(df)

            columns_for_prompt = [col for col in (EXCEL_BASE_COLUMNS + EXCEL_OPTIONAL_COLUMNS) if col in df.columns]
            records = df[columns_for_prompt].to_dict(orient="records")
            excel_data_str = json.dumps(records, ensure_ascii=False, indent=2)

            prompt = PATENT_EXCEL_TO_TEMPLATE_PROMPT.format(excel_data=excel_data_str)
            logger.info("Sending Excel data to LLM for patent template compilation...")
            response = await self._aask(prompt)

            cleaned = self._sanitize_json_response(response)
            template = json.loads(cleaned)
            if not isinstance(template, dict):
                raise ValueError("LLM返回结果不是字典结构")

            normalized_template = self._normalize_template_structure(template)
            return normalized_template

        except Exception as e:
            logger.error(f"Error converting Excel to template: {e}")
            raise

    async def _aask(self, prompt: str) -> str:
        try:
            messages = [
                {"role": "system", "content": PATENT_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ]
            return await self.llm.aask(messages)
        except Exception as exc:
            logger.error("LLM call failed: {}", exc)
            raise


__all__ = ["PatentReportGenerator"]
