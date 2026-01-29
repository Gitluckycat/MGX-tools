#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
统一的天瞳监控代码转换工具

支持多种输入（Mermaid 流程图 / 自然语言描述 / 标准 Python 脚本），
根据用户指定的输入类型选择对应提示词，生成符合天瞳规范的监控脚本。

注意：必须手动指定 input_type 参数，不支持自动推断。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Union

from metagpt.const import DEFAULT_WORKSPACE_ROOT
from metagpt.context import Context
from metagpt.llm import LLM
from metagpt.logs import logger
from metagpt.prompts.csair.tiantong_templates import (
    build_tiantong_fix_prompt,
    build_tiantong_mermaid_prompt,
    build_tiantong_natural_language_prompt,
    build_tiantong_optimization_prompt,
    build_tiantong_standard_py_prompt,
)
from metagpt.tools.libs.csair.mermaid_converter import MermaidConverter
from metagpt.tools.libs.csair.tiantong_code_tester import TiantongCodeTester
from metagpt.tools.tool_registry import register_tool
from metagpt.utils.common import CodeParser

TextSource = Union[str, Path]

SUPPORTED_INPUT_TYPES = {"mermaid", "natural_language", "standard_py"}
INPUT_TYPE_ALIASES = {
    "standard_python": "standard_py",
    "python": "standard_py",
    "py": "standard_py",
    "mermaid_flow": "mermaid",
}

PROMPT_BUILDERS = {
    "natural_language": build_tiantong_natural_language_prompt,
    "mermaid": build_tiantong_mermaid_prompt,
    "standard_py": build_tiantong_standard_py_prompt,
}


