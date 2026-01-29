#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gradient Boosting天瞳转换器

专门用于将训练好的Gradient Boosting模型转换为天瞳规范的告警检测代码。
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
    GRADIENT_BOOST_CONFIG,
    MAIN_COMPUTE_FUNCTION,
    MATH_IMPORT,
    SAFE_CONVERT_FUNCTION,
    get_current_date,
)

from .base import BaseTiantongConverter


class GradientBoostTiantongConverter(BaseTiantongConverter):
    """专用Gradient Boosting天瞳转换器

    专门用于将训练好的Gradient Boosting模型转换为天瞳规范的告警检测代码。
    提供稳定、可靠的转换功能，不依赖LLM。
    """

    def _is_valid_model(self, model) -> bool:
        """检查是否是Gradient Boosting模型"""
        return self._is_gradient_boost_model(model)

    def _load_model_specific_format(self, model_path: Path):
        """加载Gradient Boosting原生格式"""
        try:
            import pickle

            from sklearn.ensemble import (
                GradientBoostingClassifier,
                GradientBoostingRegressor,
            )

            # 尝试使用pickle加载
            with open(model_path, "rb") as f:
                model = pickle.load(f)

            if isinstance(model, (GradientBoostingClassifier, GradientBoostingRegressor)):
                logger.info("使用pickle成功加载Gradient Boosting模型")
                return model
            else:
                raise Exception("加载的模型不是Gradient Boosting模型")

        except ImportError as ie:
            raise Exception(f"sklearn未安装: {ie}")
        except Exception as e:
            raise Exception(f"Gradient Boosting模型加载失败: {e}")

    def _is_gradient_boost_model(self, model) -> bool:
        """检查模型是否是Gradient Boosting模型"""
        # 检查Gradient Boosting模型类型
        model_class_name = type(model).__name__
        if "GradientBoosting" in model_class_name:
            return True

        # 检查是否有Gradient Boosting特有的方法
        if hasattr(model, "estimators_") and hasattr(model, "n_estimators"):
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

        if "Classifier" in model_class:
            return "classification"
        elif "Regressor" in model_class:
            return "regression"
        else:
            # 通过检查输出结构判断
            if hasattr(model, "classes_"):
                return "classification"
            else:
                # 默认假设为分类
                return "classification"

    def extract_model_parameters(self, model) -> Dict[str, Any]:
        """从Gradient Boosting模型中提取参数

        Args:
            model: 训练好的Gradient Boosting模型对象

        Returns:
            Dict: 包含模型参数的字典
        """
        try:
            # 检查模型类型
            if not self._is_gradient_boost_model(model):
                raise ValueError("输入的模型不是有效的Gradient Boosting模型")

            # 检测模型类型
            model_type = self._detect_model_type(model)

            # 获取树的信息
            trees_data = []
            if hasattr(model, "estimators_"):
                for stage_estimators in model.estimators_:
                    if hasattr(stage_estimators, "__iter__"):
                        # 多输出情况
                        for estimator in stage_estimators:
                            tree_dict = self._extract_tree_structure(estimator.tree_)
                            trees_data.append(tree_dict)
                    else:
                        # 单输出情况
                        tree_dict = self._extract_tree_structure(stage_estimators.tree_)
                        trees_data.append(tree_dict)

            # 获取特征数量
            n_features = getattr(model, "n_features_in_", 0)
            feature_names = getattr(model, "feature_names_in_", None)
            if feature_names is None:
                feature_names = [f"feature_{i}" for i in range(n_features)]

            return {
                "trees": trees_data,
                "n_trees": len(trees_data),
                "model_type": model_type,
                "n_features": n_features,
                "feature_names": list(feature_names) if feature_names is not None else [],
                "learning_rate": getattr(model, "learning_rate", 0.1),
                "n_estimators": getattr(model, "n_estimators", 100),
            }

        except Exception as e:
            logger.error(f"提取Gradient Boosting参数失败: {e}")
            raise

    def _extract_tree_structure(self, tree) -> Dict[str, Any]:
        """从sklearn决策树中提取结构信息"""
        try:
            # 提取树的基本信息
            tree_dict = {
                "feature": tree.feature.tolist(),
                "threshold": tree.threshold.tolist(),
                "children_left": tree.children_left.tolist(),
                "children_right": tree.children_right.tolist(),
                "value": tree.value.tolist(),
                "n_node_samples": tree.n_node_samples.tolist(),
            }
            return tree_dict
        except Exception as e:
            logger.warning(f"提取树结构失败: {e}")
            return {}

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
            model_params: Gradient Boosting参数字典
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
        alert_name = alert_name or DEFAULT_ALERT_NAMES.get("gradient_boost", "梯度提升异常检测")
        detection_target = detection_target or DEFAULT_DETECTION_TARGET
        threshold = threshold or DEFAULT_THRESHOLD
        alert_level = alert_level or DEFAULT_ALERT_LEVEL

        # 获取当前日期
        current_date = get_current_date()

        # 生成完整的特征提取函数（LLM直接生成，无需额外缩进处理）
        feature_extraction_code = await self._generate_feature_extraction_code(feature_engineering_code, feature_cols)

        # 根据模型类型选择配置
        model_type = model_params.get("model_type", "classification")
        config = GRADIENT_BOOST_CONFIG.get(model_type, GRADIENT_BOOST_CONFIG["classification"])

        predict_call = config["predict_call"]
        threshold_check = config["threshold_check"]
        description_code = config["description_code"]
        predict_function = config["predict_function"]

        # 构建完整的代码
        header = BASE_CODE_HEADER.format(
            alert_name=alert_name, detection_target=detection_target, current_date=current_date
        )

        feature_cols_section = f"\n# 特征列名\nFEATURE_COLS = {repr(feature_cols)}"
        params_section = f"\n# Gradient Boosting模型参数\nMODEL_PARAMS = {repr(model_params)}"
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

    def _find_gradient_boost_model_file(self, model_file: Union[str, Path, List[str]]) -> Path:
        """查找Gradient Boosting模型文件"""
        return self._find_model_file(model_file)

    async def convert_model_to_tiantong(
        self,
        model_file: Union[str, Path, List[str]],
        output_file: Optional[Union[str, Path]] = None,
        alert_name: str = "梯度提升异常检测",
        detection_target: str = "检测数据异常模式",
        threshold: float = 0.5,
    ) -> Dict[str, Any]:
        """将Gradient Boosting模型文件转换为天瞳规范代码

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
                    "n_trees": model_params["n_trees"],
                    "n_features": model_params["n_features"],
                }

            return {
                "success": True,
                "converted_code": tiantong_code,
                "model_file": str(model_file),
                "output_file": str(DEFAULT_WORKSPACE_ROOT / output_file) if output_file else None,
                "n_trees": model_params["n_trees"],
                "n_features": model_params["n_features"],
            }

        except Exception as e:
            return {"success": False, "error": f"Gradient Boosting模型转换失败: {e}"}
