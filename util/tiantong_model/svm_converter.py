#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SVM天瞳转换器

专门用于将训练好的SVM模型转换为天瞳规范的告警检测代码。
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
    EXTRACT_FEATURES_FUNCTION,
    MAIN_COMPUTE_FUNCTION,
    MATH_IMPORT,
    SAFE_CONVERT_FUNCTION,
    SVM_CONFIG,
    get_current_date,
)

from .base import BaseTiantongConverter


class SVMTiantongConverter(BaseTiantongConverter):
    """专用SVM天瞳转换器

    专门用于将训练好的SVM模型转换为天瞳规范的告警检测代码。
    提供稳定、可靠的转换功能，不依赖LLM。
    """

    def _is_valid_model(self, model) -> bool:
        """检查是否是SVM模型"""
        return self._is_svm_model(model)

    def _load_model_specific_format(self, model_path: Path):
        """加载SVM原生格式"""
        try:
            import pickle

            from sklearn.svm import SVC, SVR

            # 尝试使用pickle加载
            with open(model_path, "rb") as f:
                model = pickle.load(f)

            if isinstance(model, (SVC, SVR)):
                logger.info("使用pickle成功加载SVM模型")
                return model
            else:
                raise Exception("加载的模型不是SVM模型")

        except ImportError as ie:
            raise Exception(f"sklearn未安装: {ie}")
        except Exception as e:
            raise Exception(f"SVM模型加载失败: {e}")

    def _is_svm_model(self, model) -> bool:
        """检查模型是否是SVM模型"""
        # 检查SVM模型类型
        model_class_name = type(model).__name__
        if "SV" in model_class_name and ("C" in model_class_name or "R" in model_class_name):
            return True

        # 检查是否有SVM特有的方法
        if hasattr(model, "support_vectors_") and hasattr(model, "dual_coef_"):
            return True

        return False

    def extract_feature_names(self, model) -> List[str]:
        """从模型中提取特征列名

        Args:
            model: 训练好的模型对象

        Returns:
            List[str]: 特征列名列表
        """
        return self.extract_feature_names_from_model(model)

    def _detect_model_type(self, model) -> str:
        """检测模型类型：分类或回归"""
        model_class = type(model).__name__

        if "SVC" in model_class or "Classifier" in model_class:
            return "classification"
        elif "SVR" in model_class or "Regressor" in model_class:
            return "regression"
        else:
            # 通过检查输出结构判断
            if hasattr(model, "classes_"):
                return "classification"
            else:
                # 默认假设为分类
                return "classification"

    def extract_model_parameters(self, model) -> Dict[str, Any]:
        """从SVM模型中提取参数

        Args:
            model: 训练好的SVM模型对象

        Returns:
            Dict: 包含模型参数的字典
        """
        try:
            # 检查模型类型
            if not self._is_svm_model(model):
                raise ValueError("输入的模型不是有效的SVM模型")

            # 检测模型类型
            model_type = self._detect_model_type(model)

            # 获取支持向量
            support_vectors = []
            if hasattr(model, "support_vectors_"):
                support_vectors = model.support_vectors_.tolist()

            # 获取对偶系数
            dual_coef = []
            if hasattr(model, "dual_coef_"):
                dual_coef = model.dual_coef_.flatten().tolist()

            # 获取截距
            intercept = 0.0
            if hasattr(model, "intercept_"):
                intercept = float(model.intercept_[0]) if len(model.intercept_) > 0 else 0.0

            # 获取核函数参数
            kernel = getattr(model, "kernel", "rbf")
            gamma = getattr(model, "gamma", "scale")
            degree = getattr(model, "degree", 3)
            coef0 = getattr(model, "coef0", 0.0)

            # 获取特征数量
            n_features = getattr(model, "n_features_in_", 0)
            feature_names = getattr(model, "feature_names_in_", None)
            if feature_names is None:
                feature_names = [f"feature_{i}" for i in range(n_features)]

            return {
                "support_vectors": support_vectors,
                "dual_coef": dual_coef,
                "intercept": intercept,
                "kernel": kernel,
                "gamma": gamma,
                "degree": degree,
                "coef0": coef0,
                "model_type": model_type,
                "n_features": n_features,
                "feature_names": list(feature_names) if feature_names is not None else [],
                "n_support_vectors": len(support_vectors),
            }

        except Exception as e:
            logger.error(f"提取SVM参数失败: {e}")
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
            model_params: SVM参数字典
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
        alert_name = alert_name or DEFAULT_ALERT_NAMES.get("svm", "支持向量机异常检测")
        detection_target = detection_target or DEFAULT_DETECTION_TARGET
        threshold = threshold or DEFAULT_THRESHOLD
        alert_level = alert_level or DEFAULT_ALERT_LEVEL

        # 获取当前日期
        current_date = get_current_date()

        # 处理特征工程代码并添加正确的缩进
        raw_feature_code = await self._generate_feature_extraction_code(feature_engineering_code, feature_cols)
        feature_extraction_code = self._add_indentation(raw_feature_code, indent_level=2)

        # 根据模型类型选择配置
        model_type = model_params.get("model_type", "classification")
        config = SVM_CONFIG.get(model_type, SVM_CONFIG["classification"])

        predict_call = config["predict_call"]
        threshold_check = config["threshold_check"]
        description_code = config["description_code"]
        predict_function = config["predict_function"]

        # 构建完整的代码
        header = BASE_CODE_HEADER.format(
            alert_name=alert_name, detection_target=detection_target, current_date=current_date
        )

        feature_cols_section = f"\n# 特征列名\nFEATURE_COLS = {repr(feature_cols)}"
        params_section = f"\n# SVM模型参数\nMODEL_PARAMS = {repr(model_params)}"
        alert_config_section = f'\n# 告警配置\nTHRESHOLD = {threshold}\nALERT_LEVEL = "{alert_level}"'

        extract_features_section = EXTRACT_FEATURES_FUNCTION.format(feature_extraction_code=feature_extraction_code)

        main_compute_section = MAIN_COMPUTE_FUNCTION.format(
            predict_call=predict_call,
            threshold_check=threshold_check,
            alert_name=alert_name,
            description_code=description_code,
        )

        # 组合所有部分
        code_template = f"""{header}{MATH_IMPORT}{feature_cols_section}{params_section}{alert_config_section}{SAFE_CONVERT_FUNCTION}

{predict_function}{extract_features_section}{main_compute_section}
"""

        return code_template

    def _find_svm_model_file(self, model_file: Union[str, Path, List[str]]) -> Path:
        """查找SVM模型文件"""
        return self._find_model_file(model_file)

    async def convert_model_to_tiantong(
        self,
        model_file: Union[str, Path, List[str]],
        output_file: Optional[Union[str, Path]] = None,
        alert_name: str = "支持向量机异常检测",
        detection_target: str = "检测数据异常模式",
        threshold: float = 0.5,
    ) -> Dict[str, Any]:
        """将SVM模型文件转换为天瞳规范代码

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
                    "n_support_vectors": model_params["n_support_vectors"],
                    "n_features": model_params["n_features"],
                }

            return {
                "success": True,
                "converted_code": tiantong_code,
                "model_file": str(model_file),
                "output_file": str(DEFAULT_WORKSPACE_ROOT / output_file) if output_file else None,
                "model_type": model_params["model_type"],
                "n_support_vectors": model_params["n_support_vectors"],
                "n_features": model_params["n_features"],
            }

        except Exception as e:
            return {"success": False, "error": f"SVM模型转换失败: {e}"}
