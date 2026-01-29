#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""上下文报告生成器工具，用于创建结构化技术报告"""

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
from pydantic import Field, PrivateAttr
from metagpt.exp_pool import exp_cache
from metagpt.exp_pool.context_builders import RoleZeroContextBuilder
from metagpt.exp_pool.serializers import SimpleSerializer
from metagpt.llm import LLM
from metagpt.logs import logger
from metagpt.prompts.section_specific_prompts import (
    QUALITY_CHECK_PROMPT,
    SECTION_PROMPTS,
    SLIDING_WINDOW_REFINE_PROMPT,
    SYSTEM_PROMPT,
)
from metagpt.tools.libs.editor import Editor
from metagpt.tools.tool_registry import register_tool
from metagpt.utils.csair.base_report_generator import BaseReportGenerator

REPORT_TEMPLATE = {
    "1": {
        "title": "任务背景",
        "subsections": {
            "1.1": {"title": "航空工业技术背景", "requirements": "技术场景价值、效率问题、安全问题、技术机理"},
            "1.2": {"title": "数据来源描述及数据样本", "requirements": "冷数据、热数据的具体特征和统计"},
            "1.3": {"title": "标签数据", "requirements": "标签定义、分布、质量评估"},
            "1.4": {"title": "用户指令要求", "requirements": "用户具体指令和技术要求"},
            "1.4.1": {"title": "业务需求", "requirements": "业务上希望达到的效果"},
            "1.4.2": {"title": "业务验收标准", "requirements": "评估指标和验收标准"},
            "1.4.3": {"title": "业务提示思路", "requirements": "业务工程师的建议"},
            "1.4.4": {"title": "刺探任务（业务侧|算法侧-函数|经验）", "requirements": "针对业务场景和技术实现，设计针对性验证任务或问题，以探查模型/数据的边界与可靠性"},
            "1.4.5": {"title": "部署要求", "requirements": "描述模型上线部署所需的环境、资源、接口与运维要求"},
        },
    },
    "2": {
        "title": "任务结论",
        "subsections": {
            "2.1": {"title": "模型模型应用方式", "requirements": "模型在生产中的应用方式"},
            "2.2": {"title": "数据模型能力", "requirements": "历史数据验证性能指标"},
            "2.3": {"title": "算法/技术说明", "requirements": "算法作用的结论性说明"},
            "2.4": {"title": "模型局限性及后续解决思路", "requirements": "模型边界和改进方向"},
            "2.5": {"title": "泛化应用思路", "requirements": "提出本模型/方法可推广至其他类似场景或问题的潜在方向"},
        },
    },
    "3": {
        "title": "任务详情",
        "subsections": {
            "3.1": {"title": "数据预处理", "requirements": "预处理流程和质量控制"},
            "3.2": {"title": "特征工程和特征衍生", "requirements": "特征选择、构造和评估"},
            "3.3": {"title": "基础模型选择，融合和训练", "requirements": "模型选择、融合和训练优化"},
            "3.4": {"title": "指标及解读", "requirements": "评估指标定义和结果分析"},
        },
    },
    "4": {
        "title": "原子提炼（业务侧|算法侧-函数|经验）",
        "subsections": {
            "4.1": {"title": "业务侧|经验提炼", "requirements": "总结在业务理解、问题定义、验收沟通等方面的经验教训与最佳实践"},
            "4.2": {"title": "业务侧|函数提炼", "requirements": "提炼可复用的业务逻辑函数或规则模块"},
            "4.3": {"title": "算法侧|经验提炼", "requirements": "总结在数据、特征、模型迭代过程中的算法实践经验"},
            "4.4": {"title": "算法侧|函数提炼", "requirements": "提取可复用的算法函数或工具模块"},
        },
    },
    "5": {
        "title": "附录",
        "subsections": {
            "5.1": {"title": "任务报告下载地址", "requirements": "报告文件下载信息"},
            "5.2": {"title": "模型文件下载地址", "requirements": "模型文件下载信息"},
            "5.3": {"title": "应用脚本下载地址", "requirements": "应用脚本下载信息"},
            "5.4": {"title": "模型训练脚本下载地址", "requirements": "训练脚本下载信息"},
            "5.5": {"title": "相关参考资料", "requirements": "参考文献和资料"},
        },
    },
}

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

