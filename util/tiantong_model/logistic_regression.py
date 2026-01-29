#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逻辑回归天瞳转换器

专门用于将训练好的逻辑回归模型转换为天瞳规范的告警检测代码。
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from metagpt.const import DEFAULT_WORKSPACE_ROOT
from metagpt.logs import logger
from metagpt.prompts.csair.tiantong_templates import (
    BASE_CODE_HEADER,
    DEFAULT_ALERT_LEVEL,
    DEFAULT_ALERT_NAMES,
    DEFAULT_DETECTION_TARGET,
    DEFAULT_THRESHOLD,
    LOGISTIC_REGRESSION_CONFIG,
    MAIN_COMPUTE_FUNCTION,
    MATH_IMPORT,
    SAFE_CONVERT_FUNCTION,
    get_current_date,
)

from .base import BaseTiantongConverter


class LogisticRegressionTiantongConverter(BaseTiantongConverter):
    """专用逻辑回归天瞳转换器

    专门用于将训练好的逻辑回归模型转换为天瞳规范的告警检测代码。
    提供稳定、可靠的转换功能，不依赖LLM。
    """

    def _is_valid_model(self, model) -> bool:
        """检查是否是逻辑回归且有必要属性"""
        if hasattr(model, "coef_") and hasattr(model, "intercept_"):
            logger.info("模型具有coef_和intercept_属性")
            return True
        else:
            logger.warning("模型缺少coef_或intercept_属性，可能是版本兼容性问题")
            return False

    def extract_feature_names(self, model) -> List[str]:
        """从模型中提取特征列名

        Args:
            model: 训练好的模型对象

        Returns:
            List[str]: 特征列名列表
        """
        return self.extract_feature_names_from_model(model)

    def extract_model_parameters(self, model) -> Dict[str, Any]:
        """从逻辑回归模型中提取参数

        Args:
            model: 训练好的sklearn LogisticRegression对象

        Returns:
            Dict: 包含模型参数的字典
        """
        try:
            # 检查模型类型
            if not hasattr(model, "coef_") or not hasattr(model, "intercept_"):
                raise ValueError("输入的模型不是有效的逻辑回归模型")

            # 提取系数和截距
            coef = model.coef_.tolist() if hasattr(model.coef_, "tolist") else model.coef_
            intercept = model.intercept_.tolist() if hasattr(model.intercept_, "tolist") else model.intercept_

            # 处理多分类情况
            if len(coef) == 1:
                # 二分类
                coef = coef[0]
                intercept = intercept[0] if isinstance(intercept, list) else intercept
                model_type = "binary_classification"
            else:
                # 多分类
                model_type = "multiclass_classification"

            # 获取类别标签
            classes = getattr(model, "classes_", [0, 1]).tolist()

            return {
                "coef": coef,
                "intercept": intercept,
                "model_type": model_type,
                "classes": classes,
                "n_features": len(coef) if model_type == "binary_classification" else len(coef[0]),
            }

        except Exception as e:
            logger.error(f"提取逻辑回归参数失败: {e}")
            raise

    async def generate_tiantong_code(
        self,
        model_params: Dict[str, Any],
        feature_cols: List[str],
        feature_engineering_code: str,
        alert_name: str = None,
        detection_target: str = None,
        threshold: float = None,
        alert_level: str = None,
    ) -> str:
        """生成天瞳规范的告警检测代码

        Args:
            model_params: 逻辑回归参数字典
            feature_cols: 特征列名列表
            feature_engineering_code: 特征工程代码
            alert_name: 告警名称
            detection_target: 检测目标描述
            threshold: 告警阈值
            alert_level: 告警等级

        Returns:
            str: 天瞳规范的Python代码
        """
        # 使用默认值
        alert_name = alert_name or DEFAULT_ALERT_NAMES["logistic_regression"]
        detection_target = detection_target or DEFAULT_DETECTION_TARGET
        threshold = threshold or DEFAULT_THRESHOLD
        alert_level = alert_level or DEFAULT_ALERT_LEVEL

        # 获取当前日期
        current_date = get_current_date()

        # 生成完整的特征提取函数（LLM直接生成，无需额外缩进处理）
        feature_extraction_code = await self._generate_feature_extraction_code(feature_engineering_code, feature_cols)

        # 根据模型类型选择配置
        model_type = model_params.get("model_type", "binary_classification")
        config = LOGISTIC_REGRESSION_CONFIG.get(model_type, LOGISTIC_REGRESSION_CONFIG["binary_classification"])

        predict_call = config["predict_call"]
        threshold_check = config["threshold_check"]
        description_code = config["description_code"]
        predict_function = config["predict_function"]

        # 构建完整的代码
        header = BASE_CODE_HEADER.format(
            alert_name=alert_name, detection_target=detection_target, current_date=current_date
        )

        feature_cols_section = f"\n# 特征列名\nFEATURE_COLS = {repr(feature_cols)}"
        params_section = f"\n# 逻辑回归模型参数\nMODEL_PARAMS = {repr(model_params)}"
        alert_config_section = f'\n# 告警配置\nTHRESHOLD = {threshold}\nALERT_LEVEL = "{alert_level}"'

        # feature_extraction_code is now a complete function
        extract_features_section = feature_extraction_code

        main_compute_section = MAIN_COMPUTE_FUNCTION.format(
            predict_call=predict_call,
            threshold_check=threshold_check,
            alert_name=alert_name,
            description_code=description_code,
        )

        # 组合所有部分
        code_template = f"""{header}{MATH_IMPORT}{feature_cols_section}{params_section}{alert_config_section}{SAFE_CONVERT_FUNCTION}

{predict_function}
{extract_features_section}
{main_compute_section}
"""

        return code_template

    def _find_logistic_regression_model_file(self, model_file: Union[str, Path, List[str]]) -> Path:
        """查找逻辑回归模型文件"""
        return self._find_model_file(model_file)

    async def convert_model_to_tiantong(
        self,
        model_file: Union[str, Path, List[str]],
        output_file: Optional[Union[str, Path]] = None,
        alert_name: str = "逻辑回归异常检测",
        detection_target: str = "检测数据异常模式",
        threshold: float = 0.5,
    ) -> Dict[str, Any]:
        """将逻辑回归模型文件转换为天瞳规范代码

        Args:
            model_file: 模型文件路径（pickle格式）
            output_file: 输出文件路径，可选
            alert_name: 告警名称
            detection_target: 检测目标描述
            threshold: 告警异常阈值

        Returns:
            Dict: 转换结果
        """
        try:
            # 查找可用的模型文件
            model_path = self._find_model_file(model_file)

            # 智能加载模型
            model = self._smart_load_model(model_path)

            # 提取特征列名和模型参数
            feature_cols = self.extract_feature_names(model)
            feature_engineering_code = self._get_feature_engineering_code(feature_cols)
            model_params = self.extract_model_parameters(model)

            # 生成天瞳代码
            tiantong_code = await self.generate_tiantong_code(
                model_params=model_params,
                feature_cols=feature_cols,
                feature_engineering_code=feature_engineering_code,
                alert_name=alert_name,
                detection_target=detection_target,
                threshold=threshold,
                alert_level="CL2",
            )

            # 保存输出文件
            if output_file:
                output_path = DEFAULT_WORKSPACE_ROOT / output_file
                output_path.write_text(tiantong_code, encoding="utf-8")

            success_flag, cleaned_code = self._ensure_tiantong_safe_code(tiantong_code)
            if not success_flag:
                return {
                    "success": False,
                    "error": "LLM生成的特征工程代码包含违禁词",
                    "converted_code": tiantong_code,
                    "model_file": str(model_file),
                    "output_file": str(DEFAULT_WORKSPACE_ROOT / output_file) if output_file else None,
                    "n_features": model_params["n_features"],
                }

            return {
                "success": True,
                "converted_code": tiantong_code,
                "model_file": str(model_file),
                "output_file": str(DEFAULT_WORKSPACE_ROOT / output_file) if output_file else None,
                "model_type": model_params["model_type"],
                "n_features": model_params["n_features"],
            }

        except Exception as e:
            return {"success": False, "error": f"逻辑回归模型转换失败: {e}"}
