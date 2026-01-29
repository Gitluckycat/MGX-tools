#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""天瞳脚本转换工具

将机器学习任务的预测代码文件转换为符合天瞳脚本规范的推理代码。
"""

from pathlib import Path
from typing import Any, ClassVar, Dict, List, Optional, Union

import nbformat
from nbconvert import PythonExporter
from pydantic import BaseModel

from metagpt.const import DEFAULT_WORKSPACE_ROOT
from metagpt.llm import LLM
from metagpt.logs import logger
from metagpt.prompts.csair.tiantong_templates import (
    DEFAULT_ALERT_NAMES,
    GENERAL_CONVERSION_PROMPT,
)
from metagpt.tools.tool_registry import register_tool
from metagpt.utils.common import CodeParser
from metagpt.utils.csair.adaboost_converter import AdaBoostTiantongConverter
from metagpt.utils.csair.gradient_boost_converter import (
    GradientBoostTiantongConverter,
)
from metagpt.utils.csair.isolation_forest import IsolationForestTiantongConverter
from metagpt.utils.csair.logistic_regression import (
    LogisticRegressionTiantongConverter,
)
from metagpt.utils.csair.random_forest import RandomForestTiantongConverter
from metagpt.utils.csair.svm_converter import SVMTiantongConverter


class TiantongScriptConverter(BaseModel):
    """天瞳脚本转换核心类

    使用LLM将机器学习任务的预测代码文件转换为符合天瞳脚本规范的推理代码。
    支持自动分析输入代码并生成标准化的告警检测代码。
    """

    llm: Optional[Any] = None

    CONVERSION_PROMPT: ClassVar[str] = GENERAL_CONVERSION_PROMPT

    def __init__(self, **data):
        if "llm" not in data:
            data["llm"] = LLM()
        super().__init__(**data)

    def _read_file_content(self, file_path: Union[str, Path]) -> str:
        """读取文件内容，支持 .py 和 .ipynb 文件格式"""
        try:
            file_path = Path(file_path)
            suffix = file_path.suffix.lower()

            if suffix == ".ipynb":
                with open(file_path, "r", encoding="utf-8") as f:
                    notebook = nbformat.read(f, as_version=4)
                exporter = PythonExporter()
                source_code, _ = exporter.from_notebook_node(notebook)
                return source_code
            elif suffix == ".py":
                return file_path.read_text(encoding="utf-8")

        except FileNotFoundError as fe:
            logger.warning(f"文件不存在: {fe}")
        except UnicodeDecodeError as ue:
            logger.warning(f"文件编码错误: {ue}")
        except Exception as e:
            logger.warning(f"读取文件内容失败: {e}")

        return ""

    async def _convert_with_llm(
        self, original_code: str, alert_name: Optional[str] = None, detection_target: Optional[str] = None
    ) -> str:
        """使用LLM转换代码"""
        try:
            prompt = self.CONVERSION_PROMPT.format(original_code=original_code)

            if alert_name or detection_target:
                additional_info = "\n\n### 额外要求：\n"
                if alert_name:
                    additional_info += f"- 告警名称：{alert_name}\n"
                if detection_target:
                    additional_info += f"- 检测目标：{detection_target}\n"
                prompt += additional_info

            response = await self.llm.aask(prompt)
            return self._extract_code_from_response(response)

        except ConnectionError as ce:
            logger.error(f"LLM连接失败: {ce}")
            raise
        except TimeoutError as te:
            logger.error(f"LLM请求超时: {te}")
            raise
        except Exception as e:
            logger.error(f"LLM转换失败: {e}")
            raise

    def _extract_code_from_response(self, response: str) -> str:
        """从LLM响应中提取代码"""
        try:
            code = CodeParser.parse_code(response, lang="python")
            return self._clean_code_format(code)
        except Exception as e:
            logger.warning(f"代码解析失败，使用原始响应: {e}")
            return self._clean_code_format(response.strip())

    def _clean_code_format(self, code: str) -> str:
        """清理代码中的markdown格式标记"""
        lines = [line for line in code.split("\n") if not line.strip().startswith("```")]
        return "\n".join(lines)

    def _extract_code_from_notebook(self, notebook_path: Path) -> str:
        """从Jupyter notebook中提取代码"""
        try:
            with open(notebook_path, "r", encoding="utf-8") as f:
                notebook = nbformat.read(f, as_version=4)
            exporter = PythonExporter()
            source_code, _ = exporter.from_notebook_node(notebook)
            return source_code
        except FileNotFoundError as fe:
            logger.warning(f"Notebook文件不存在: {fe}")
        except Exception as e:
            logger.warning(f"提取Notebook代码失败: {e}")

        return ""

    def _safe_read_text_file(
        self,
        file_path: Path,
        feature_cols: Optional[List[str]] = None,
        max_lines: int = 200,
        max_chars: int = 10000,
        max_line_length: int = 500,
    ) -> str:
        """安全读取文本文件，智能截断大文件并跳过过长行"""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.readlines()

            # 过滤掉过长的行
            filtered_lines = []
            skipped_count = 0
            for line in lines:
                if len(line) <= max_line_length:
                    filtered_lines.append(line)
                else:
                    skipped_count += 1

            if skipped_count > 0:
                logger.info(f"文件 {file_path} 跳过了 {skipped_count} 行过长的行（超过 {max_line_length} 字符）")

            lines = filtered_lines
            if len(lines) <= max_lines:
                content = "".join(lines)
                if len(content) <= max_chars:
                    return content

            if feature_cols:
                first_match = len(lines)
                last_match = -1

                for i, line in enumerate(lines):
                    if any(feature in line for feature in feature_cols):
                        first_match = min(first_match, i)
                        last_match = max(last_match, i)

                if last_match >= 0:
                    # 确保包含文件开头的导入语句
                    import_end = 0
                    for i, line in enumerate(lines[:50]):  # 检查前50行
                        if line.strip().startswith(("import ", "from ")) or line.strip().startswith("#"):
                            import_end = i + 1

                    start = max(0, min(first_match - 20, import_end))
                    end = min(len(lines), last_match + 20)

                    # 确保字符数不超限
                    selected_lines = lines[start:end]
                    content = "".join(selected_lines)
                    if len(content) > max_chars:
                        # 如果仍然太长，进一步缩减范围
                        reduced_end = start + 100  # 最多取100行
                        selected_lines = lines[start : min(end, reduced_end)]
                        content = "".join(selected_lines)

                    logger.info(
                        f"文件 {file_path} 共 {len(lines)} 行，智能截断为第 {start+1}-{start+len(selected_lines)} 行，字符数: {len(content)}"
                    )
                    return content

            # 默认截断：取前面部分，确保字符数不超限
            selected_lines = []
            total_chars = 0
            for line in lines[:max_lines]:
                if total_chars + len(line) <= max_chars:
                    selected_lines.append(line)
                    total_chars += len(line)
                else:
                    break

            logger.warning(f"文件 {file_path} 共 {len(lines)} 行，截断为前 {len(selected_lines)} 行，字符数: {total_chars}")
            return "".join(selected_lines)

        except FileNotFoundError as fe:
            logger.error(f"文件不存在 {file_path}: {fe}")
        except PermissionError as pe:
            logger.error(f"文件权限不足 {file_path}: {pe}")
        except UnicodeDecodeError as ue:
            logger.error(f"文件编码错误 {file_path}: {ue}")
        except Exception as e:
            logger.error(f"读取文件 {file_path} 失败: {e}")

        return ""

    def _load_feature_engineering_code(
        self, feature_engineering_input: str, feature_cols: Optional[List[str]] = None
    ) -> str:
        """加载特征工程代码"""
        if "." in feature_engineering_input and feature_engineering_input.endswith((".py", ".txt", ".ipynb")):
            try:
                file_path = DEFAULT_WORKSPACE_ROOT / feature_engineering_input
                if feature_engineering_input.endswith(".ipynb"):
                    return self._extract_code_from_notebook(file_path)

                return self._safe_read_text_file(file_path, feature_cols)
            except Exception as e:
                logger.warning(f"加载特征工程代码文件失败: {e}")
                pass
        return feature_engineering_input

    def _search_feature_engineering_code(self, feature_cols: List[str]) -> Optional[str]:
        """根据特征名在工作区中搜索特征工程代码"""
        try:
            files = list(DEFAULT_WORKSPACE_ROOT.rglob("*.py")) + list(DEFAULT_WORKSPACE_ROOT.rglob("*.ipynb"))
            files = [f for f in files if not any(x in str(f) for x in ["__pycache__", ".git", "test_"])]

            best_content = None
            max_matches = 0

            for file_path in files:
                try:
                    content = (
                        self._extract_code_from_notebook(file_path)
                        if file_path.suffix == ".ipynb"
                        else self._safe_read_text_file(file_path, feature_cols)
                    )
                    matches = sum(1 for feature in feature_cols if feature in content)
                    if matches > max_matches:
                        max_matches = matches
                        best_content = content
                except Exception as e:
                    logger.debug(f"处理文件 {file_path} 时出错: {e}")
                    continue

            return best_content if max_matches > 0 else None
        except Exception as e:
            logger.warning(f"搜索特征工程代码失败: {e}")
            return None

    def _get_feature_engineering_code(self, feature_cols: List[str]) -> str:
        """自动获取特征工程代码"""
        auto_found_code = self._search_feature_engineering_code(feature_cols)
        return auto_found_code or "return [df[col].iloc[-1] if col in df.columns else 0.0 for col in FEATURE_COLS]"

    def _add_indentation(self, code: str, indent_level: int = 1, indent_size: int = 4, normalize: bool = True) -> str:
        """为代码添加缩进

        Args:
            code: 原始代码字符串
            indent_level: 缩进级别（默认1级）
            indent_size: 每级缩进的空格数（默认4个空格）
            normalize: 是否先标准化现有缩进（默认True）

        Returns:
            str: 添加缩进后的代码
        """
        if not code.strip():
            return code

        lines = code.split("\n")

        # 如果需要标准化，先移除现有缩进并重新计算
        if normalize:
            lines = self._normalize_indentation(lines)

        # 添加目标缩进
        target_indent = " " * (indent_level * indent_size)
        indented_lines = []

        for line in lines:
            if line.strip():  # 非空行添加缩进
                indented_lines.append(target_indent + line)
            else:  # 空行保持原样
                indented_lines.append(line)

        return "\n".join(indented_lines)

    def _normalize_indentation(self, lines: List[str]) -> List[str]:
        """标准化代码缩进，移除公共前导空格"""
        non_empty_lines = [line for line in lines if line.strip()]
        if not non_empty_lines:
            return lines

        # 找到最小缩进
        min_indent = min(len(line) - len(line.lstrip()) for line in non_empty_lines)

        # 移除公共缩进
        normalized_lines = []
        for line in lines:
            if line.strip():
                normalized_lines.append(line[min_indent:] if len(line) > min_indent else line.lstrip())
            else:
                normalized_lines.append("")

        return normalized_lines

    async def convert_to_tiantong(
        self,
        input_files: Union[str, Path, List[Union[str, Path]]],
        output_file: Optional[Union[str, Path]] = None,
        alert_name: Optional[str] = None,
        detection_target: Optional[str] = None,
        threshold: float = 0.5,
    ) -> Dict[str, Any]:
        """转换预测代码文件为天瞳规范的推理代码

        将机器学习任务的预测代码文件转换为符合天瞳脚本规范的推理代码，
        支持单文件或多文件输入，自动合并代码并生成标准化的告警检测代码。
        支持 .py 和 .ipynb 文件格式，.ipynb 文件会自动转换为 Python 代码。

        Args:
            input_files: 输入的预测代码文件路径，支持单文件和多文件
            output_file: 输出文件路径，可选
            alert_name: 告警名称，可选
            detection_target: 检测目标描述，可选
            threshold: float = 0.5  阈值判断异常，可选
        Returns:
            Dict[str, Any]: 转换结果字典
                {
                    "success": bool,           # 转换是否成功
                    "converted_code": str,     # 转换后的天瞳规范代码
                    "input_files": List[str],  # 成功读取的输入文件列表
                    "output_file": str,        # 输出文件路径（如果指定）
                    "error": str               # 错误信息（仅在失败时存在）
                }
        """
        try:
            # 处理输入文件
            file_list = [input_files] if isinstance(input_files, (str, Path)) else input_files
            if not file_list:
                raise ValueError("输入文件列表为空")

            # 合并代码
            combined_code = ""
            readable_files = []
            for file_path in file_list:
                code = self._read_file_content(file_path)
                if code:
                    if len(file_list) > 1:
                        combined_code += f"\n# === 来自文件: {file_path} ===\n"
                    combined_code += code + "\n"
                    readable_files.append(str(file_path))

            if not combined_code:
                raise ValueError("无法读取任何文件内容")

            # 转换代码
            converted_code = await self._convert_with_llm(combined_code, alert_name, detection_target)

            # 保存输出文件到工作目录
            if output_file:
                output_path = DEFAULT_WORKSPACE_ROOT / output_file
                output_path.write_text(converted_code, encoding="utf-8")

            return {
                "success": True,
                "converted_code": converted_code,
                "input_files": readable_files,
                "output_file": str(DEFAULT_WORKSPACE_ROOT / output_file) if output_file else None,
            }

        except ValueError as ve:
            return {"success": False, "error": f"参数错误: {ve}"}
        except FileNotFoundError as fe:
            return {"success": False, "error": f"文件不存在: {fe}"}
        except Exception as e:
            return {"success": False, "error": f"转换失败: {e}"}


@register_tool(
    tags=[
        "code_conversion",
        "tiantong",
        "random_forest",
        "isolation_forest",
        "logistic_regression",
        "gradient_boost",
        "adaboost",
        "svm",
    ],
    include_functions=["convert_prediction_to_inference"],
)
class TiantongConverter:
    """天瞳脚本转换工具
    将机器学习任务的预测代码文件转换为符合天瞳脚本规范的推理代码。
    支持单文件或多文件输入，输出统一为单个天瞳规范文件。
    支持通过model_type参数指定不同模型类型的专门转换逻辑。
    """

    def __init__(self):
        self.converter = TiantongScriptConverter()

        # 转换器映射表：{model_type: converter_class}
        self.converter_map = {
            "random_forest": RandomForestTiantongConverter,
            "isolation_forest": IsolationForestTiantongConverter,
            "logistic_regression": LogisticRegressionTiantongConverter,
            "gradient_boost": GradientBoostTiantongConverter,
            "adaboost": AdaBoostTiantongConverter,
            "svm": SVMTiantongConverter,
        }

    async def convert_prediction_to_inference(
        self,
        input_files: Optional[Union[str, List[str]]] = None,
        output_file: Optional[str] = None,
        alert_name: Optional[str] = None,
        detection_target: Optional[str] = None,
        model_type: Optional[str] = None,
        threshold: float = 0.5,
    ) -> str:
        """将工作区内的代码文件转换为天瞳规范的推理代码

        这是天瞳脚本转换工具的主要接口函数，它会自动查找工作区中的 `code.ipynb` 文件，
        并将其与 `input_files` (如果提供) 一起转换为符合天瞳系统规范的告警检测代码。
        支持不同模型类型的专门转换逻辑。

        Args:
            input_files: (可选) 指定一个额外的输入文件路径，将与自动查找的 `code.ipynb` 一起处理。
            output_file: 输出文件路径，可选
                - 指定保存转换后代码的文件路径
                - 例如："tiantong_alert_script.py"
            alert_name: 告警名称，可选
                - 自定义告警的名称标识
                - 例如："轴承温度异常告警"、"压力超限检测"
            detection_target: 检测目标描述，可选
                - 描述具体的检测目标和异常类型
                - 例如："检测轴承温度是否超过安全阈值"
            model_type: 模型类型，可选
                - "random_forest": 使用随机森林专门转换逻辑
                - "isolation_forest": 使用孤立森林专门转换逻辑
                - "logistic_regression": 使用逻辑回归专门转换逻辑
                - "gradient_boost": 使用梯度提升专门转换逻辑
                - "adaboost": 使用AdaBoost专门转换逻辑
                - "svm": 使用支持向量机专门转换逻辑
                - None 或其他值: 使用通用LLM转换逻辑
            threshold: 告警阈值
                - 该值代表告警/异常判断的阈值，供转换器在生成的天瞳推理脚本里决定预测得分何时触发告警
        Returns:
            str: 转换结果的状态信息
                - 成功时：返回 "✓ 成功转换 N 个文件为天瞳规范代码"
                - 失败时：返回 "✗ 转换失败: 错误原因"
                - 异常时：返回 "转换异常: 异常信息"
        """
        try:
            # 根据模型类型选择转换方式
            if model_type and model_type in self.converter_map:
                # 使用专门的模型转换器
                converter_class = self.converter_map[model_type]
                converter = converter_class()

                # 准备转换参数
                convert_params = {
                    "model_file": input_files or [],
                    "output_file": output_file,
                    "alert_name": alert_name or DEFAULT_ALERT_NAMES[model_type],
                    "detection_target": detection_target or "检测数据异常模式",
                    "threshold": threshold or 0.5,
                }

                result = await converter.convert_model_to_tiantong(**convert_params)

                if not result["success"]:
                    return f"✗ 转换失败: {result['error']}"

                # 生成结果信息
                return self._format_model_conversion_result(model_type, result)
            else:
                input_paths = []

                # 自动查找 code.ipynb
                notebook_path = next(DEFAULT_WORKSPACE_ROOT.rglob("code.ipynb"), None)
                if notebook_path:
                    input_paths.append(notebook_path)

                # 添加指定的 input_files
                if input_files:
                    files_to_process = []
                    if isinstance(input_files, str):
                        files_to_process.append(input_files)
                    elif isinstance(input_files, list):
                        files_to_process.extend(input_files)

                    for f_path in files_to_process:
                        input_file_path = Path(f_path)
                        if input_file_path.exists():
                            if input_file_path not in input_paths:
                                input_paths.append(input_file_path)
                        else:
                            logger.warning(f"指定的输入文件不存在，将被忽略: {f_path}")

                if not input_paths:
                    return "✗ 转换失败: 在工作区中未找到 code.ipynb 文件，也未提供有效的 input_file。"
                # 使用通用LLM转换逻辑
                result = await self.converter.convert_to_tiantong(
                    input_paths, output_file, alert_name, detection_target, threshold
                )

                if not result["success"]:
                    return f"✗ 转换失败: {result['error']}"

                file_count = len(result["input_files"])
                output_info = f"\n📁 输出文件: {result['output_file']}" if result["output_file"] else ""

                return f"✓ 成功转换 {file_count} 个文件为天瞳规范代码{output_info}"

        except Exception as e:
            return f"转换异常: {e}"

    def _format_model_conversion_result(self, model_type: str, result: Dict[str, Any]) -> str:
        """格式化模型转换结果信息"""
        output_info = f"\n📁 输出文件: {result['output_file']}" if result.get("output_file") else ""

        # 构建模型信息
        model_info_parts = []
        if "n_trees" in result:
            model_info_parts.append(f"🌲 树数量: {result['n_trees']}")
        if "n_features" in result:
            model_info_parts.append(f"📊 特征数量: {result['n_features']}")
        if "sample_size" in result:
            model_info_parts.append(f"📏 样本大小: {result['sample_size']}")
        if "model_type" in result:
            model_info_parts.append(f"🔍 模型类型: {result['model_type']}")

        model_info = f"\n{chr(10).join(model_info_parts)}" if model_info_parts else ""
        model_name = DEFAULT_ALERT_NAMES.get(model_type, f"{model_type}模型")

        return f"✓ 成功转换{model_name}为天瞳规范代码{model_info}{output_info}"

    def get_supported_model_types(self) -> List[str]:
        """获取支持的模型类型列表

        Returns:
            List[str]: 支持的模型类型列表
        """
        return list(self.converter_map.keys())

    def is_model_type_supported(self, model_type: str) -> bool:
        """检查模型类型是否支持

        Args:
            model_type: 模型类型

        Returns:
            bool: 是否支持该模型类型
        """
        return model_type in self.converter_map
