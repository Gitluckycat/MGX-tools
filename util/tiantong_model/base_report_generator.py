#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""报告生成器基础能力（经验注入、PDF 导出与模板工具）。"""

from __future__ import annotations

import os
import re
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict

from metagpt.const import EXPERIENCE_MASK
from metagpt.logs import logger

# 全局常量：中文数字到阿拉伯数字的映射
CHINESE_TO_ARABIC = {
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
    "十": "10",
    "十一": "11",
    "十二": "12",
    "十三": "13",
    "十四": "14",
    "十五": "15",
}

# 全局常量：编号匹配正则模式
PATTERN_ARABIC_NUMBER = r"^([\d]+(?:\.[\d]+)*)"  # 匹配阿拉伯数字编号
PATTERN_CHINESE_NUMBER = r"^([一二三四五六七八九十百千零]+)"  # 匹配中文数字编号
PATTERN_SEPARATOR = r"\s*[\.。．、–—:：\s]+"  # 匹配编号与标题之间的分隔符


class BaseReportGenerator(BaseModel):
    """报告生成器基础类。"""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    async def _inject_experiences(self, *, req: list, **kwargs) -> list:
        """子类可通过 exp_cache 覆盖该方法以注入经验内容。"""
        return req

    async def _inject_experiences_into_context(self, context_content: str) -> str:
        """将经验池内容全局注入到上下文中。"""
        if not context_content:
            return context_content

        merged = f"{context_content}\n\n{EXPERIENCE_MASK}\n"
        context = [{"role": "user", "content": merged}]
        original = context[-1]["content"] if context else merged
        context = await self._inject_experiences(req=context)
        new_content = context[-1]["content"] if context else original
        if new_content != original:
            logger.info(
                "[{}] Experiences injected, content length: {} -> {}",
                self.__class__.__name__,
                len(original),
                len(new_content),
            )
        else:
            logger.info(
                "[{}] No experiences injected (exp_pool disabled or no matching experiences)",
                self.__class__.__name__,
            )
        return new_content

    def _create_work_directory(self, output_path: str, *, use_workspace_root: bool = False) -> str:
        """为中间文件创建工作目录。"""
        base_name = Path(output_path).stem
        if use_workspace_root:
            work_dir = self._get_workspace_root() / f"{base_name}_work"
        else:
            work_dir = Path(output_path).with_suffix("")
            work_dir = work_dir.parent / f"{base_name}_work"
        os.makedirs(work_dir, exist_ok=True)
        return str(work_dir)

    def _get_workspace_root(self) -> Path:
        """获取工作区根目录（仓库根目录）。"""
        return Path(__file__).resolve().parents[3]

    def _default_output_path(self, filename: str) -> Path:
        """默认输出路径：工作区根目录下的文件。"""
        return self._get_workspace_root() / filename

    def _export_pdf(self, md_path: Path, pdf_path: Optional[str] = None) -> Path:
        """将 Markdown 文件导出为 PDF。"""
        from metagpt.utils.md_to_pdf import markdown_file_to_pdf_sync

        pdf_out = Path(str(pdf_path)).expanduser() if pdf_path else md_path.with_suffix(".pdf")
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        markdown_file_to_pdf_sync(md_path, pdf_out)
        return pdf_out

    def _normalize_pdf_path(self, pdf_path: str, base_dir: Path) -> Path:
        """规范化 PDF 输出路径，补全后缀并处理相对路径。"""
        pdf_out_path = Path(str(pdf_path)).expanduser()
        if not pdf_out_path.is_absolute():
            pdf_out_path = (base_dir / pdf_out_path).resolve()
        if pdf_out_path.suffix.lower() != ".pdf":
            pdf_out_path = pdf_out_path.with_suffix(".pdf")
        return pdf_out_path

    async def _discover_intermediate_docs_smart(self, directory: str, *, limit: int = 10) -> List[str]:
        """在目录中智能筛选中间过程文档。"""
        supported_extensions = {".md", ".txt", ".csv", ".json", ".log"}
        priority_keywords = {
            "high": ["结果", "result", "分析", "analysis", "report", "总结", "summary"],
            "medium": ["中间", "intermediate", "process", "数据", "data"],
            "low": ["日志", "log", "temp", "cache"],
        }
        keyword_weights = [
            *[(keyword, 3) for keyword in priority_keywords["high"]],
            *[(keyword, 2) for keyword in priority_keywords["medium"]],
            *[(keyword, 1) for keyword in priority_keywords["low"]],
        ]

        scored_files: List[Tuple[str, int]] = []
        try:
            for root, _, files in os.walk(directory):
                for file in files:
                    ext = os.path.splitext(file)[1].lower()
                    if ext not in supported_extensions:
                        continue

                    file_path = os.path.join(root, file)
                    lower = file.lower()
                    score = sum(weight for keyword, weight in keyword_weights if keyword in lower)
                    scored_files.append((file_path, score))

            scored_files.sort(key=lambda item: item[1], reverse=True)
            filtered = [path for path, _ in scored_files[:limit]]
            logger.debug("    ✓ Filtered {}/{} docs", len(filtered), len(scored_files))
            return filtered

        except Exception as exc:
            logger.warning("    ✗ Smart filtering failed: {}", exc)
            return []

    def _clean_json_response(self, response: str) -> str:
        """清理 LLM 返回的 JSON 响应。"""
        cleaned = response.strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:]
        if cleaned.startswith("```"):
            cleaned = cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        return cleaned.strip()

    def _sanitize_json_response(self, response: str) -> str:
        """清理并移除非法控制字符，提升 JSON 可解析性。"""
        cleaned = self._clean_json_response(response)
        # 移除 JSON 中不允许的控制字符（保留常见空白）
        cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)
        return cleaned.strip()

    def _filter_context_for_section(
        self, context_content: str, requirements: str, *, max_blocks: int = 12, max_chars: int = 24000
    ) -> str:
        """基于需求关键词过滤上下文，去除明显无关内容。"""
        if not context_content or not requirements:
            return context_content

        def extract_keywords(text: str) -> set[str]:
            words = set(re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]{2,}", text))
            stopwords = {
                "需要",
                "要求",
                "描述",
                "分析",
                "提供",
                "生成",
                "章节",
                "内容",
                "相关",
                "背景",
                "技术",
                "方案",
                "系统",
                "数据",
                "模型",
                "报告",
                "上下文",
            }
            return {w for w in words if w not in stopwords}

        keywords = extract_keywords(requirements)
        if not keywords:
            return context_content

        blocks: List[str] = []
        if "\n## " in context_content:
            parts = context_content.split("\n## ")
            blocks.append(parts[0])
            blocks.extend([f"## {p}" for p in parts[1:]])
        else:
            blocks = re.split(r"\n-{3,}\n|\n{2,}", context_content)

        matched = [b for b in blocks if any(k in b for k in keywords)]
        if not matched:
            return context_content

        filtered = "\n\n".join(matched[:max_blocks]).strip()
        if len(filtered) > max_chars:
            filtered = filtered[:max_chars].rstrip()
        return filtered

    def _normalize_template_structure(self, template: Dict[str, Dict]) -> Dict[str, Dict]:
        """规范化模板结构。"""
        flat_nodes = self._extract_flat_nodes(template)
        if not flat_nodes:
            raise ValueError("Excel模板未返回任何章节，请检查输入")
        tree = self._build_tree_from_flat(flat_nodes)
        return self._collapse_redundant_subsections(tree)

    def _collapse_redundant_subsections(self, nodes: Dict[str, Dict]) -> Dict[str, Dict]:
        """折叠与父节点同名的单子节点，避免伪子目录（如 9 -> 9.1 同名）。"""
        for section_id, info in list(nodes.items()):
            subsections = info.get("subsections")
            if isinstance(subsections, dict) and subsections:
                self._collapse_redundant_subsections(subsections)

                if len(subsections) == 1:
                    child_id, child = next(iter(subsections.items()))
                    parent_title = self._strip_duplicate_number_prefix(
                        section_id, str(info.get("title") or "").strip()
                    )
                    child_title = self._strip_duplicate_number_prefix(child_id, str(child.get("title") or "").strip())
                    parent_norm = re.sub(r"\s+", "", parent_title or "")
                    child_norm = re.sub(r"\s+", "", child_title or "")
                    same_title = bool(parent_norm and child_norm and parent_norm == child_norm)
                    parent_in_child = bool(parent_norm and child_norm and parent_norm in child_norm)
                    child_in_parent = bool(parent_norm and child_norm and child_norm in parent_norm)
                    child_is_default = child_id == f"{section_id}.1"

                    if same_title or (child_is_default and (parent_in_child or child_in_parent)):
                        for key in ("requirements", "generation_instruction"):
                            if child.get(key) and not info.get(key):
                                info[key] = child.get(key)
                        child_subs = child.get("subsections")
                        if child_subs:
                            info["subsections"] = child_subs
                        else:
                            info.pop("subsections", None)
        return nodes

    def _extract_flat_nodes(self, template: Dict[str, Dict]) -> Dict[str, Dict]:
        """从嵌套模板中提取扁平化节点。"""
        flat: Dict[str, Dict] = {}
        for section_id, value in template.items():
            if not isinstance(value, dict):
                continue
            normalized_id = str(section_id).strip()
            node_info: Dict[str, Any] = {}

            raw_title = str(value.get("title") or normalized_id).strip()
            corrected_title = self._correct_title_numbering(normalized_id, raw_title)
            node_info["title"] = corrected_title or normalized_id

            if "requirements" in value:
                node_info["requirements"] = str(value.get("requirements", "") or "")
            if "generation_instruction" in value:
                node_info["generation_instruction"] = str(value.get("generation_instruction", "") or "")

            if normalized_id not in flat or not flat[normalized_id].get("title"):
                flat[normalized_id] = node_info
            else:
                existing = flat[normalized_id]
                for key, val in node_info.items():
                    if val and not existing.get(key):
                        existing[key] = val

            subsections = value.get("subsections")
            if isinstance(subsections, dict):
                child_flat = self._extract_flat_nodes(subsections)
                for child_id, child_info in child_flat.items():
                    if child_id not in flat:
                        flat[child_id] = child_info
                    else:
                        existing = flat[child_id]
                        for key, val in child_info.items():
                            if val and not existing.get(key):
                                existing[key] = val
        return flat

    def _correct_title_numbering(self, section_id: str, title: str) -> str:
        """修正标题中的编号以匹配节点键。"""
        if not title:
            return title

        match = re.match(rf"{PATTERN_ARABIC_NUMBER}({PATTERN_SEPARATOR})(.*)$", title)
        if match:
            title_num, separator, pure_title = match.groups()
            if title_num != section_id and pure_title.strip():
                return f"{section_id}{separator}{pure_title}"

        for cn_num, ar_num in CHINESE_TO_ARABIC.items():
            match = re.match(rf"^({cn_num})({PATTERN_SEPARATOR})(.*)$", title)
            if match and section_id == ar_num:
                return title

        return title

    def _extract_parent_titles_from_flat(self, flat_nodes: Dict[str, Dict]) -> Dict[str, str]:
        """从 flat_nodes 中提取父节点的标题信息。"""
        parent_titles: Dict[str, str] = {}

        for section_id, node_info in flat_nodes.items():
            title = str(node_info.get("title") or "").strip()
            if not title:
                continue

            num_str, pure_title = self._parse_title_number(title)
            if num_str and pure_title and num_str not in parent_titles:
                parent_titles[num_str] = pure_title

        for section_id, node_info in flat_nodes.items():
            title = str(node_info.get("title") or "").strip()
            if title and section_id not in parent_titles:
                if not re.match(rf"^[\d{PATTERN_CHINESE_NUMBER[2:-1]}]+", title):
                    parent_titles[section_id] = title

        return parent_titles

    def _build_tree_from_flat(self, flat_nodes: Dict[str, Dict]) -> Dict[str, Dict]:
        """从扁平节点构建树形结构。"""
        all_ids = set()
        for section_id in flat_nodes.keys():
            parts = section_id.split(".")
            for i in range(1, len(parts) + 1):
                all_ids.add(".".join(parts[:i]))

        nodes_cache: Dict[str, Dict] = {}
        tree: Dict[str, Dict] = OrderedDict()

        parent_titles = self._extract_parent_titles_from_flat(flat_nodes)
        level_mapping = getattr(self, "_level_title_mapping", None)
        if isinstance(level_mapping, dict) and level_mapping:
            for section_id, title in level_mapping.items():
                if section_id not in parent_titles:
                    parent_titles[section_id] = title

        for section_id in sorted(all_ids, key=self._section_sort_key):
            source = flat_nodes.get(section_id, {})
            node = nodes_cache.get(section_id)

            title = str(source.get("title") or "").strip()
            if not title or title == section_id:
                title = parent_titles.get(section_id, section_id)

            if not node:
                node = {
                    "title": title,
                    "subsections": OrderedDict(),
                }
                nodes_cache[section_id] = node
            else:
                if title and title != section_id:
                    node["title"] = title
                node.setdefault("subsections", OrderedDict())

            if "requirements" in source:
                node["requirements"] = str(source.get("requirements", "") or "")
            if "generation_instruction" in source:
                node["generation_instruction"] = str(source.get("generation_instruction", "") or "")

            parent_id = section_id.rsplit(".", 1)[0] if "." in section_id else None
            if parent_id:
                parent = nodes_cache.get(parent_id)
                if not parent:
                    parent_title = parent_titles.get(parent_id, parent_id)
                    parent = {
                        "title": parent_title,
                        "subsections": OrderedDict(),
                    }
                    nodes_cache[parent_id] = parent
                    logger.debug("Created parent node {} with title: {}", parent_id, parent_title)
                parent.setdefault("subsections", OrderedDict())
                parent["subsections"][section_id] = node
            else:
                tree[section_id] = node
                logger.debug("Added top-level node {} with title: {}", section_id, node.get("title"))

        return tree

    def _parse_title_number(self, title: str) -> Tuple[Optional[str], Optional[str]]:
        """解析标题中的编号和纯标题部分。"""
        if not title:
            return None, None

        for cn_num, ar_num in CHINESE_TO_ARABIC.items():
            pattern = rf"^{cn_num}{PATTERN_SEPARATOR}(.+)$"
            match = re.match(pattern, title)
            if match:
                return ar_num, match.group(1).strip()

        match = re.match(rf"{PATTERN_ARABIC_NUMBER}{PATTERN_SEPARATOR}(.+)$", title)
        if match:
            return match.group(1), match.group(2).strip()

        return None, None

    def _strip_duplicate_number_prefix(self, section_id: str, title: str) -> str:
        """去除标题中重复的编号前缀。"""
        if not title:
            return ""

        normalized = title.strip()
        if normalized.startswith(section_id):
            remainder = normalized[len(section_id) :]
            trimmed = remainder.lstrip(" .。．、-–—:：")
            if trimmed:
                return trimmed
            if remainder and re.match(r"^[\u4e00-\u9fff]", remainder):
                return remainder

        num_str, pure_title = self._parse_title_number(normalized)
        if pure_title:
            return pure_title

        match = re.match(rf"^\s*{PATTERN_ARABIC_NUMBER}([\u4e00-\u9fff].*)$", normalized)
        if match:
            return match.group(2)

        return normalized

    def _sanitize_section_content(self, content: str, section_id: str, title: str) -> str:
        """清理正文中伪章节编号/标题行。"""
        if not content:
            return content

        lines = content.splitlines()
        cleaned: List[str] = []
        for line in lines:
            stripped = line.strip()
            if re.match(r"^#{1,6}\s+\d+(?:\.\d+)*\s+.+$", stripped):
                continue
            if re.match(r"^\d+(?:\.\d+)*\s+.+$", stripped):
                continue
            if section_id and re.match(rf"^{re.escape(section_id)}\s*[\.。．、–—:：-]\s*.+$", stripped):
                continue
            if section_id and re.match(rf"^{re.escape(section_id)}\s+.+$", stripped):
                continue
            if title and stripped == title.strip():
                continue
            cleaned.append(line)

        return "\n".join(cleaned).strip()

    def _compose_section_id(self, parent_prefix: str, section_id: str) -> str:
        """组合章节ID。"""
        section_id = (section_id or "").strip()
        if not parent_prefix:
            return section_id
        if section_id.startswith(parent_prefix):
            return section_id
        if not section_id:
            return parent_prefix
        return f"{parent_prefix}.{section_id}"

    @staticmethod
    def _section_sort_key(section_id: str):
        """章节排序键。"""
        tokens = [token for token in section_id.replace(" ", "").split(".") if token]
        key = []
        for token in tokens:
            try:
                key.append((0, int(token)))
            except ValueError:
                key.append((1, token))
        return tuple(key) or ((1, section_id),)

    def _iter_nodes_in_order(self, nodes: Dict[str, Dict], parent_prefix: str = ""):
        """按顺序迭代节点。"""
        sortable = []
        for raw_id, info in nodes.items():
            section_id = self._compose_section_id(parent_prefix, raw_id)
            sortable.append((self._section_sort_key(section_id), raw_id, section_id, info))
        for _, raw_id, section_id, info in sorted(sortable, key=lambda item: item[0]):
            yield raw_id, section_id, info

    def _collect_leaf_sections(
        self, nodes: Optional[Dict[str, Dict]] = None, parent_prefix: str = ""
    ) -> List[Tuple[str, Dict]]:
        """收集所有叶子节点（需要生成内容的章节）。"""
        nodes = nodes or {}
        leaves: List[Tuple[str, Dict]] = []
        for _, section_id, info in self._iter_nodes_in_order(nodes, parent_prefix):
            subsections = info.get("subsections")
            leaves.append((section_id, info))
            if subsections:
                leaves.extend(self._collect_leaf_sections(subsections, section_id))
        return leaves

    def _get_ordered_leaf_sections(self) -> List[Tuple[str, Dict]]:
        """获取有序叶子节点列表，支持可选缓存。"""
        cache_attr = "_leaf_sections_cache"
        cached = getattr(self, cache_attr, None)
        if cached is not None:
            return cached
        leaves = self._collect_leaf_sections(getattr(self, "report_template", None))
        if hasattr(self, cache_attr):
            setattr(self, cache_attr, leaves)
        return leaves

    def _get_ordered_leaf_sections(self) -> List[Tuple[str, Dict]]:
        """返回缓存的叶子节点列表（若有缓存）。"""
        cache = getattr(self, "_leaf_sections_cache", None)
        if cache is None:
            cache = self._collect_leaf_sections(getattr(self, "report_template", {}))
            setattr(self, "_leaf_sections_cache", cache)
        return cache

    def _section_output_guard(self, section_id: Optional[str], requirements: str) -> str:
        """约束输出，避免生成不存在的子章节编号。"""
        sid = f"{section_id} " if section_id else ""
        req = requirements or ""
        return (
            "输出要求：仅输出正文内容，不要重复输出当前章节标题或编号。"
            "允许使用 `####` 作为子标题，但不要以当前章节编号或标题开头。"
            "允许小标题分段，但不要新增目录结构中不存在的编号小标题。"
            "仅当本章节 requirements 明确给出子标题编号时，才允许使用对应编号；否则请避免以编号/序号开头。"
            f"不得出现以“{sid}”开头的标题行，也不要包含其他章节标题或编号。"
            f"请严格围绕本章节要求：{req}"
        )


__all__ = [
    "BaseReportGenerator",
    "CHINESE_TO_ARABIC",
    "PATTERN_ARABIC_NUMBER",
    "PATTERN_CHINESE_NUMBER",
    "PATTERN_SEPARATOR",
]

