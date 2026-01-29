#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
@Time    : 2025/11/12
@Author  : Draft
@File    : tiantong_code_optimizer.py
"""
import re
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Union

from metagpt.const import DEFAULT_WORKSPACE_ROOT
from metagpt.llm import LLM
from metagpt.logs import logger
from metagpt.prompts.csair.tiantong_templates import (
    build_tiantong_optimization_prompt,
)
from metagpt.tools.tool_registry import register_tool

TextSource = Union[str, Path]
BatchOptimizeItem = Union[
    TextSource,
    Sequence[Any],
    Dict[str, Any],
]


@register_tool(
    tags=["code_optimization", "csair", "vectorization", "performance"],
    include_functions=["optimize_tiantong_code"],
)
class TiantongCodeOptimizer:
    """天瞳代码优化器（草稿版）。

    - 基于南航 Python 优化规则 v2，将天瞳基础代码优化为向量化实现。
    - 支持单文件、字符串内容以及批量处理场景。
    """

    def __init__(self):
        self.llm = LLM()

    def _resolve_path(self, path_like: Union[str, Path]) -> Path:
        path = Path(path_like)
        if not path.is_absolute():
            path = (DEFAULT_WORKSPACE_ROOT / path).resolve()
        return path

    def _read_file(self, file_path: Union[str, Path]) -> str:
        """读取文件内容。"""
        path = Path(file_path)
        if not path.exists():
            path = DEFAULT_WORKSPACE_ROOT / path
        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")
        return path.read_text(encoding="utf-8")

    def _clean_generated_code(self, code: str) -> str:
        """清理 LLM 生成的代码文本。"""
        code = re.sub(r"```python\n?", "", code)
        code = re.sub(r"```\n?", "", code)
        lines = code.split("\n")
        cleaned_lines = []
        prev_empty = False
        for line in lines:
            is_empty = not line.strip()
            if is_empty and prev_empty:
                continue
            cleaned_lines.append(line)
            prev_empty = is_empty
        return "\n".join(cleaned_lines)

    async def optimize_tiantong_code(
        self,
        code_file: Optional[Union[str, Path]] = None,
        code_content: Optional[str] = None,
        output_file: Optional[Union[str, Path]] = None,
    ) -> Dict[str, Any]:
        """优化天瞳基础代码为向量化实现。"""
        try:
            if code_content and code_content.strip():
                basic_code = code_content
                logger.info("使用提供的代码内容进行优化")
                source_path = None
            elif code_file:
                resolved = self._resolve_path(code_file)
                logger.info(f"读取基础代码文件: {resolved}")
                basic_code = self._read_file(resolved)
                source_path = str(resolved)
            else:
                raise ValueError("必须提供 code_file 或 code_content 之一")

            prompt = build_tiantong_optimization_prompt(basic_code)
            optimized_code = await self.llm.aask(prompt)
            optimized_code = self._clean_generated_code(optimized_code)

            saved_path = None
            if output_file:
                output_path = Path(output_file)
                if not output_path.is_absolute():
                    output_path = DEFAULT_WORKSPACE_ROOT / output_path
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(optimized_code, encoding="utf-8")
                saved_path = str(output_path.resolve())
                logger.info(f"优化结果已保存: {saved_path}")

            return {
                "success": True,
                "optimized_code": optimized_code,
                "code_file": source_path,
                "output_file": saved_path,
            }

        except FileNotFoundError as err:
            logger.error(f"文件不存在: {err}")
            return {"success": False, "error": f"文件不存在: {err}"}
        except Exception as err:  # pylint: disable=broad-except
            logger.error(f"优化失败: {err}")
            return {"success": False, "error": f"优化失败: {err}"}

    def _normalize_batch_item(
        self,
        item: BatchOptimizeItem,
        output_dir: Optional[Union[str, Path]],
        index: int,
    ) -> Dict[str, Any]:
        """将批量输入项统一为标准格式。"""
        source: Optional[TextSource] = None
        output_name: Optional[str] = None
        extra: Dict[str, Any] = {}

        if isinstance(item, dict):
            source = item.get("input") or item.get("source") or item.get("code_file")
            output_name = item.get("output_file") or item.get("filename")
            extra = {
                k: v for k, v in item.items() if k not in {"input", "source", "code_file", "output_file", "filename"}
            }
        elif isinstance(item, (tuple, list)):
            if not item:
                raise ValueError("批量输入中的列表/元组为空")
            source = item[0]
            if len(item) > 1:
                output_name = item[1]
            if len(item) > 2 and isinstance(item[2], dict):
                extra = item[2]
        else:
            source = item

        if source is None:
            raise ValueError("批量输入项缺少有效的基础代码来源")

        content: Optional[str] = None
        source_path: Optional[Path] = None
        if isinstance(source, (str, Path)):
            candidate_path = Path(source)
            if candidate_path.suffix.lower() == ".py" and candidate_path.exists():
                source_path = self._resolve_path(candidate_path)
            else:
                try:
                    resolved = self._resolve_path(candidate_path)
                    if resolved.exists():
                        source_path = resolved
                except Exception:  # noqa: BLE001
                    content = str(source)
        else:
            content = str(source)

        if source_path is None and content is None:
            # treat as raw text
            content = str(source)

        output_file = None
        if output_name:
            output_path = Path(output_name)
            if output_dir:
                output_path = Path(output_dir) / output_path
            output_file = str(output_path)
        elif output_dir:
            output_file = str(Path(output_dir) / f"tiantong_optimized_{index}.py")

        return {
            "source_path": source_path,
            "code_content": content,
            "output_file": output_file,
            "extra": extra,
        }

    async def optimize_batch(
        self,
        code_files: Union[Sequence[BatchOptimizeItem], Dict[str, str]],
        output_dir: Optional[Union[str, Path]] = None,
    ) -> Dict[str, Any]:
        """批量优化多个天瞳基础代码。"""
        if isinstance(code_files, dict):
            batch_entries: Sequence[BatchOptimizeItem] = [
                {"input": src, "output_file": dst} for src, dst in code_files.items()
            ]
        else:
            batch_entries = code_files

        results = []
        success_count = 0

        for idx, item in enumerate(batch_entries):
            try:
                normalized = self._normalize_batch_item(item, output_dir, idx)
                source_path = normalized["source_path"]
                code_content = normalized["code_content"]
                output_file = normalized["output_file"]

                result = await self.optimize_tiantong_code(
                    code_file=source_path,
                    code_content=code_content,
                    output_file=output_file,
                )
                result.update(
                    {
                        "index": idx,
                        "source": str(source_path) if source_path else "<inline>",
                        "requested_output": output_file,
                    }
                )
            except Exception as err:  # pylint: disable=broad-except
                result = {
                    "success": False,
                    "error": f"批量项处理失败: {err}",
                    "index": idx,
                }

            if result.get("success"):
                success_count += 1
            results.append(result)

        return {
            "total": len(batch_entries),
            "success": success_count,
            "failed": len(batch_entries) - success_count,
            "results": results,
        }
