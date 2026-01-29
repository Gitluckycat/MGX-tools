#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""随机森林天瞳转换器

专门用于将训练好的随机森林模型转换为天瞳规范的告警检测代码。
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
    MAIN_COMPUTE_FUNCTION,
    RANDOM_FOREST_CONFIG,
    SAFE_CONVERT_FUNCTION,
    get_current_date,
)

from .base import BaseTiantongConverter


class RandomForestTiantongConverter(BaseTiantongConverter):
    """专用随机森林天瞳转换器

    专门用于将训练好的随机森林模型转换为天瞳规范的告警检测代码。
    提供稳定、可靠的转换功能，不依赖LLM。
    """

    def _is_valid_model(self, model) -> bool:
        """检查是否是随机森林且有estimators_属性"""
        if hasattr(model, "estimators_"):
            logger.info(f"模型具有estimators_属性，包含{len(model.estimators_)}棵决策树")
            return True
        else:
            logger.warning("模型缺少estimators_属性，可能是版本兼容性问题")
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
                return "regression"

    def extract_forest_parameters(self, model) -> Dict[str, Any]:
        """从随机森林模型中提取参数

        Args:
            model: 训练好的sklearn RandomForestClassifier对象

        Returns:
            Dict: 包含所有树参数的字典
        """
        try:
            # 检查模型类型
            if not hasattr(model, "estimators_"):
                raise ValueError("输入的模型不是有效的随机森林模型")

            # 检测模型类型
            model_type = self._detect_model_type(model)

            trees = model.estimators_
            n_trees = len(trees)

            # 提取每棵树的参数
            trees_data = []
            for tree in trees:
                tree_struct = tree.tree_

                # 处理value数组
                value_list = []
                for value_array in tree_struct.value:
                    value_list.append(value_array.tolist())

                tree_data = {
                    "node_count": tree_struct.node_count,
                    "feature": tree_struct.feature.tolist(),
                    "threshold": tree_struct.threshold.tolist(),
                    "children_left": tree_struct.children_left.tolist(),
                    "children_right": tree_struct.children_right.tolist(),
                    "value": value_list,
                }
                trees_data.append(tree_data)

            return {"n_trees": n_trees, "trees": trees_data, "model_type": model_type}

        except Exception as e:
            logger.error(f"提取随机森林参数失败: {e}")
            raise

    async def generate_tiantong_code(
        self,
        forest_params: Dict[str, Any],
        feature_cols: List[str],
        feature_engineering_code: str,
        alert_name: str = None,
        detection_target: str = None,
        threshold: float = None,
        alert_level: str = None,
    ) -> str:
        """生成天瞳规范的告警检测代码

        Args:
            forest_params: 随机森林参数字典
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
        alert_name = alert_name or DEFAULT_ALERT_NAMES["random_forest"]
        detection_target = detection_target or DEFAULT_DETECTION_TARGET
        threshold = threshold or DEFAULT_THRESHOLD
        alert_level = alert_level or DEFAULT_ALERT_LEVEL

        # 获取当前日期
        current_date = get_current_date()

        # 生成完整的特征提取函数（LLM直接生成，无需额外缩进处理）
        feature_extraction_code = await self._generate_feature_extraction_code(feature_engineering_code, feature_cols)

        # 根据模型类型选择配置
        model_type = forest_params.get("model_type", "classification")
        config = RANDOM_FOREST_CONFIG.get(model_type, RANDOM_FOREST_CONFIG["classification"])

        predict_call = config["predict_call"]
        threshold_check = config["threshold_check"]
        description_code = config["description_code"]
        predict_function = config["predict_function"]

        # 构建完整的代码
        header = BASE_CODE_HEADER.format(
            alert_name=alert_name, detection_target=detection_target, current_date=current_date
        )

        feature_cols_section = f"\n# 特征列名\nFEATURE_COLS = {repr(feature_cols)}"
        params_section = f"\n# 随机森林模型参数\nFOREST_PARAMS = {repr(forest_params)}"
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
        code_template = f"""{header}{feature_cols_section}{params_section}{alert_config_section}{SAFE_CONVERT_FUNCTION}

{predict_function}
{extract_features_section}
{main_compute_section}
"""

        return code_template

    def _find_random_forest_model_file(self, model_file: Union[str, Path, List[str]]) -> Path:
        """查找随机森林模型文件"""
        return self._find_model_file(model_file)

    async def convert_model_to_tiantong(
        self,
        model_file: Union[str, Path, List[str]],
        output_file: Optional[Union[str, Path]] = None,
        alert_name: str = "随机森林异常检测",
        detection_target: str = "检测数据异常模式",
        threshold: float = 0.5,
    ) -> Dict[str, Any]:
        """将随机森林模型文件转换为天瞳规范代码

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
            forest_params = self.extract_forest_parameters(model)

            # 生成天瞳代码
            tiantong_code = await self.generate_tiantong_code(
                forest_params=forest_params,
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
                    "n_trees": forest_params["n_trees"],
                    "n_features": len(feature_cols),
                }

            return {
                "success": True,
                "converted_code": tiantong_code,
                "model_file": str(model_file),
                "output_file": str(DEFAULT_WORKSPACE_ROOT / output_file) if output_file else None,
                "n_trees": forest_params["n_trees"],
                "n_features": len(feature_cols),
            }

        except Exception as e:
            return {"success": False, "error": f"随机森林模型转换失败: {e}"}
