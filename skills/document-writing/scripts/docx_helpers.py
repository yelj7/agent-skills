#!/usr/bin/env python3
"""Pure python-docx helpers matching default engineering/technical Word styles
and native Word/WPS fields (STYLEREF/SEQ captions, _Ref bookmarks, REF links, TOC).

Intended primarily for creating clean new Word documents; for existing formal
templates, use targeted helpers (such as clear_keep_markers) without resetting styles.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor


BOOKMARK_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")
SUPPORTED_CAPTION_LABELS = ("图", "表")
FALSE_BOOLS = ("0", "false", "off")


def _xml_bool(el, default_if_present: bool = True) -> bool:
    if el is None:
        return False
    val = el.get(qn("w:val"))
    if val is None:
        return default_if_present
    return val.lower() not in FALSE_BOOLS


def _set_rfonts(rpr, east_asia: str = "宋体", ascii_font: str = "Times New Roman",
                *, clear_theme: bool = True) -> None:
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    if clear_theme:
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            rf.attrib.pop(qn(attr), None)
    rf.set(qn("w:ascii"), ascii_font)
    rf.set(qn("w:hAnsi"), ascii_font)
    rf.set(qn("w:cs"), ascii_font)
    rf.set(qn("w:eastAsia"), east_asia)


def _set_keep_flags(ppr, keep_next: Optional[bool], keep_lines: Optional[bool]) -> None:
    # Respect OOXML w:pPr element ordering: pStyle, keepNext, keepLines, ...
    for tag, val in (("w:keepLines", keep_lines), ("w:keepNext", keep_next)):
        existing = ppr.find(qn(tag))
        if val is None:
            if existing is not None:
                ppr.remove(existing)
            continue
        if existing is None:
            existing = OxmlElement(tag)
            pstyle = ppr.find(qn("w:pStyle"))
            if pstyle is not None:
                pstyle.addnext(existing)
            else:
                ppr.insert(0, existing)
        existing.set(qn("w:val"), "1" if val else "0")


def _upsert_child(parent, tag_name: str, *, before_tags: Sequence[str] = ()):
    el = parent.find(qn(tag_name))
    if el is not None:
        return el
    el = OxmlElement(tag_name)
    for bt in before_tags:
        ref = parent.find(qn(bt))
        if ref is not None:
            ref.addprevious(el)
            return el
    parent.append(el)
    return el


def _set_run_font(run, *, east_asia: str = "宋体", ascii_font: str = "Times New Roman",
                  size_pt: Optional[float] = None, bold: Optional[bool] = None,
                  italic: Optional[bool] = None, color_hex: Optional[str] = None,
                  superscript: bool = False) -> None:
    rpr = run._r.get_or_add_rPr()
    _set_rfonts(rpr, east_asia=east_asia, ascii_font=ascii_font)
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
        ics = _upsert_child(rpr, "w:iCs")
        ics.set(qn("w:val"), "1" if italic else "0")
    if color_hex is not None:
        run.font.color.rgb = RGBColor.from_string(color_hex.lstrip("#"))
    if superscript:
        va = _upsert_child(rpr, "w:vertAlign")
        va.set(qn("w:val"), "superscript")


def _usable_width_cm(doc: Document) -> float:
    sec = doc.sections[-1]
    usable_emu = sec.page_width - sec.left_margin - sec.right_margin
    return round(usable_emu / 360000.0, 2)


def _ensure_heading_numbering(doc: Document) -> int:
    """Install a 4-level decimal multilevel list linked to actual Heading 1..4 style IDs."""
    numbering_part = doc.part.numbering_part
    root = numbering_part._element

    style_ids = [doc.styles[f"Heading {lvl}"].style_id for lvl in range(1, 5)]

    # Reuse existing identical definition if already installed
    for ab in root.findall(qn("w:abstractNum")):
        lvls = ab.findall(qn("w:lvl"))
        if len(lvls) >= 4:
            matched = True
            for i, sid in enumerate(style_ids):
                ps = lvls[i].find(qn("w:pStyle"))
                if ps is None or ps.get(qn("w:val")) != sid:
                    matched = False
                    break
            if matched:
                ab_id = ab.get(qn("w:abstractNumId"))
                for nm in root.findall(qn("w:num")):
                    an = nm.find(qn("w:abstractNumId"))
                    if an is not None and an.get(qn("w:val")) == ab_id:
                        return int(nm.get(qn("w:numId")))

    used_abs = {
        int(el.get(qn("w:abstractNumId")))
        for el in root.findall(qn("w:abstractNum"))
        if el.get(qn("w:abstractNumId"), "").isdigit()
    }
    used_num = {
        int(el.get(qn("w:numId")))
        for el in root.findall(qn("w:num"))
        if el.get(qn("w:numId"), "").isdigit()
    }
    abs_id = max(used_abs, default=0) + 1
    num_id = max(used_num, default=0) + 1

    lvl_texts = ["%1", "%1.%2", "%1.%2.%3", "%1.%2.%3.%4"]
    lvls_xml = []
    for ilvl, (lvl_text, style_id) in enumerate(zip(lvl_texts, style_ids)):
        lvls_xml.append(
            f'<w:lvl w:ilvl="{ilvl}">'
            f'  <w:start w:val="1"/>'
            f'  <w:numFmt w:val="decimal"/>'
            f'  <w:pStyle w:val="{style_id}"/>'
            f'  <w:suff w:val="space"/>'
            f'  <w:lvlText w:val="{lvl_text}"/>'
            f'  <w:lvlJc w:val="left"/>'
            f'</w:lvl>'
        )
    abs_xml = (
        f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{abs_id}">'
        f'  <w:multiLevelType w:val="multilevel"/>'
        + "".join(lvls_xml)
        + "</w:abstractNum>"
    )
    num_xml = (
        f'<w:num {nsdecls("w")} w:numId="{num_id}">'
        f'  <w:abstractNumId w:val="{abs_id}"/>'
        f'</w:num>'
    )
    first_num = root.find(qn("w:num"))
    abs_el = parse_xml(abs_xml)
    if first_num is not None:
        first_num.addprevious(abs_el)
    else:
        root.append(abs_el)
    root.append(parse_xml(num_xml))
    return num_id


def enable_update_fields(doc: Document) -> None:
    """Request Word/WPS to update fields on open."""
    settings = doc.settings.element
    uf = _upsert_child(settings, "w:updateFields")
    uf.set(qn("w:val"), "true")


def _scan_existing_bookmarks(doc: Document) -> Tuple[Set[int], Set[str]]:
    ids: Set[int] = set()
    names: Set[str] = set()
    for el in doc.element.body.iter(qn("w:bookmarkStart")):
        bid = el.get(qn("w:id"), "")
        if bid.isdigit():
            ids.add(int(bid))
        name = el.get(qn("w:name"), "")
        if name:
            names.add(name)
    return ids, names


@dataclass
class _PendingRef:
    bookmark_name: str
    run: object


@dataclass
class _TocSlot:
    kind: str  # "main", "图", "表"
    max_level: int
    run: object


@dataclass
class DocBuilder:
    """Stateful helper for creating clean new Word documents with native fields,
    unique bookmarks, verified forward/backward cross-references, and cached TOC text.
    """
    doc: Document
    by_chapter_captions: bool = True
    chapter_num: int = 0
    _heading_counters: List[int] = field(default_factory=lambda: [0, 0, 0, 0])
    _caption_seq: Dict[str, int] = field(default_factory=lambda: {"图": 0, "表": 0})
    _caption_mode: Dict[str, bool] = field(default_factory=dict)
    _used_bm_ids: Set[int] = field(default_factory=set)
    _used_bm_names: Set[str] = field(default_factory=set)
    _bm_id_cursor: int = 100
    _bm_seq_cursor: int = 100001
    _caption_bookmarks: Dict[str, str] = field(default_factory=dict)
    _pending_refs: List[_PendingRef] = field(default_factory=list)
    _headings_log: List[Tuple[int, str, str]] = field(default_factory=list)
    _captions_log: List[Tuple[str, str, str]] = field(default_factory=list)
    _toc_slots: List[_TocSlot] = field(default_factory=list)

    def __post_init__(self) -> None:
        existing_ids, existing_names = _scan_existing_bookmarks(self.doc)
        self._used_bm_ids.update(existing_ids)
        self._used_bm_names.update(existing_names)
        if self._used_bm_ids:
            self._bm_id_cursor = max(self._bm_id_cursor, max(self._used_bm_ids) + 1)

    def _allocate_bookmark(self, requested_name: Optional[str] = None, prefix: str = "_Ref") -> Tuple[int, str]:
        while self._bm_id_cursor in self._used_bm_ids:
            self._bm_id_cursor += 1
        bm_id = self._bm_id_cursor
        self._bm_id_cursor += 1

        if requested_name is not None:
            if not BOOKMARK_NAME_RE.match(requested_name):
                raise ValueError(f"非法书签名称: {requested_name!r}")
            if requested_name in self._used_bm_names:
                raise ValueError(f"书签名称重复: {requested_name!r}")
            bm_name = requested_name
        else:
            while True:
                cand = f"{prefix}{self._bm_seq_cursor}"
                self._bm_seq_cursor += 1
                if cand not in self._used_bm_names:
                    bm_name = cand
                    break

        self._used_bm_ids.add(bm_id)
        self._used_bm_names.add(bm_name)
        return bm_id, bm_name

    def add_heading(self, text: str, level: int = 1):
        if level < 1 or level > 4:
            raise ValueError("level must be between 1 and 4")
        self._heading_counters[level - 1] += 1
        for i in range(level, 4):
            self._heading_counters[i] = 0
        if level == 1:
            self.chapter_num = self._heading_counters[0]
            for lbl, use_chap in self._caption_mode.items():
                if use_chap:
                    self._caption_seq[lbl] = 0
            if self.by_chapter_captions:
                for lbl in SUPPORTED_CAPTION_LABELS:
                    if lbl not in self._caption_mode:
                        self._caption_seq[lbl] = 0

        num_str = ".".join(str(self._heading_counters[i]) for i in range(level))
        self._headings_log.append((level, num_str, text))
        p = self.doc.add_paragraph(style=f"Heading {level}")
        p.add_run(text)
        return p

    def add_body(self, text: str = "", *, first_line_indent: bool = True):
        p = self.doc.add_paragraph(style="Normal")
        if not first_line_indent:
            ppr = p._p.get_or_add_pPr()
            ind = _upsert_child(ppr, "w:ind", before_tags=("w:jc", "w:rPr"))
            ind.set(qn("w:firstLine"), "0")
            ind.set(qn("w:firstLineChars"), "0")
        if text:
            p.add_run(text)
        return p

    def add_toc(self, title: str = "目录", levels: str = "1-3"):
        max_lvl = int(levels.split("-")[-1]) if "-" in levels else int(levels)
        p_toc, val_run = _add_toc_block(self.doc, title, f'TOC \\o "{levels}" \\h \\z \\u')
        self._toc_slots.append(_TocSlot("main", max_lvl, val_run))
        return p_toc

    def add_list_of_figures(self, title: str = "图目录"):
        p_toc, val_run = _add_toc_block(self.doc, title, 'TOC \\h \\z \\c "图"')
        self._toc_slots.append(_TocSlot("图", 1, val_run))
        return p_toc

    def add_list_of_tables(self, title: str = "表目录"):
        p_toc, val_run = _add_toc_block(self.doc, title, 'TOC \\h \\z \\c "表"')
        self._toc_slots.append(_TocSlot("表", 1, val_run))
        return p_toc

    def add_caption(self, label: str, title: str, *, bookmark_name: Optional[str] = None,
                    by_chapter: Optional[bool] = None) -> Tuple[object, str, str]:
        if label not in SUPPORTED_CAPTION_LABELS:
            raise ValueError(f"不支持的题注标签: {label!r}，当前仅支持 {SUPPORTED_CAPTION_LABELS}")
        use_chap = self.by_chapter_captions if by_chapter is None else by_chapter
        if label in self._caption_mode and self._caption_mode[label] != use_chap:
            raise ValueError(f"同一文档内标签“{label}”不能混用按章编号与连续编号")
        self._caption_mode[label] = use_chap

        if use_chap and self.chapter_num < 1:
            raise ValueError("按章编号的题注必须位于一级标题之后")

        self._caption_seq[label] = self._caption_seq.get(label, 0) + 1
        seq = self._caption_seq[label]
        bm_id, bm_name = self._allocate_bookmark(bookmark_name)
        p, display = add_native_caption(
            self.doc,
            label=label,
            title=title,
            bookmark_id=bm_id,
            bookmark_name=bm_name,
            by_chapter=use_chap,
            chapter_num=self.chapter_num,
            seq_num=seq,
        )
        self._caption_bookmarks[bm_name] = display
        self._captions_log.append((label, display, title))
        return p, bm_name, display

    def add_cross_ref(self, paragraph, bookmark_name: str, display_text: Optional[str] = None,
                      *, size_pt: Optional[float] = None):
        """Insert a REF cross-reference. Supports forward references resolved in finalize()."""
        if display_text is not None:
            cached = display_text
            val_run = add_native_cross_ref(paragraph, bookmark_name, cached, size_pt=size_pt)
            return val_run
        if bookmark_name in self._caption_bookmarks:
            cached = self._caption_bookmarks[bookmark_name]
            val_run = add_native_cross_ref(paragraph, bookmark_name, cached, size_pt=size_pt)
            return val_run
        # Forward reference: create empty cached run and resolve on finalize()
        val_run = add_native_cross_ref(paragraph, bookmark_name, "", size_pt=size_pt)
        self._pending_refs.append(_PendingRef(bookmark_name, val_run))
        return val_run

    def add_figure(self, image_path: str, title: str, *, width_cm: Optional[float] = None,
                   bookmark_name: Optional[str] = None, by_chapter: Optional[bool] = None):
        w = width_cm if width_cm is not None else min(14.0, _usable_width_cm(self.doc))
        p_img = self.doc.add_paragraph(style="Normal")
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ppr = p_img._p.get_or_add_pPr()
        ind = _upsert_child(ppr, "w:ind", before_tags=("w:jc", "w:rPr"))
        ind.set(qn("w:firstLine"), "0")
        ind.set(qn("w:firstLineChars"), "0")
        sp = _upsert_child(ppr, "w:spacing", before_tags=("w:ind", "w:jc", "w:rPr"))
        sp.set(qn("w:before"), "120")
        sp.set(qn("w:after"), "60")
        sp.set(qn("w:line"), "240")
        sp.set(qn("w:lineRule"), "auto")
        _set_keep_flags(ppr, False, False)
        p_img.add_run().add_picture(image_path, width=Cm(w))
        return self.add_caption("图", title, bookmark_name=bookmark_name, by_chapter=by_chapter)

    def add_table(self, headers: Sequence[str], rows: Sequence[Sequence[str]], *,
                  col_widths_cm: Optional[Sequence[float]] = None,
                  caption: Optional[str] = None,
                  bookmark_name: Optional[str] = None,
                  by_chapter: Optional[bool] = None,
                  header_fill: str = "F2F4F7"):
        _validate_table_inputs(headers, rows, col_widths_cm)
        cap_info = None
        if caption:
            cap_info = self.add_caption("表", caption, bookmark_name=bookmark_name, by_chapter=by_chapter)
        tbl = add_styled_table(
            self.doc, headers, rows, col_widths_cm=col_widths_cm, header_fill=header_fill
        )
        return tbl, cap_info

    def add_code_block(self, code_text: str, *, width_cm: Optional[float] = None):
        return add_code_block(self.doc, code_text, width_cm=width_cm)

    def finalize(self) -> None:
        """Resolve all forward cross-references and populate clean cached TOC text."""
        missing = []
        for pref in self._pending_refs:
            if pref.bookmark_name not in self._caption_bookmarks:
                missing.append(pref.bookmark_name)
            else:
                pref.run.text = self._caption_bookmarks[pref.bookmark_name]
        if missing:
            raise ValueError(f"存在未定义的交叉引用书签: {missing}")
        self._pending_refs.clear()

        for slot in self._toc_slots:
            if slot.kind == "main":
                lines = [
                    f"{'  ' * (lvl - 1)}{num} {txt}"
                    for lvl, num, txt in self._headings_log
                    if lvl <= slot.max_level
                ]
            else:
                lines = [
                    f"{disp} {title}"
                    for lbl, disp, title in self._captions_log
                    if lbl == slot.kind
                ]
            slot.run.text = "\n".join(lines)

    def save(self, path: str) -> None:
        self.finalize()
        self.doc.save(path)


def create_document(
    *,
    margin_top_cm: float = 2.54,
    margin_bottom_cm: float = 2.54,
    margin_left_cm: float = 3.18,
    margin_right_cm: float = 3.18,
    heading_keep_next: bool = False,
    by_chapter_captions: bool = True,
) -> DocBuilder:
    """Create a clean A4 Word document matching the default engineering report style."""
    doc = Document()

    for sec in doc.sections:
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(margin_top_cm)
        sec.bottom_margin = Cm(margin_bottom_cm)
        sec.left_margin = Cm(margin_left_cm)
        sec.right_margin = Cm(margin_right_cm)

    styles_el = doc.styles.element
    dd = styles_el.find(qn("w:docDefaults"))
    if dd is not None:
        rpr_def = dd.find(qn("w:rPrDefault"))
        if rpr_def is not None:
            rpr = _upsert_child(rpr_def, "w:rPr")
            _set_rfonts(rpr, east_asia="宋体", ascii_font="Times New Roman", clear_theme=True)

    # Normal style: 12pt (小四) 宋体 + TNR, 1.5x line spacing, justified, 2-char indent
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal.font.color.rgb = RGBColor(0x00, 0x00, 0x00)
    _set_rfonts(normal._element.get_or_add_rPr(), east_asia="宋体", ascii_font="Times New Roman", clear_theme=True)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal_ppr = normal._element.get_or_add_pPr()
    ind = _upsert_child(normal_ppr, "w:ind", before_tags=("w:jc", "w:rPr"))
    ind.set(qn("w:firstLine"), "480")
    ind.set(qn("w:firstLineChars"), "200")
    _set_keep_flags(normal_ppr, None, None)

    num_id = _ensure_heading_numbering(doc)
    heading_specs = [
        (1, "黑体", 16, 6, 6),
        (2, "黑体", 14, 6, 3),
        (3, "宋体", 12, 6, 3),
        (4, "宋体", 12, 3, 0),
    ]
    for level, cn_font, size_pt, before_pt, after_pt in heading_specs:
        st = doc.styles[f"Heading {level}"]
        st.font.name = "Times New Roman"
        st.font.size = Pt(size_pt)
        st.font.bold = True
        st.font.italic = False
        st.font.color.rgb = RGBColor(0x00, 0x00, 0x00)
        rpr_h = st._element.get_or_add_rPr()
        _set_rfonts(rpr_h, east_asia=cn_font, ascii_font="Times New Roman", clear_theme=True)
        ics = _upsert_child(rpr_h, "w:iCs")
        ics.set(qn("w:val"), "0")

        pf = st.paragraph_format
        pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
        pf.space_before = Pt(before_pt)
        pf.space_after = Pt(after_pt)

        ppr = st._element.get_or_add_pPr()
        _set_keep_flags(ppr, True if heading_keep_next else False, False)
        num_pr = _upsert_child(ppr, "w:numPr", before_tags=("w:spacing", "w:ind", "w:jc", "w:outlineLvl", "w:rPr"))
        for child in list(num_pr):
            num_pr.remove(child)
        ilvl_el = OxmlElement("w:ilvl")
        ilvl_el.set(qn("w:val"), str(level - 1))
        nid_el = OxmlElement("w:numId")
        nid_el.set(qn("w:val"), str(num_id))
        num_pr.append(ilvl_el)
        num_pr.append(nid_el)

        ind_h = _upsert_child(ppr, "w:ind", before_tags=("w:jc", "w:outlineLvl", "w:rPr"))
        ind_h.set(qn("w:firstLine"), "0")
        ind_h.set(qn("w:firstLineChars"), "0")

    # Caption style: 10.5pt (五号) 宋体 + TNR, centered, single spacing, zero keepNext/keepLines
    cap = doc.styles["Caption"] if "Caption" in doc.styles else doc.styles.add_style("Caption", 1)
    cap.font.name = "Times New Roman"
    cap.font.size = Pt(10.5)
    cap.font.bold = False
    cap.font.italic = False
    cap.font.color.rgb = RGBColor(0x00, 0x00, 0x00)
    rpr_c = cap._element.get_or_add_rPr()
    _set_rfonts(rpr_c, east_asia="宋体", ascii_font="Times New Roman", clear_theme=True)
    ics_c = _upsert_child(rpr_c, "w:iCs")
    ics_c.set(qn("w:val"), "0")
    cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    cap.paragraph_format.space_before = Pt(3)
    cap.paragraph_format.space_after = Pt(6)
    cap_ppr = cap._element.get_or_add_pPr()
    cap_ind = _upsert_child(cap_ppr, "w:ind", before_tags=("w:jc", "w:rPr"))
    cap_ind.set(qn("w:firstLine"), "0")
    cap_ind.set(qn("w:firstLineChars"), "0")
    _set_keep_flags(cap_ppr, False, False)

    enable_update_fields(doc)
    return DocBuilder(doc=doc, by_chapter_captions=by_chapter_captions)


def _append_complex_field(paragraph, instr: str, cached_text: str = "",
                          *, east_asia: str = "宋体", size_pt: Optional[float] = None,
                          bold: Optional[bool] = None, superscript: bool = False):
    def _make_run():
        r = paragraph.add_run()
        if size_pt is not None or bold is not None or superscript:
            _set_run_font(r, east_asia=east_asia, ascii_font="Times New Roman",
                          size_pt=size_pt, bold=bold, color_hex="000000", superscript=superscript)
        return r

    r_begin = _make_run()
    fc_begin = OxmlElement("w:fldChar")
    fc_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fc_begin)

    r_instr = _make_run()
    it = OxmlElement("w:instrText")
    it.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    it.text = f" {instr.strip()} "
    r_instr._r.append(it)

    r_sep = _make_run()
    fc_sep = OxmlElement("w:fldChar")
    fc_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fc_sep)

    r_val = _make_run()
    if cached_text:
        r_val.text = cached_text

    r_end = _make_run()
    fc_end = OxmlElement("w:fldChar")
    fc_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fc_end)
    return r_val


def add_native_caption(
    doc: Document,
    *,
    label: str,
    title: str,
    bookmark_id: int,
    bookmark_name: str,
    by_chapter: bool = True,
    chapter_num: int = 1,
    seq_num: int = 1,
) -> Tuple[object, str]:
    """Insert a Word/WPS-native caption with STYLEREF/noBreakHyphen/SEQ + _Ref bookmark."""
    p = doc.add_paragraph(style="Caption")
    ppr = p._p.get_or_add_pPr()
    _set_keep_flags(ppr, False, False)

    bm_start = OxmlElement("w:bookmarkStart")
    bm_start.set(qn("w:id"), str(bookmark_id))
    bm_start.set(qn("w:name"), bookmark_name)
    p._p.append(bm_start)

    p.add_run(label)
    if by_chapter:
        _append_complex_field(p, "STYLEREF 1 \\s", str(chapter_num))
        r_hyph = p.add_run()
        r_hyph._r.append(OxmlElement("w:noBreakHyphen"))
        _append_complex_field(p, f"SEQ {label} \\* ARABIC \\s 1", str(seq_num))
        display = f"{label}{chapter_num}-{seq_num}"
    else:
        _append_complex_field(p, f"SEQ {label} \\* ARABIC", str(seq_num))
        display = f"{label}{seq_num}"

    bm_end = OxmlElement("w:bookmarkEnd")
    bm_end.set(qn("w:id"), str(bookmark_id))
    p._p.append(bm_end)

    p.add_run(f" {title}")
    return p, display


def add_native_cross_ref(paragraph, bookmark_name: str, display_text: str,
                         *, size_pt: Optional[float] = None):
    """Insert a Word/WPS-native REF cross-reference pointing to a caption bookmark."""
    return _append_complex_field(paragraph, f"REF {bookmark_name} \\h", display_text, size_pt=size_pt)


def add_superscript_citation_ref(paragraph, bookmark_name: str, display_text: str,
                                 *, size_pt: Optional[float] = None):
    """Insert a superscript academic citation REF field that retains superscript after F9."""
    return _append_complex_field(
        paragraph, f"REF {bookmark_name} \\r \\h \\* CHARFORMAT", display_text,
        size_pt=size_pt, superscript=True
    )


def _add_toc_block(doc: Document, title: str, instr: str):
    p_title = doc.add_paragraph(style="Normal")
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ppr = p_title._p.get_or_add_pPr()
    ind = _upsert_child(ppr, "w:ind", before_tags=("w:jc", "w:rPr"))
    ind.set(qn("w:firstLine"), "0")
    ind.set(qn("w:firstLineChars"), "0")
    _set_keep_flags(ppr, False, False)
    r_t = p_title.add_run(title)
    _set_run_font(r_t, east_asia="黑体", ascii_font="Times New Roman", size_pt=15.0, bold=True, color_hex="000000")

    p_toc = doc.add_paragraph(style="Normal")
    p_toc.alignment = WD_ALIGN_PARAGRAPH.LEFT
    ppr2 = p_toc._p.get_or_add_pPr()
    ind2 = _upsert_child(ppr2, "w:ind", before_tags=("w:jc", "w:rPr"))
    ind2.set(qn("w:firstLine"), "0")
    ind2.set(qn("w:firstLineChars"), "0")
    _set_keep_flags(ppr2, False, False)
    val_run = _append_complex_field(p_toc, instr, "")
    return p_toc, val_run


def add_toc(doc: Document, title: str = "目录", levels: str = "1-3"):
    p_toc, _ = _add_toc_block(doc, title, f'TOC \\o "{levels}" \\h \\z \\u')
    return p_toc


def add_caption_toc(doc: Document, label: str = "图", title: Optional[str] = None):
    heading = title or f"{label}目录"
    p_toc, _ = _add_toc_block(doc, heading, f'TOC \\h \\z \\c "{label}"')
    return p_toc


def _validate_table_inputs(headers: Sequence[str], rows: Sequence[Sequence[str]],
                           col_widths_cm: Optional[Sequence[float]]) -> None:
    if not headers:
        raise ValueError("表格至少需要一列")
    ncols = len(headers)
    for i, row in enumerate(rows, start=1):
        if len(row) != ncols:
            raise ValueError(f"第{i}行有{len(row)}列，表头有{ncols}列")
    if col_widths_cm is not None and len(col_widths_cm) != ncols:
        raise ValueError(f"列宽数量({len(col_widths_cm)})与表头列数({ncols})不一致")


def _set_cell_borders(tc_pr, color: str = "000000", sz: str = "4") -> None:
    borders = _upsert_child(tc_pr, "w:tcBorders", before_tags=("w:shd", "w:tcMar", "w:vAlign"))
    for child in list(borders):
        borders.remove(child)
    for side in ("top", "left", "bottom", "right"):
        b = OxmlElement(f"w:{side}")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), sz)
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), color)
        borders.append(b)


def _set_cell_shading(tc_pr, fill_hex: str) -> None:
    shd = _upsert_child(tc_pr, "w:shd", before_tags=("w:tcMar", "w:vAlign"))
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex.lstrip("#"))


def _set_table_cell_margins(tbl_pr, top: int = 50, bottom: int = 50, left: int = 108, right: int = 108) -> None:
    mar = _upsert_child(tbl_pr, "w:tblCellMar", before_tags=("w:tblLook",))
    for child in list(mar):
        mar.remove(child)
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        mar.append(el)


def _sync_tbl_grid(tbl, col_widths_cm: Sequence[float]) -> None:
    tbl_grid = tbl._tbl.tblGrid
    if tbl_grid is not None:
        cols = tbl_grid.findall(qn("w:gridCol"))
        for col_el, w_cm in zip(cols, col_widths_cm):
            col_el.set(qn("w:w"), str(int(round(w_cm * 566.929))))
    for col, w_cm in zip(tbl.columns, col_widths_cm):
        col.width = Cm(w_cm)


def add_styled_table(
    doc: Document,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    col_widths_cm: Optional[Sequence[float]] = None,
    header_fill: str = "F2F4F7",
):
    """Insert a fixed-width table with tblHeader, row cantSplit, synced tblGrid, and zero keep markers."""
    _validate_table_inputs(headers, rows, col_widths_cm)
    ncols = len(headers)
    if col_widths_cm is None:
        total_w = _usable_width_cm(doc)
        col_widths_cm = [round(total_w / ncols, 2)] * ncols
    total_dxa = int(round(sum(col_widths_cm) * 566.929))

    tbl = doc.add_table(rows=1 + len(rows), cols=ncols)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False

    tbl_pr = tbl._tbl.tblPr
    tbl_w = _upsert_child(tbl_pr, "w:tblW", before_tags=("w:jc", "w:tblBorders", "w:tblLayout", "w:tblCellMar", "w:tblLook"))
    tbl_w.set(qn("w:w"), str(total_dxa))
    tbl_w.set(qn("w:type"), "dxa")
    layout = _upsert_child(tbl_pr, "w:tblLayout", before_tags=("w:tblCellMar", "w:tblLook"))
    layout.set(qn("w:type"), "fixed")
    _set_table_cell_margins(tbl_pr)
    _sync_tbl_grid(tbl, col_widths_cm)

    all_rows = [headers] + list(rows)
    for r_idx, row_vals in enumerate(all_rows):
        tr = tbl.rows[r_idx]._tr
        tr_pr = tr.get_or_add_trPr()
        _upsert_child(tr_pr, "w:cantSplit")
        if r_idx == 0:
            _upsert_child(tr_pr, "w:tblHeader")

        for c_idx in range(ncols):
            val = str(row_vals[c_idx])
            cell = tbl.rows[r_idx].cells[c_idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = _upsert_child(tc_pr, "w:tcW", before_tags=("w:tcBorders", "w:shd", "w:vAlign"))
            tc_w.set(qn("w:w"), str(int(round(col_widths_cm[c_idx] * 566.929))))
            tc_w.set(qn("w:type"), "dxa")
            _set_cell_borders(tc_pr, color="000000", sz="4")
            if r_idx == 0 and header_fill:
                _set_cell_shading(tc_pr, header_fill)

            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if r_idx == 0 else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            ppr = p._p.get_or_add_pPr()
            ind = _upsert_child(ppr, "w:ind", before_tags=("w:jc", "w:rPr"))
            ind.set(qn("w:firstLine"), "0")
            ind.set(qn("w:firstLineChars"), "0")
            _set_keep_flags(ppr, False, False)

            run = p.add_run(val)
            _set_run_font(run, east_asia="宋体", ascii_font="Times New Roman",
                          size_pt=10.5, bold=(r_idx == 0), color_hex="000000")
    return tbl


def add_code_block(doc: Document, code_text: str, *, width_cm: Optional[float] = None):
    """Insert a clean monospace code block box with light gray fill and subtle border."""
    w_cm = width_cm if width_cm is not None else _usable_width_cm(doc)
    lines = code_text.rstrip("\n").splitlines() or [""]
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False

    w_dxa = int(round(w_cm * 566.929))
    tbl_pr = tbl._tbl.tblPr
    tbl_w = _upsert_child(tbl_pr, "w:tblW", before_tags=("w:jc", "w:tblBorders", "w:tblLayout", "w:tblCellMar", "w:tblLook"))
    tbl_w.set(qn("w:w"), str(w_dxa))
    tbl_w.set(qn("w:type"), "dxa")
    layout = _upsert_child(tbl_pr, "w:tblLayout", before_tags=("w:tblCellMar", "w:tblLook"))
    layout.set(qn("w:type"), "fixed")
    _set_table_cell_margins(tbl_pr, top=80, bottom=80, left=140, right=140)
    _sync_tbl_grid(tbl, [w_cm])

    tr_pr = tbl.rows[0]._tr.get_or_add_trPr()
    if len(lines) <= 25:
        _upsert_child(tr_pr, "w:cantSplit")

    cell = tbl.rows[0].cells[0]
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = _upsert_child(tc_pr, "w:tcW", before_tags=("w:tcBorders", "w:shd", "w:vAlign"))
    tc_w.set(qn("w:w"), str(w_dxa))
    tc_w.set(qn("w:type"), "dxa")
    _set_cell_borders(tc_pr, color="D0D7DE", sz="4")
    _set_cell_shading(tc_pr, "F6F8FA")

    for idx, line in enumerate(lines):
        p = cell.paragraphs[0] if idx == 0 else cell.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        ppr = p._p.get_or_add_pPr()
        ind = _upsert_child(ppr, "w:ind", before_tags=("w:jc", "w:rPr"))
        ind.set(qn("w:firstLine"), "0")
        ind.set(qn("w:firstLineChars"), "0")
        _set_keep_flags(ppr, False, False)
        run = p.add_run(line)
        _set_run_font(run, east_asia="宋体", ascii_font="Consolas", size_pt=9.5, color_hex="1F2328")
    return tbl


def resolve_paragraph_style_chain(styles_el):
    """Build resolver for effective keepNext, keepLines, outlineLvl, and default style."""
    def_kn = False
    def_kl = False
    dd = styles_el.find(qn("w:docDefaults"))
    if dd is not None:
        ppr_def = dd.find(qn("w:pPrDefault"))
        if ppr_def is not None:
            ppr = ppr_def.find(qn("w:pPr"))
            if ppr is not None:
                if ppr.find(qn("w:keepNext")) is not None:
                    def_kn = _xml_bool(ppr.find(qn("w:keepNext")))
                if ppr.find(qn("w:keepLines")) is not None:
                    def_kl = _xml_bool(ppr.find(qn("w:keepLines")))

    default_para_sid = ""
    style_map = {}
    for st in styles_el.findall(qn("w:style")):
        if st.get(qn("w:type")) != "paragraph":
            continue
        sid = st.get(qn("w:styleId"), "")
        if _xml_bool(st, default_if_present=False) or st.get(qn("w:default"), "").lower() in ("1", "true"):
            default_para_sid = sid
        name_el = st.find(qn("w:name"))
        sname = name_el.get(qn("w:val"), "") if name_el is not None else ""
        based = st.find(qn("w:basedOn"))
        bval = based.get(qn("w:val"), "") if based is not None else ""
        ppr = st.find(qn("w:pPr"))
        kn = kl = outline = None
        if ppr is not None:
            e_kn = ppr.find(qn("w:keepNext"))
            e_kl = ppr.find(qn("w:keepLines"))
            if e_kn is not None:
                kn = _xml_bool(e_kn)
            if e_kl is not None:
                kl = _xml_bool(e_kl)
            ol = ppr.find(qn("w:outlineLvl"))
            if ol is not None and ol.get(qn("w:val"), "").isdigit():
                val_ol = int(ol.get(qn("w:val")))
                if 0 <= val_ol <= 8:
                    outline = val_ol
        style_map[sid] = (sname, bval, kn, kl, outline)

    def resolve(sid: str):
        effective_sid = sid or default_para_sid
        kn, kl, outline = def_kn, def_kl, None
        seen = set()
        chain = []
        cur = effective_sid
        while cur and cur in style_map and cur not in seen:
            seen.add(cur)
            chain.append(style_map[cur])
            cur = style_map[cur][1]
        for _, _, s_kn, s_kl, s_ol in reversed(chain):
            if s_kn is not None:
                kn = s_kn
            if s_kl is not None:
                kl = s_kl
            if s_ol is not None:
                outline = s_ol
        sname = style_map[effective_sid][0] if effective_sid in style_map else ""
        return kn, kl, outline, sname

    return resolve


def clear_keep_markers(doc: Document, *, include_headings: bool = False) -> int:
    """Explicitly disable keepNext/keepLines on paragraphs (handling docDefaults,
    default paragraph style, and basedOn inheritance) so Word/WPS editing views do not
    show black square margin markers. Idempotent across repeated calls.
    """
    resolve = resolve_paragraph_style_chain(doc.styles.element)
    touched = 0
    for p_el in doc.element.body.iter(qn("w:p")):
        ppr = p_el.find(qn("w:pPr"))
        sid = ""
        if ppr is not None:
            ps = ppr.find(qn("w:pStyle"))
            if ps is not None:
                sid = ps.get(qn("w:val"), "")
        inh_kn, inh_kl, outline, sname = resolve(sid)
        is_heading = (outline is not None) or bool(re.match(r"^(heading|标题)\s*[1-9]", sname.lower()))
        if is_heading and not include_headings:
            continue
        direct_kn = ppr.find(qn("w:keepNext")) if ppr is not None else None
        direct_kl = ppr.find(qn("w:keepLines")) if ppr is not None else None
        eff_kn = _xml_bool(direct_kn) if direct_kn is not None else inh_kn
        eff_kl = _xml_bool(direct_kl) if direct_kl is not None else inh_kl
        if eff_kn or eff_kl:
            if ppr is None:
                ppr = OxmlElement("w:pPr")
                p_el.insert(0, ppr)
            _set_keep_flags(ppr, False, False)
            touched += 1
    return touched