EXCEL_TO_TEMPLATE_PROMPT = """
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

**输出要求**：仅输出 JSON，不要 Markdown 代码块。
"""


@register_tool(include_functions=["generate_report"])
class ContextReportGenerator(BaseReportGenerator):
    """上下文报告生成器

    基于智能体上下文信息生成结构化技术报告的专业工具。
    支持多源数据整合，包括智能体记忆、输入文档、中间过程文档等，
    自动生成符合航空工业技术规范的场景结构化报告。

    主要功能：
    - 多源上下文整合：智能体记忆、输入文档、中间过程文档
    - 分段并行生成：基于预定义模板的异步内容生成
    - 滑动窗口优化：相邻章节内容的上下文关联优化
    - 质量检查去重：LLM驱动的内容质量控制和重复内容消除
    - 标准化输出：符合航空工业技术报告规范的Markdown格式

    适用场景：
    - 机器学习项目技术总结报告
    - 算法开发过程文档化
    - 数据分析结果结构化呈现
    - 技术方案评估报告生成
    """

    editor: Editor = Field(default_factory=Editor)
    llm: LLM = Field(default_factory=LLM)
    report_template: Dict = Field(default=REPORT_TEMPLATE)
    _level_title_mapping: Dict[str, str] = PrivateAttr(default_factory=dict)

    def __init__(self, **data):
        super().__init__(**data)
        if not self.editor:
            self.editor = Editor()
        if not self.llm:
            self.llm = LLM()
        self._level_title_mapping = {}

    @exp_cache(
        context_builder=RoleZeroContextBuilder(),
        serializer=SimpleSerializer(),
        tag="ContextReportGenerator.llm_cached_aask",
    )
    async def _inject_experiences(self, *, req: list, **kwargs) -> list:
        """使用经验池注入经验内容（无LLM调用）。"""
        return req

    async def _aask(self, prompt: str) -> str:
        """调用LLM处理提示词"""
        try:
            messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]
            response = await self.llm.aask(messages)
            return response
        except Exception as e:
            logger.error(f"LLM call failed: {e}")
            return "LLM call failed, returning default content"

    async def generate_report(
        self,
        context_path: str = None,
        agent_memory=None,
        input_documents: list = None,
        intermediate_docs_dir: str = None,
        output_path: Optional[str] = None,
        excel_path: str = None,
        export_pdf: bool = True,
        pdf_path: str = None,
    ) -> str:
        """基于多源数据生成结构化技术报告

        这是报告生成器的核心功能，能够整合多种数据源，通过三阶段处理流程
        生成符合航空工业技术规范的结构化场景报告。支持智能体记忆、输入文档、
        中间过程文档等多种数据源的自动整合和内容生成。

        Args:
            context_path: 智能体上下文文件路径，可选
                - 包含智能体对话历史和任务上下文的文件
                - 支持格式：.md, .txt, .json等文本格式
                - 例如："agent_context.md"
            agent_memory: 智能体记忆对象，可选
                - 直接传入的智能体记忆实例
                - 包含对话历史、任务记录等信息
                - 优先级高于context_path
            input_documents: 输入文档路径列表，可选
                - 项目相关的原始文档、需求文档等
                - 支持格式：.md, .txt, .csv, .json, .docx等
                - 例如：["requirements.md", "data_spec.csv"]
            intermediate_docs_dir: 中间过程文档目录，可选
                - 包含分析过程、实验结果等中间文档的目录
                - 自动发现并处理目录下的相关文档
                - 例如："./analysis_results/"
            output_path: 输出报告文件路径，可选
                - 生成的结构化报告保存路径
                - 不提供时，默认输出到工作区根目录下的 "structured_scenario_report.md"
                - 同时会创建对应的工作目录保存中间文件
            excel_path: 报告模板 Excel 文件路径，可选
                - 包含报告结构、指令和元数据的 Excel 文件
                - 如果提供，将动态生成报告模板，覆盖默认模板
                - 例如："report_template_def.xlsx"

        Returns:
            str: 生成的报告文件路径
        """
        logger.info(
            f"Starting report generation, context file: {context_path}, "
            f"using agent memory: {agent_memory is not None}, "
            f"input documents: {len(input_documents) if input_documents else 0}, "
            f"intermediate docs dir: {intermediate_docs_dir}, "
            f"excel template: {excel_path}"
        )

        temp_context_file = None

        try:
            if excel_path and os.path.exists(excel_path):
                logger.info(f"Loading dynamic report template from Excel: {excel_path}")
                try:
                    self.report_template = await self._load_template_from_excel(excel_path)
                    logger.info("Successfully loaded and compiled dynamic template from Excel")
                except Exception as e:
                    logger.error(f"Failed to load Excel template, falling back to default: {e}")

            # 整合所有上下文内容
            context_content = await self._collect_all_context(
                context_path, agent_memory, input_documents, intermediate_docs_dir
            )
            context_content = await self._inject_experiences_into_context(context_content)
            logger.info(f"Collected total context content: {len(context_content)} characters")

            out = (
                Path(str(output_path)).expanduser()
                if output_path
                else self._default_output_path("structured_scenario_report.md")
            )
            if out.suffix.lower() != ".md":
                out = out.with_suffix(".md")
            out.parent.mkdir(parents=True, exist_ok=True)
            work_dir = self._create_work_directory(str(out), use_workspace_root=output_path is None)
            md_path = out

            logger.info("Phase 1: Generating initial content for all subsections...")
            initial_subsections = await self._generate_all_subsections_async(context_content, work_dir)

            logger.info("Phase 2: Refining content using sliding window approach...")
            refined_subsections = await self._refine_all_sections_async(initial_subsections, work_dir)

            logger.info("Phase 2.5: Content quality check and deduplication...")
            refined_subsections = await self._quality_check_and_deduplicate(refined_subsections)

            logger.info("Phase 3: Integrating into final format...")
            final_report = await self._integrate_final_report(refined_subsections)

            self.editor.write(str(md_path), final_report)

            # 导出 PDF（基于 fpdf2，本地渲染）
            if export_pdf:
                pdf_out_path = self._normalize_pdf_path(pdf_path, md_path.parent) if pdf_path else None
                try:
                    pdf_out = self._export_pdf(md_path, pdf_out_path)
                except Exception as e:
                    logger.error(f"PDF export failed: {e}")
                    raise RuntimeError(f"PDF导出失败，请检查字体/路径/依赖：{e}") from e
                logger.info(f"Report generation completed: {str(pdf_out)}")
                logger.info(f"Intermediate files saved in: {work_dir}")
                return str(pdf_out)

            logger.info(f"Report generation completed: {str(md_path)}")
            logger.info(f"Intermediate files saved in: {work_dir}")
            return str(md_path)

        except Exception as e:
            logger.error(f"Error during report generation: {e}")
            raise

        finally:
            if temp_context_file:
                try:
                    os.remove(temp_context_file)
                    logger.info(f"Cleaned up temporary context file: {temp_context_file}")
                except Exception as e:
                    logger.warning(f"Failed to clean up temporary file: {e}")

    async def _load_template_from_excel(self, excel_path: str) -> Dict:
        """从 Excel 加载并编译报告模板.

        Args:
            excel_path: Excel 文件路径

        Returns:
            Dict: 符合 REPORT_TEMPLATE 结构的字典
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

            prompt = EXCEL_TO_TEMPLATE_PROMPT.format(excel_data=excel_data_str)
            logger.info("Sending Excel data to LLM for template compilation...")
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

        # 补全遗漏的一级目录
        # 注意：这里需要在补全“内容目录”后再计算集合，避免重复插入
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

        logger.debug("Level title mapping: %s", self._level_title_mapping)
        return df

    async def _collect_all_context(
        self,
        context_path: str = None,
        agent_memory=None,
        input_documents: list = None,
        intermediate_docs_dir: str = None,
    ) -> str:
        """收集并整合所有上下文数据源"""
        context_parts = []

        # 1. Agent记忆上下文
        if agent_memory:
            logger.info("Processing agent memory...")
            memory_content = await self._get_full_memory_context(agent_memory)
            context_parts.append("# Agent记忆上下文")
            context_parts.append(memory_content)
            context_parts.append("\n---\n")

        # 2. 主要上下文文件
        if context_path:
            logger.info(f"Reading main context file: {context_path}")
            main_context = await self._read_context(context_path)
            context_parts.append("# 主要上下文")
            context_parts.append(main_context)
            context_parts.append("\n---\n")

        # 3. 输入文档
        if input_documents:
            logger.info(f"Processing {len(input_documents)} input documents...")
            context_parts.append("# 输入文档内容")
            for doc_path in input_documents:
                try:
                    doc_content = await self._read_context(doc_path)
                    doc_name = os.path.basename(doc_path)
                    context_parts.append(f"## 文档: {doc_name}")
                    context_parts.append(doc_content)
                    context_parts.append("")
                except Exception as e:
                    logger.warning(f"Failed to read input document {doc_path}: {e}")
                    context_parts.append(f"## 文档: {os.path.basename(doc_path)} (读取失败)")
                    context_parts.append("")
            context_parts.append("\n---\n")

        # 4. 中间过程文档
        if intermediate_docs_dir and os.path.exists(intermediate_docs_dir):
            logger.info(f"Processing intermediate documents from: {intermediate_docs_dir}")
            intermediate_docs = await self._discover_intermediate_docs_smart(intermediate_docs_dir)
            if intermediate_docs:
                context_parts.append("# 中间过程文档")
                for doc_path in intermediate_docs:
                    try:
                        doc_content = await self._read_context(doc_path)
                        doc_name = os.path.basename(doc_path)
                        context_parts.append(f"## 中间文档: {doc_name}")
                        context_parts.append(doc_content)
                        context_parts.append("")
                    except Exception as e:
                        logger.warning(f"Failed to read intermediate document {doc_path}: {e}")
                context_parts.append("\n---\n")

        if not context_parts:
            logger.warning("No context sources provided, will generate report based on template requirements only")
            return ""

        return "\n".join(context_parts)

    def _create_work_directory(self, output_path: str, *, use_workspace_root: bool = False) -> str:
        """为中间文件创建工作目录"""
        return super()._create_work_directory(output_path, use_workspace_root=use_workspace_root)

    async def _generate_all_subsections_async(self, context_content: str, work_dir: str) -> Dict:
        """阶段1：异步生成所有子章节的初始内容"""
        all_tasks = []
        leaf_sections = self._collect_leaf_sections(self.report_template)

        for section_id, section_info in leaf_sections:
            task = self._generate_single_section(section_id, section_info, context_content, work_dir)
            all_tasks.append(task)

        logger.info(f"Starting parallel generation of {len(all_tasks)} sections...")
        results = await asyncio.gather(*all_tasks, return_exceptions=True)

        initial_subsections = {}
        for result in results:
            if isinstance(result, Exception):
                logger.error(f"Section generation failed: {result}")
                continue

            section_id, content_data = result
            initial_subsections[section_id] = content_data

        logger.info(
            f"Completed initial generation of {len([r for r in results if not isinstance(r, Exception)])} sections"
        )
        return initial_subsections

    async def _generate_single_section(self, section_id: str, section_info: Dict, context_content: str, work_dir: str):
        """生成单个章节内容"""
        title = section_info.get("title", "")
        requirements = section_info.get("requirements", "")
        instruction = section_info.get("generation_instruction", "")

        logger.info(f"Generating section {section_id}: {title}")

        # MC动作（instruction）优先，然后是 requirements
        if instruction and instruction.strip():
            final_prompt_content = instruction.strip()
        else:
            final_prompt_content = requirements

        content = await self._generate_section_content(context_content, final_prompt_content, section_id)

        filename = f"{work_dir}/initial_{section_id.replace('.', '_')}.md"
        Path(filename).parent.mkdir(parents=True, exist_ok=True)
        with open(filename, "w", encoding="utf-8") as f:
            f.write(f"# {title}\n\n{content}")

        section_data = {
            "title": title,
            "requirements": requirements,
            "content": content,
            "initial_file": filename,
        }

        return section_id, section_data

    async def _refine_all_sections_async(self, initial_sections: Dict, work_dir: str) -> Dict:
        """阶段2：使用滑动窗口方法优化内容（异步）"""
        if not initial_sections:
            return initial_sections

        # 获取有序的章节ID列表
        ordered_ids = sorted(initial_sections.keys(), key=self._section_sort_key)
        if len(ordered_ids) <= 1:
            return initial_sections

        logger.info(f"Starting sliding window refinement of {len(ordered_ids)} sections...")

        refine_tasks = []
        for idx, section_id in enumerate(ordered_ids):
            # 构建相邻章节上下文
            neighbor_blocks = []
            if idx > 0:
                prev_id = ordered_ids[idx - 1]
                prev = initial_sections[prev_id]
                neighbor_blocks.append(f"## {prev_id}. {prev['title']}\n{prev['content']}")
            if idx + 1 < len(ordered_ids):
                next_id = ordered_ids[idx + 1]
                nxt = initial_sections[next_id]
                neighbor_blocks.append(f"## {next_id}. {nxt['title']}\n{nxt['content']}")

            neighbor_context = "\n\n".join(neighbor_blocks).strip() or "无相邻章节"

            task = self._refine_single_section_async(
                section_id, initial_sections[section_id], neighbor_context, work_dir
            )
            refine_tasks.append(task)

        results = await asyncio.gather(*refine_tasks, return_exceptions=True)

        refined_sections: Dict[str, Dict] = {}
        for result in results:
            if isinstance(result, Exception):
                logger.error(f"Section refinement failed: {result}")
                continue
            section_id, data = result
            refined_sections[section_id] = data

        logger.info(f"Completed sliding window refinement of {len(refined_sections)} sections")
        return refined_sections

    async def _refine_single_section_async(
        self, section_id: str, section_data: dict, neighbor_context: str, work_dir: str
    ):
        """优化单个章节并保存"""
        logger.info(f"Refining section {section_id}")

        refined_content = await self._refine_content_with_llm(
            section_data["title"], section_data["content"], neighbor_context
        )

        filename = f"{work_dir}/refined_{section_id.replace('.', '_')}.md"
        Path(filename).parent.mkdir(parents=True, exist_ok=True)
        with open(filename, "w", encoding="utf-8") as f:
            f.write(f"# {section_data['title']}\n\n{refined_content}")

        refined_data = section_data.copy()
        refined_data["content"] = refined_content
        refined_data["refined_file"] = filename

        return section_id, refined_data

    async def _integrate_final_report(self, refined_subsections: Dict) -> str:
        """阶段3：整合为最终报告格式（支持树形结构渲染）"""
        logger.info("Integrating refined content into final report format...")

        parts: List[str] = [self._generate_header()]

        def render_node(section_id: str, section_info: Dict, depth: int):
            heading_level = min(depth + 2, 6)
            heading = "#" * heading_level

            # 获取标题：优先使用 section_info 中的 title，然后尝试从层级映射获取
            raw_title = section_info.get("title", "")
            if not raw_title or raw_title == section_id:
                if hasattr(self, "_level_title_mapping") and self._level_title_mapping:
                    raw_title = self._level_title_mapping.get(section_id, raw_title)

            title = self._strip_duplicate_number_prefix(section_id, raw_title)

            # 确保标题不为空
            if not title:
                title = raw_title if raw_title else section_id

            # 输出章节标题
            parts.append(f"\n{heading} {section_id}. {title}\n")
            logger.debug("Rendering section %s: %s (depth=%d)", section_id, title, depth)

            # 查找该章节的内容
            data = self._find_section_content(refined_subsections, section_id)
            has_subsections = bool(section_info.get("subsections"))

            # 输出内容（如果有）
            if data and data.get("content"):
                parts.append(f"{self._sanitize_section_content(data['content'], section_id, title)}\n")
            elif not has_subsections:
                parts.append("内容生成中...\n")

            # 递归处理子章节
            if has_subsections:
                for raw_id, child_id, child_info in self._iter_nodes_in_order(section_info["subsections"], section_id):
                    render_node(child_id, child_info, depth + 1)

        for raw_id, section_id, section_info in self._iter_nodes_in_order(self.report_template, ""):
            render_node(section_id, section_info, 0)

        parts.append(self._generate_footer())
        report = "".join(parts)

        logger.info(f"Report integration completed, total length: {len(report)} characters")
        return report

    def _find_section_content(self, refined_subsections: Dict, section_id: str) -> Optional[Dict]:
        """查找章节内容（支持多层级查找）"""
        # 直接查找
        if section_id in refined_subsections:
            return refined_subsections[section_id]

        # 尝试按父子级查找
        parts = section_id.split(".")
        if len(parts) >= 2:
            parent_id = parts[0]
            child_id = ".".join(parts[1:])
            if parent_id in refined_subsections:
                if section_id in refined_subsections[parent_id]:
                    return refined_subsections[parent_id][section_id]
                if child_id in refined_subsections[parent_id]:
                    return refined_subsections[parent_id][child_id]

        return None

    async def _quality_check_and_deduplicate(self, refined_sections: Dict) -> Dict:
        """使用LLM进行内容质量检查和去重。"""
        logger.info("Performing LLM-based content quality check...")

        # 收集所有章节内容（扁平结构）
        sections_content = ""
        section_map = {}

        for section_id, section_data in refined_sections.items():
            content = section_data.get("content", "")
            if content and len(content.strip()) > 50:
                title = section_data.get("title", "")
                sections_content += f"\n### {section_id} {title}\n{content}\n\n"
                section_map[section_id] = section_id

        if not sections_content:
            return refined_sections

        # 使用LLM进行质量检查
        try:
            prompt = QUALITY_CHECK_PROMPT.format(sections_content=sections_content)
            improved_content = await self._aask(prompt)

            # 解析：按章节标题分割
            if "## 优化后的内容" in improved_content:
                optimized_part = improved_content.split("## 优化后的内容", 1)[1]
            else:
                optimized_part = improved_content

            chunks = re.split(r"\n###\s+([^\s]+)\s+([^\n]+)\n", optimized_part)

            # 更新内容
            for idx in range(1, len(chunks), 3):
                if idx + 2 >= len(chunks):
                    break
                sec_id = chunks[idx].strip()
                content = chunks[idx + 2].strip()

                if sec_id in refined_sections and content:
                    refined_sections[sec_id]["content"] = content

        except Exception as e:
            logger.error(f"LLM quality check failed: {e}")

        return refined_sections

    async def _read_context(self, context_path: str) -> str:
        """从文件读取上下文内容"""
        try:
            result = await self.editor.read(context_path)
            return result.content if hasattr(result, "content") else str(result)
        except Exception as e:
            logger.error(f"Failed to read context file: {e}")
            return ""

    async def _get_full_memory_context(self, agent_memory) -> str:
        """获取完整的智能体记忆作为上下文"""
        try:
            # 如果 agent_memory 是字典，直接处理
            if isinstance(agent_memory, dict):
                context_parts = []
                context_parts.append("# Agent记忆上下文")
                context_parts.append("")

                # 处理字典中的信息
                for key, value in agent_memory.items():
                    if isinstance(value, list):
                        context_parts.append(f"**{key}**:")
                        for item in value:
                            context_parts.append(f"- {item}")
                    else:
                        context_parts.append(f"**{key}**: {value}")
                    context_parts.append("")

                context_content = "\n".join(context_parts)
                logger.info(f"Processed dict agent memory, generated context with {len(context_content)} characters")
                return context_content

            # 如果是真正的 agent memory 对象
            all_messages = agent_memory.get(0)  # 获取所有记忆，k=0表示返回所有

            if not all_messages:
                logger.warning("Agent memory is empty")
                return "Agent记忆为空，无法生成上下文"

            context_parts = []
            context_parts.append("# Agent完整记忆上下文")
            context_parts.append("")

            for i, msg in enumerate(all_messages):
                role_name = getattr(msg, "role", "unknown")

                if role_name == "user":
                    context_parts.append(f"**用户需求 {i+1}**: {msg.content}")
                elif role_name == "assistant":
                    context_parts.append(f"**系统回应 {i+1}**: {msg.content}")
                else:
                    context_parts.append(f"**记录 {i+1}**: {msg.content}")

                context_parts.append("")

            context_content = "\n".join(context_parts)
            logger.info(
                f"Extracted {len(all_messages)} messages from agent memory, generated context with {len(context_content)} characters"
            )
            return context_content

        except Exception as e:
            logger.error(f"Failed to extract context from agent memory: {e}")
            return "从agent记忆提取上下文失败，请检查记忆对象"

    async def _export_memory_to_file(self, agent_memory) -> str:
        """将智能体记忆导出到临时文件"""
        import tempfile

        try:
            memory_content = await self._get_full_memory_context(agent_memory)

            with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False, encoding="utf-8") as f:
                f.write(memory_content)
                temp_file_path = f.name

            logger.info(f"Agent memory exported to temporary file: {temp_file_path}")
            return temp_file_path

        except Exception as e:
            logger.error(f"Failed to export agent memory to file: {e}")
            raise

    async def _generate_section_content(self, context_content: str, requirements: str, section_id: str = None) -> str:
        """基于上下文和要求生成子章节内容"""
        if not context_content:
            return f"根据要求「{requirements}」生成的内容待补充..."

        context_content = self._filter_context_for_section(context_content, requirements)

        if section_id and section_id in SECTION_PROMPTS and self.report_template == REPORT_TEMPLATE:
            prompt = SECTION_PROMPTS[section_id].format(context_content=context_content)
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
        except Exception as e:
            logger.error(f"LLM content extraction failed: {e}")
            return f"根据要求「{requirements}」生成的内容待补充..."

    def _generate_header(self) -> str:
        """生成报告头部"""
        return """# 场景结构化报告

---
"""

    def _generate_footer(self) -> str:
        """生成报告尾部"""
        return "\n---\n"

    async def _refine_content_with_llm(self, current_title: str, content: str, neighbor_context: str) -> str:
        """使用LLM基于相邻内容优化当前内容

        Args:
            current_title: 当前子章节标题
            content: 当前内容
            neighbor_context: 相邻子章节的上下文

        Returns:
            str: 优化后的内容
        """
        if not content or "待补充" in content:
            return content

        prompt = SLIDING_WINDOW_REFINE_PROMPT.format(
            current_title=current_title, current_content=content, neighbor_context=neighbor_context
        )
        prompt = f"{prompt}\n\n{self._section_output_guard(current_title, '')}"

        try:
            refined_content = await self._aask(prompt)
            return refined_content.strip()
        except Exception as e:
            logger.error(f"LLM content refinement failed: {e}")
            return content
