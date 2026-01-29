#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""孤立森林天瞳转换器

专门用于将训练好的孤立森林模型转换为天瞳规范的告警检测代码。
"""

import math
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
    ISOLATION_FOREST_CONFIG,
    MAIN_COMPUTE_FUNCTION,
    MATH_IMPORT,
    SAFE_CONVERT_FUNCTION,
    get_current_date,
)

from .base import BaseTiantongConverter


class IsolationForestTiantongConverter(BaseTiantongConverter):
    """专用孤立森林天瞳转换器

    专门用于将训练好的孤立森林模型转换为天瞳规范的告警检测代码。
    提供稳定、可靠的转换功能，不依赖LLM。
    """

    def _is_valid_model(self, model) -> bool:
        """检查是否是孤立森林模型"""
        return self._is_isolation_forest_model(model)

    def _is_isolation_forest_model(self, model) -> bool:
        """检查模型是否是孤立森林模型"""
        # 检查自定义孤立森林实现
        if hasattr(model, "trees") and hasattr(model, "sample_size"):
            return True

        # 检查sklearn孤立森林实现
        if hasattr(model, "estimators_") and hasattr(model, "contamination"):
            return True

        # 检查模型类名
        model_class_name = type(model).__name__
        if "IsolationForest" in model_class_name or "IsolationTree" in model_class_name:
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

    def _flatten_itree_to_dict(self, itree_node, current_id_map, node_list_for_json):
        """将孤立树节点扁平化为字典结构"""
        if itree_node is None:
            return -1

        node_id = len(node_list_for_json)
        current_id_map[itree_node] = node_id

        node_data = {"id": node_id, "size": itree_node.size, "is_leaf": itree_node.ntype == "exNode"}
        node_list_for_json.append(node_data)

        if itree_node.ntype == "inNode":
            node_data["feature"] = int(itree_node.SplitAtt)
            node_data["threshold"] = float(itree_node.SplitVal)
            node_data["left_child_idx"] = self._flatten_itree_to_dict(
                itree_node.left, current_id_map, node_list_for_json
            )
            node_data["right_child_idx"] = self._flatten_itree_to_dict(
                itree_node.right, current_id_map, node_list_for_json
            )
        else:
            node_data["feature"] = -2
            node_data["threshold"] = -2.0
            node_data["left_child_idx"] = -1
            node_data["right_child_idx"] = -1

        return node_id

    def extract_forest_parameters(self, model) -> Dict[str, Any]:
        """从孤立森林模型中提取参数，支持自定义和sklearn实现

        Args:
            model: 训练好的孤立森林模型对象

        Returns:
            Dict: 包含所有树参数的字典
        """
        try:
            # 处理自定义孤立森林实现
            if hasattr(model, "trees") and hasattr(model, "sample_size"):
                return self._extract_custom_iforest_params(model)

            # 处理sklearn孤立森林实现
            elif hasattr(model, "estimators_") and hasattr(model, "contamination"):
                return self._extract_sklearn_iforest_params(model)

            else:
                raise ValueError(f"不支持的孤立森林模型类型: {type(model).__name__}")

        except Exception as e:
            logger.error(f"提取孤立森林参数失败: {e}")
            raise

    def _extract_custom_iforest_params(self, model) -> Dict[str, Any]:
        """提取自定义孤立森林实现的参数"""
        trees = model.trees
        n_trees = len(trees)

        # 提取每棵树的参数
        all_trees_params = []
        for i, tree_obj in enumerate(trees):
            if not hasattr(tree_obj, "root"):
                logger.warning(f"Tree {i} in the ensemble does not have a 'root' attribute. Skipping.")
                continue

            current_id_map = {}
            node_list_for_this_tree = []

            self._flatten_itree_to_dict(tree_obj.root, current_id_map, node_list_for_this_tree)

            tree_structure = {
                "node_count": len(node_list_for_this_tree),
                "feature": [node.get("feature", -2) for node in node_list_for_this_tree],
                "threshold": [node.get("threshold", -2.0) for node in node_list_for_this_tree],
                "children_left": [node.get("left_child_idx", -1) for node in node_list_for_this_tree],
                "children_right": [node.get("right_child_idx", -1) for node in node_list_for_this_tree],
                "n_node_samples": [node.get("size", 0) for node in node_list_for_this_tree],
            }
            all_trees_params.append(tree_structure)

        # 提取模型的其他参数
        sample_size = getattr(model, "sample_size", 256)
        threshold = getattr(model, "threshold_", 0.5)
        c_value = getattr(model, "c", self._compute_c(sample_size))

        return {
            "n_trees": n_trees,
            "trees": all_trees_params,
            "sample_size": sample_size,
            "threshold": threshold,
            "c_value": c_value,
        }

    def _extract_sklearn_iforest_params(self, model) -> Dict[str, Any]:
        """提取sklearn孤立森林实现的参数"""
        estimators = model.estimators_
        n_trees = len(estimators)

        # 提取每棵树的参数
        all_trees_params = []
        for i, tree in enumerate(estimators):
            tree_struct = tree.tree_

            tree_structure = {
                "node_count": tree_struct.node_count,
                "feature": tree_struct.feature.tolist(),
                "threshold": tree_struct.threshold.tolist(),
                "children_left": tree_struct.children_left.tolist(),
                "children_right": tree_struct.children_right.tolist(),
                "n_node_samples": tree_struct.n_node_samples.tolist(),
            }
            all_trees_params.append(tree_structure)

        # 提取模型的其他参数
        sample_size = getattr(model, "max_samples_", 256)
        if isinstance(sample_size, float):
            sample_size = int(sample_size * 1000)  # 估算样本大小

        threshold = getattr(model, "threshold_", 0.5)
        c_value = self._compute_c(sample_size)

        return {
            "n_trees": n_trees,
            "trees": all_trees_params,
            "sample_size": sample_size,
            "threshold": threshold,
            "c_value": c_value,
        }

    def _compute_c(self, sample_size: int) -> float:
        """计算孤立森林的c值"""
        if sample_size > 2:
            return 2 * (math.log(sample_size - 1, 2) + 0.5772156649) - (2 * (sample_size - 1) / sample_size)
        elif sample_size == 2:
            return 1.0
        else:
            return 0.0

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
            forest_params: 孤立森林参数字典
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
        alert_name = alert_name or DEFAULT_ALERT_NAMES["isolation_forest"]
        detection_target = detection_target or DEFAULT_DETECTION_TARGET
        threshold = threshold or DEFAULT_THRESHOLD
        alert_level = alert_level or DEFAULT_ALERT_LEVEL

        # 获取当前日期
        current_date = get_current_date()

        # 生成完整的特征提取函数（LLM直接生成，无需额外缩进处理）
        feature_extraction_code = await self._generate_feature_extraction_code(feature_engineering_code, feature_cols)

        # 获取配置
        config = ISOLATION_FOREST_CONFIG
        predict_call = config["predict_call"]
        threshold_check = config["threshold_check"]
        description_code = config["description_code"]
        predict_function = config["predict_function"]

        # 提取模型参数
        sample_size = forest_params.get("sample_size", 256)
        forest_params.get("c_value", self._compute_c(sample_size))

        # 构建完整的代码
        header = BASE_CODE_HEADER.format(
            alert_name=alert_name, detection_target=detection_target, current_date=current_date
        )

        feature_cols_section = f"\n# 特征列名\nFEATURE_COLS = {repr(feature_cols)}"
        params_section = f"\n# 孤立森林模型参数\nFOREST_PARAMS = {repr(forest_params)}"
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

    def _find_isolation_forest_model_file(self, model_file: Union[str, Path, List[str]]) -> Path:
        """查找孤立森林模型文件"""
        return self._find_model_file(model_file)

    async def convert_model_to_tiantong(
        self,
        model_file: Union[str, Path, List[str]],
        output_file: Optional[Union[str, Path]] = None,
        alert_name: str = "孤立森林异常检测",
        detection_target: str = "检测数据异常模式",
        threshold: float = 0.5,
    ) -> Dict[str, Any]:
        """将孤立森林模型文件转换为天瞳规范代码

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
                threshold=forest_params.get("threshold", 0.5),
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
                    "n_features": model_params["n_features"],
                }

            return {
                "success": True,
                "converted_code": tiantong_code,
                "model_file": str(model_file),
                "output_file": str(DEFAULT_WORKSPACE_ROOT / output_file) if output_file else None,
                "n_trees": forest_params["n_trees"],
                "n_features": model_params["n_features"],
                "sample_size": forest_params.get("sample_size", 256),
            }

        except Exception as e:
            return {"success": False, "error": f"孤立森林模型转换失败: {e}"}