@register_tool(
    tags=[
        "code_conversion",
        "tiantong",
        "py文件",
        "monitoring",
        "ppt_flowchart",
        "mermaid_to_tiantong",
        "natural_language",
    ],
    include_functions=["convert"],
)
class TiantongUniversalConverter:
    """统一的天瞳监控代码转换器。

    支持三种输入形态（必须通过 input_type 参数手动指定）：
    - mermaid: Mermaid 流程图
    - natural_language: 自然语言描述
    - standard_py: 标准 Python 监控脚本

    根据指定的输入类型选择对应提示词模板进行天瞳代码生成，可根据需要继续
    扩写或优化，覆盖从流程/方案到规范脚本的完整链路。
    """

    # Default max retry attempts for test-fix loop
    DEFAULT_MAX_FIX_ITERATIONS = 3

    def __init__(self, max_fix_iterations: int = DEFAULT_MAX_FIX_ITERATIONS):
        """初始化转换器

        Args:
            max_fix_iterations: 测试-修复循环的最大迭代次数，默认为 3
        """
        self._context = Context()
        # 与 tiantong_flow_diagram_converter.py 对齐：使用默认 LLM 配置创建实例
        self.llm = LLM(context=self._context)
        self._tester = TiantongCodeTester()
        self._max_fix_iterations = max_fix_iterations

    # -------------------------------------------------------------------------
    # 基础工具函数
    # -------------------------------------------------------------------------
    def _resolve_path(self, path_like: Union[str, Path]) -> Path:
        path = Path(path_like)
        if not path.is_absolute():
            path = (DEFAULT_WORKSPACE_ROOT / path).resolve()
        return path

    @staticmethod
    def _looks_like_path(source: str) -> bool:
        """仅通过“后缀”判断字符串是否应被视为文件输入。

        规则（按用户要求）：
        - `Path` 对象由调用方分支直接按文件处理
        - `str` 只有在“以允许后缀结尾”时才尝试作为文件路径读取；否则一律视为直接内容
        """
        s = (source or "").strip()
        if not s:
            return False

        # 保护：内容型输入（Mermaid/代码块/多行或转义换行）一律视为内容，避免被当作“超长文件名”触发 OSError 36
        if "```" in s or "\n" in s or "\r" in s or "\\n" in s or "\\r" in s:
            return False

        # 文件名过长几乎不可能是合法路径（尤其在 Windows 上），直接视为内容
        if len(s) > 260:
            return False

        lowered = s.lower()
        # 仅通过后缀判断
        supported_suffixes = (
            ".py",
            ".mmd",
            ".mermaid",
            ".txt",
            ".md",
            ".ppt",
            ".pptx",
        )
        return lowered.endswith(supported_suffixes)

    def _read_source(self, source: TextSource) -> str:
        """支持直接输入字符串或文件路径；自动将 PPT 转换为 Mermaid。"""
        if isinstance(source, Path):
            path = self._resolve_path(source)
            if not path.exists():
                raise FileNotFoundError(f"文件不存在: {path}")
            return self._read_file_content(path)

        s = str(source)
        if self._looks_like_path(s):
            resolved = self._resolve_path(s)
            if resolved.exists():
                return self._read_file_content(resolved)
        return s

    def _read_file_content(self, path: Path) -> str:
        if path.suffix.lower() in {".ppt", ".pptx"}:
            return self._ppt_to_mermaid(path)
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() in {".mmd", ".mermaid", ".txt"} and len(text) > 5000:
            logger.warning("检测到大型 Mermaid/文本文件 ({})，建议在外部预处理以避免 LLM 命令体过长", path)
        return text

    def _ppt_to_mermaid(self, ppt_path: Path) -> str:
        """使用 MermaidConverter 将 PPT 转换为 Mermaid 描述。"""
        converter = MermaidConverter()
        mermaid_blocks = converter.ppt_flowchart_to_mermaid(str(ppt_path))
        if not mermaid_blocks:
            raise ValueError(f"PPT 转 Mermaid 失败: {ppt_path}")
        return "\n\n".join(mermaid_blocks)

    def _clean_code_output(self, text: str) -> str:
        """移除LLM返回中的Markdown代码块或前后缀噪声。"""
        cleaned_src = text.strip()
        if "```" in cleaned_src:
            parsed = CodeParser.parse_code(text=cleaned_src, lang="python")
            candidate = parsed if parsed else cleaned_src
        else:
            candidate = cleaned_src
        cleaned = candidate.strip()

        if cleaned.startswith("```"):
            newline_idx = cleaned.find("\n")
            cleaned = cleaned[newline_idx + 1 :] if newline_idx != -1 else ""
        if cleaned.endswith("```"):
            cleaned = cleaned[: cleaned.rfind("```")]

        return cleaned.strip()

    def _normalize_input_type(self, input_type: Optional[str]) -> Optional[str]:
        if not input_type:
            return None
        cleaned = input_type.strip().lower()
        canonical = INPUT_TYPE_ALIASES.get(cleaned, cleaned)
        if canonical not in SUPPORTED_INPUT_TYPES:
            raise ValueError(f"不支持的输入类型: {input_type}. 允许值: {', '.join(sorted(SUPPORTED_INPUT_TYPES))}")
        return canonical

    # -------------------------------------------------------------------------
    # 提示词构建
    # -------------------------------------------------------------------------
    def _build_generation_prompt(self, detected_type: str, content: str) -> str:
        builder = PROMPT_BUILDERS.get(detected_type)
        if not builder:
            raise ValueError(f"未找到对应的提示模板: {detected_type}")
        return builder(content)

    def _attach_metadata(self, prompt: str, metadata: Optional[Dict[str, Any]]) -> str:
        if not metadata:
            return prompt
        meta_json = json.dumps(metadata, ensure_ascii=False, indent=2)
        return f"{prompt}\n\n【额外上下文】\n{meta_json}"

    async def _generate_code_from_prompt(self, prompt: str) -> str:
        rsp = await self.llm.aask(prompt)
        return self._clean_code_output(rsp)

    # -------------------------------------------------------------------------
    # 测试与修复
    # -------------------------------------------------------------------------
    def _test_code(self, code: str, output_path: Path) -> Dict[str, Any]:
        """测试代码是否符合天瞳规范（需要先写入文件）"""
        output_path.write_text(code, encoding="utf-8")
        return self._tester.test_tiantong_code(output_path)

    async def _fix_code(self, code: str, error: str) -> str:
        """基于错误信息修复代码"""
        prompt = build_tiantong_fix_prompt(code, error)
        rsp = await self.llm.aask(prompt)
        return self._clean_code_output(rsp)

    async def _test_and_fix_loop(
        self, code: str, output_path: Path, stage_name: str
    ) -> tuple[str, bool, Optional[str]]:
        """测试-修复循环，直到通过或达到最大迭代次数

        Args:
            code: 待测试的代码
            output_path: 输出文件路径
            stage_name: 阶段名称（用于日志）

        Returns:
            tuple: (最终代码, 是否通过测试, 最后的错误信息)
        """
        current_code = code
        last_error = None

        for iteration in range(self._max_fix_iterations + 1):
            test_result = self._test_code(current_code, output_path)

            if test_result.get("success"):
                logger.debug("✓ {} 测试通过（迭代 {}）", stage_name, iteration)
                return current_code, True, None

            last_error = test_result.get("error", "未知错误")
            logger.warning("{} 测试失败（迭代 {}）: {}", stage_name, iteration, last_error)

            # Reached max iterations, stop trying
            if iteration >= self._max_fix_iterations:
                logger.error("{} 达到最大修复次数 {}，停止迭代", stage_name, self._max_fix_iterations)
                break

            # Try to fix the code
            logger.debug("{} 尝试修复代码（迭代 {}）...", stage_name, iteration + 1)
            current_code = await self._fix_code(current_code, last_error)

        return current_code, False, last_error

    # -------------------------------------------------------------------------
    # 优化代码
    # -------------------------------------------------------------------------
    async def _optimize_code(self, basic_code: str) -> str:
        """将基础代码优化为向量化实现"""
        prompt = build_tiantong_optimization_prompt(basic_code)
        rsp = await self.llm.aask(prompt)
        return self._clean_code_output(rsp)

    # -------------------------------------------------------------------------
    # 对外接口
    # -------------------------------------------------------------------------
    async def convert(
        self,
        source: TextSource,
        input_type: str,
        output_file: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        optimize: bool = True,
        save_basic_code: bool = False,
    ) -> Dict[str, Any]:
        """将多类输入转换为天瞳监控脚本。

        转换流程：
        1. 生成基础代码
        2. 测试基础代码是否符合天瞳规范，不通过则自动修复（最多迭代 max_fix_iterations 次）
        3. 如果 optimize=True 且基础代码通过测试，则进行优化
        4. 测试优化后代码，不通过则自动修复

        Args:
            source: 原始描述，可为：
                - Mermaid 流程图文本或 .mmd/.mermaid 文件路径
                - 自然语言说明文本或 .txt/.md 文件路径
                - 标准 Python 代码文本或 .py 文件路径
            input_type: 必须指定输入类型，支持：
                - "mermaid": Mermaid 流程图
                - "natural_language": 自然语言描述
                - "standard_py": 标准 Python 脚本
            output_file: 目标脚本路径，若未提供则默认写入工作目录下 `tiantong_universal_output.py`。
            metadata: 额外的上下文信息，作为补充说明附加到 Prompt 中（例如告警策略、业务备注等）。
            optimize: 是否在基础代码通过测试后执行向量化优化步骤。
            save_basic_code: 当开启 optimize 时是否额外落地基础版本代码。

        Returns:
            dict: 精简结果，包含 `success`、`output_file`、`detected_type`、`test_passed` 等字段。
            工具在成功时会直接把生成的天瞳脚本写入 `output_file`，调用方无需再额外使用 Editor 写入。

        Raises:
            ValueError: 当 input_type 未指定或不支持时抛出。
        """
        try:
            # Validate input_type is provided
            if not input_type:
                raise ValueError(
                    f"必须指定 input_type 参数。支持的类型: {', '.join(sorted(SUPPORTED_INPUT_TYPES))}"
                )

            detected_type = self._normalize_input_type(input_type)
            logger.debug("用户指定输入类型: {}", detected_type)

            # Prepare output path
            target_path = output_file or DEFAULT_WORKSPACE_ROOT / "tiantong_universal_output.py"
            output_path = self._resolve_path(target_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)

            raw_content = self._read_source(source)

            prompt = self._build_generation_prompt(detected_type, raw_content)
            prompt = self._attach_metadata(prompt, metadata)

            # Stage 1: Generate basic code
            logger.info("阶段 1/3：生成基础天瞳代码...")
            basic_code = await self._generate_code_from_prompt(prompt)
            logger.debug("✓ 基础代码生成完成，{} 字符", len(basic_code))

            # Stage 2: Test and fix basic code
            logger.info("阶段 2/3：测试基础代码...")
            basic_code, basic_passed, basic_error = await self._test_and_fix_loop(
                basic_code, output_path, "基础代码"
            )

            if not basic_passed:
                # Basic code failed even after fixes, return with error
                return {
                    "success": False,
                    "output_file": str(output_path),
                    "detected_type": detected_type,
                    "test_passed": False,
                    "error": f"基础代码未通过天瞳规范测试: {basic_error}",
                }

            # Save basic code if requested
            if save_basic_code:
                basic_path = output_path.parent / f"{output_path.stem}_basic{output_path.suffix}"
                basic_path.write_text(basic_code, encoding="utf-8")
                logger.debug("基础代码已保存到: {}", basic_path)

            final_code = basic_code
            final_passed = True
            final_error = None

            # Stage 3: Optimize and test (optional)
            if optimize:
                logger.info("阶段 3/3：优化代码...")
                optimized_code = await self._optimize_code(basic_code)
                logger.debug("✓ 优化代码生成完成，{} 字符", len(optimized_code))

                # Test and fix optimized code
                logger.info("测试优化后代码...")
                optimized_code, opt_passed, opt_error = await self._test_and_fix_loop(
                    optimized_code, output_path, "优化代码"
                )

                if opt_passed:
                    final_code = optimized_code
                    final_passed = True
                else:
                    # Optimization failed tests, fall back to basic code
                    logger.warning("优化代码未通过测试，回退到基础代码: {}", opt_error)
                    final_code = basic_code
                    final_passed = True  # Basic code passed
                    final_error = f"优化代码未通过测试（已回退到基础代码）: {opt_error}"
            else:
                logger.debug("阶段 3/3：跳过优化（optimize=False）")

            # Write final code to output
            output_path.write_text(final_code, encoding="utf-8")
            saved_path = str(output_path)

            result: Dict[str, Any] = {
                "success": True,
                "output_file": saved_path,
                "message": "TiantongUniversalConverter finished",
                "detected_type": detected_type,
                "test_passed": final_passed,
            }
            if final_error:
                result["warning"] = final_error

            return result

        except Exception as err:
            return {"success": False, "error": str(err)}
