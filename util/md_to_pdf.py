#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Markdown -> PDF

支持的 Markdown 子集：
- 标题：# / ## / ### / #### / ##### / ######
- 分隔线：--- / ***
- 段落：空行分段
- 无序列表：- / * / +
- 有序列表：1. / 2. ...
- 代码块：``` 或 ~~~
- 图片：![](relative/or/absolute/path)（仅 PNG/JPG/JPEG；URL 会被跳过）

"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

from fpdf import FPDF, XPos, YPos
from opencc import OpenCC

_OPENCC_T2S = OpenCC("t2s")


RE_HEADING = re.compile(r"^(#{1,6})\s+(.*)\s*$")
RE_UL = re.compile(r"^(\s*)([-*+])\s+(.*)\s*$")
RE_OL = re.compile(r"^(\s*)(\d+)\.\s+(.*)\s*$")
RE_HR = re.compile(r"^\s*(-{3,}|\*{3,})\s*$")
RE_IMG = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
RE_INLINE_CODE = re.compile(r"`([^`]+)`")

# 不指定字体路径的前提下，尽量减少“缺字导致丢内容”
NORMALIZE_MAP = {
    "\ufeff": "",  # BOM
    "\u00b2": "^2",  # ²
    "\u00b3": "^3",  # ³
    "\u00b9": "^1",  # ¹
    "\u2070": "^0",  # ⁰
    "\u2074": "^4",  # ⁴
    "\u2075": "^5",  # ⁵
    "\u2076": "^6",  # ⁶
    "\u2077": "^7",  # ⁷
    "\u2078": "^8",  # ⁸
    "\u2079": "^9",  # ⁹
    "\u2212": "-",  # −
    "\u00a0": " ",  # NBSP
}


def _norm(s: str) -> str:
    for k, v in NORMALIZE_MAP.items():
        if k in s:
            s = s.replace(k, v)
    return s


def _to_simplified(s: str) -> str:
    """
    - 若安装了 opencc（opencc-python-reimplemented），则把繁体转换为简体
    - 否则原样返回（仍可正常生成 PDF，但无法“保证”繁体会被转简体）
    """
    if _OPENCC_T2S is None:
        return s

    return _OPENCC_T2S.convert(s)


def _strip_inline_md(s: str) -> str:
    s = _norm(s)
    s = RE_INLINE_CODE.sub(r"\1", s)
    s = s.replace("**", "").replace("__", "").replace("*", "").replace("_", "")
    # 仅对“正文/标题/列表/图片说明”等文本做繁->简，避免影响代码块内容
    return _to_simplified(s)


def _parse_md_link_target(raw: str) -> str:
    """解析 Markdown 链接/图片的 target 部分。

    兼容：
    - ![](path)
    - ![](path "title")
    - ![](<path with spaces>)
    - 转义空格：path\\ with\\ spaces.png
    """
    s = raw.strip()
    # <...> 包裹常用于包含空格的路径
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1].strip()

    # 去掉可选 title（最小化实现：截断到第一个引号前）
    for sep in (' "', " '"):
        if sep in s:
            s = s.split(sep, 1)[0].strip()
            break

    # 去掉外层引号
    s = s.strip().strip('"').strip("'")
    # 反斜杠转义的空格还原
    s = s.replace(r"\ ", " ")
    return s


def _guess_windows_cn_font() -> Path | None:
    if os.name != "nt":
        return None
    win_dir = os.environ.get("WINDIR") or r"C:\Windows"
    fonts = Path(win_dir) / "Fonts"
    # TTF 优先，TTC 兼容性略差放后面
    for name in ("msyh.ttf", "simhei.ttf", "msyhbd.ttf", "simkai.ttf", "simsun.ttc", "msyh.ttc"):
        p = fonts / name
        if p.exists():
            return p
    return None


def _wrap_char(pdf: FPDF, text: str, max_w: float) -> list[str]:
    """按字符宽度换行（中文更稳）。"""
    text = text.replace("\t", "    ")
    out: list[str] = []
    cur = ""
    for ch in text:
        if ch == "\n":
            out.append(cur.rstrip() or " ")
            cur = ""
            continue
        trial = cur + ch
        if cur == "" or pdf.get_string_width(trial) <= max_w:
            cur = trial
        else:
            out.append(cur.rstrip() or " ")
            cur = ch
    if cur:
        out.append(cur.rstrip() or " ")
    return out or [" "]


def markdown_file_to_pdf_sync(input_md: str | Path, output_pdf: str | Path | None = None) -> Path:
    input_md = Path(input_md)
    out_pdf = Path(output_pdf) if output_pdf else input_md.with_suffix(".pdf")

    md_text = input_md.read_text(encoding="utf-8-sig")
    lines = md_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.set_margins(15, 15, 15)
    pdf.add_page()

    font_path = _guess_windows_cn_font()
    if font_path is None:
        raise RuntimeError("未找到可用中文字体（当前实现仅自动探测 Windows 字体目录）。")
    pdf.add_font("CN", fname=str(font_path))
    pdf.set_font("CN", size=11)

    base_dir = input_md.parent.resolve()
    avail_w = pdf.w - pdf.l_margin - pdf.r_margin
    line_h = 5.6

    def ensure_space(h: float) -> None:
        if pdf.get_y() + h > (pdf.h - pdf.b_margin):
            pdf.add_page()

    def write_lines(text: str, *, extra_bottom: float = 2.0) -> None:
        text = _strip_inline_md(text)
        for para_line in text.split("\n"):
            para_line = para_line.strip()
            if not para_line:
                continue
            for ln in _wrap_char(pdf, para_line, avail_w):
                ensure_space(line_h)
                pdf.cell(avail_w, line_h, ln, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if extra_bottom:
            pdf.ln(extra_bottom)

    def try_image(src: str, alt: str = "") -> None:
        src = _parse_md_link_target(src)
        if src.startswith(("http://", "https://")):
            hint = f"[跳过图片：不支持 URL] {src}"
            if alt:
                hint += f"  ({_strip_inline_md(alt)})"
            write_lines(hint, extra_bottom=2)
            return
        img = Path(src)
        if not img.is_absolute():
            img = (base_dir / img).resolve()
        if img.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            hint = f"[跳过图片：仅支持 PNG/JPG/JPEG] {img}"
            if alt:
                hint += f"  ({_strip_inline_md(alt)})"
            write_lines(hint, extra_bottom=2)
            return
        if not img.exists():
            hint = f"[跳过图片：文件不存在] {img}"
            if alt:
                hint += f"  ({_strip_inline_md(alt)})"
            write_lines(hint, extra_bottom=2)
            return
        # 尽量根据图片真实比例计算高度，避免被截断/溢出
        w_mm = avail_w
        h_mm = None
        try:
            from PIL import Image  # type: ignore

            with Image.open(img) as im:
                w_px, h_px = im.size
            if w_px and h_px:
                h_mm = w_mm * (h_px / w_px)
        except Exception:
            h_mm = None

        page_bottom = pdf.h - pdf.b_margin
        max_h_this_page = max(10.0, page_bottom - pdf.get_y())
        max_h_full_page = max(10.0, page_bottom - pdf.t_margin)

        if h_mm is not None and h_mm > max_h_this_page:
            # 当前页放不下就换页；若仍太高则按页高缩放宽度
            pdf.add_page()
            max_h_this_page = max_h_full_page
            if h_mm > max_h_this_page:
                w_mm = max(10.0, max_h_this_page * (w_mm / h_mm))
                h_mm = None  # 交给 fpdf2 按比例计算
        elif h_mm is None:
            # 无法预估时，仍保守分页
            ensure_space(60)

        pdf.image(str(img), w=w_mm)
        pdf.ln(2)
        # 轻量 caption：使用 alt 文本（如果有）
        if alt.strip():
            alt_txt = _strip_inline_md(alt.strip())
            if alt_txt:
                old_size = pdf.font_size_pt
                pdf.set_text_color(120, 120, 120)
                pdf.set_font("CN", size=9)
                write_lines(alt_txt, extra_bottom=2)
                pdf.set_font("CN", size=int(old_size))
                # 为保持兼容简单，不读取/恢复旧 text_color（不同版本结构不一），直接恢复为黑色
                pdf.set_text_color(0, 0, 0)
        pdf.ln(1)

    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if stripped == "":
            i += 1
            continue

        # code fence
        if stripped.startswith("```") or stripped.startswith("~~~"):
            fence = "```" if stripped.startswith("```") else "~~~"
            i += 1
            buf: list[str] = []
            while i < n and not lines[i].strip().startswith(fence):
                buf.append(lines[i])
                i += 1
            if i < n and lines[i].strip().startswith(fence):
                i += 1
            pdf.set_font("CN", size=10)
            pdf.set_fill_color(245, 245, 245)
            for raw in "\n".join(buf).split("\n"):
                raw = _norm(raw.rstrip("\r")) or " "
                for ln in _wrap_char(pdf, raw, avail_w):
                    ensure_space(line_h)
                    pdf.cell(
                        avail_w,
                        line_h,
                        ln,
                        new_x=XPos.LMARGIN,
                        new_y=YPos.NEXT,
                        fill=True,
                    )
            pdf.ln(2)
            pdf.set_font("CN", size=11)
            continue

        # heading
        m = RE_HEADING.match(line)
        if m:
            lvl = len(m.group(1))
            text = _strip_inline_md(m.group(2).strip())
            size = {1: 18, 2: 16, 3: 14, 4: 12, 5: 11, 6: 11}.get(lvl, 12)
            pdf.set_font("CN", size=size)
            for ln in _wrap_char(pdf, text, avail_w):
                ensure_space(7)
                pdf.cell(avail_w, 7, ln, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(1)
            pdf.set_font("CN", size=11)
            i += 1
            continue

        # hr
        if RE_HR.match(line):
            ensure_space(6)
            y = pdf.get_y() + 2
            pdf.set_draw_color(160, 160, 160)
            pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
            pdf.ln(5)
            i += 1
            continue

        # list
        m_ul = RE_UL.match(line)
        m_ol = RE_OL.match(line)
        if m_ul or m_ol:
            ordered = bool(m_ol)
            items: list[str] = []
            while i < n:
                l2 = lines[i]
                m_ul2 = RE_UL.match(l2)
                m_ol2 = RE_OL.match(l2)
                if ordered and m_ol2:
                    items.append(m_ol2.group(3).strip())
                    i += 1
                    continue
                if (not ordered) and m_ul2:
                    items.append(m_ul2.group(3).strip())
                    i += 1
                    continue
                break
            prefix_w = 8.0
            for idx, item in enumerate(items, start=1):
                prefix = f"{idx}." if ordered else "•"
                ensure_space(line_h)
                x0, y0 = pdf.get_x(), pdf.get_y()
                pdf.cell(prefix_w, line_h, prefix)
                pdf.set_xy(x0 + prefix_w, y0)
                wrapped = _wrap_char(pdf, _strip_inline_md(item), avail_w - prefix_w)
                first = True
                for ln in wrapped:
                    if first:
                        pdf.cell(avail_w - prefix_w, line_h, ln, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
                        first = False
                    else:
                        ensure_space(line_h)
                        pdf.cell(prefix_w, line_h, "", new_x=XPos.RIGHT, new_y=YPos.TOP)
                        pdf.cell(avail_w - prefix_w, line_h, ln, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(2)
            continue

        # image-only line
        if stripped.startswith("!"):
            found = False
            for m_img in RE_IMG.finditer(line):
                found = True
                alt, src = m_img.group(1), m_img.group(2)
                try_image(src, alt=alt)
            if found:
                i += 1
                continue
            i += 1
            continue

        # paragraph (gather)
        buf: list[str] = [stripped]
        i += 1
        while i < n and lines[i].strip() != "":
            nxt = lines[i].strip()
            if nxt.startswith(("```", "~~~")):
                break
            if RE_HEADING.match(nxt) or RE_HR.match(nxt) or RE_UL.match(nxt) or RE_OL.match(nxt):
                break
            buf.append(nxt)
            i += 1
        para = "\n".join(buf)
        img_matches = list(RE_IMG.finditer(para))
        text_wo_imgs = RE_IMG.sub("", para).strip()
        if text_wo_imgs:
            write_lines(text_wo_imgs)
        for m_img in img_matches:
            alt, src = m_img.group(1), m_img.group(2)
            try_image(src, alt=alt)

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_pdf))
    return out_pdf


def _cli() -> int:
    p = argparse.ArgumentParser(description="将 Markdown 转为 PDF（fpdf2，最小实现）")
    p.add_argument("input", help="输入 Markdown 文件路径（.md）")
    p.add_argument("-o", "--output", default=None, help="输出 PDF 文件路径（默认同名 .pdf）")
    args = p.parse_args()

    out = markdown_file_to_pdf_sync(args.input, args.output)
    print(f"PDF 已生成：{out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_cli())
