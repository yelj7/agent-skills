#!/usr/bin/env python3
"""Structural OOXML verifier for Word (.docx) documents.

Checks only objective structural defects that are hard to spot visually:
- Broken/unclosed Word fields (fldChar) and bookmarks (bookmarkStart/End)
- Native caption field structure (STYLEREF 1, SEQ, w:noBreakHyphen, bookmark scope)
- Duplicate caption numbers, SEQ label mismatches, leaked _Ref names, TOC placeholders
- Inherited or local keepNext/keepLines flags (editing-view black squares ▪)
- Default styles in new template-free documents (Normal + Heading 1~4)
- Unresolved draft placeholders (TODO/TBD/待补充/待确认) and duplicate punctuation

Intentionally omits prose-style regex checks (wording, spacing, parentheses,
semicolons, heading phrasing) so writing stays natural rather than mechanical.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Set, Tuple


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W_NS}
FALSE_BOOLS = ("0", "false", "off")

RE_DOUBLE_PUNCT = re.compile(r"([。，；：！？、])\1|,,|\s+([，。；：！？、])")
RE_PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME|XXX)\b|待补充|待填写|待确认|\?\?\?")
RE_CAP_STRICT = re.compile(r"^(图|表)\s*([0-9]+(?:[-－\u2011][0-9]+)?)(?:\s+(.*))?$")
RE_CAP_SPLIT_NUM = re.compile(r"^([0-9]+)(?:[-－\u2011]([0-9]+))?$")


def _q(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _xml_bool(el, default_if_present: bool = True) -> bool:
    if el is None:
        return False
    val = el.get(_q("val"))
    if val is None:
        return default_if_present
    return val.lower() not in FALSE_BOOLS


@dataclass
class Finding:
    severity: str  # ERROR or WARN
    rule: str
    location: str
    message: str
    snippet: str = ""


def _extract_visible_p_text(p_el) -> str:
    """Extract visible text from a w:p element, preserving w:noBreakHyphen and
    excluding w:del, w:instrText, and nested w:txbxContent.
    """
    parts: List[str] = []

    def walk(node) -> None:
        tag = node.tag
        if tag in (_q("del"), _q("instrText"), _q("txbxContent"), _q("pPr"), _q("rPr")):
            return
        if tag == _q("t"):
            parts.append(node.text or "")
            return
        if tag == _q("noBreakHyphen"):
            parts.append("\u2011")
            return
        if tag == _q("tab"):
            parts.append("\t")
            return
        if tag in (_q("br"), _q("cr")):
            parts.append("\n")
            return
        for ch in node:
            walk(ch)

    walk(p_el)
    return "".join(parts)


def _is_predominantly_monospace_p(p_el) -> bool:
    mono_chars = 0
    total_chars = 0
    for r in p_el.findall("w:r", NS):
        txt = "".join(t.text or "" for t in r.findall("w:t", NS))
        n = len(txt.strip())
        if n == 0:
            continue
        total_chars += n
        rpr = r.find("w:rPr", NS)
        if rpr is not None:
            rf = rpr.find("w:rFonts", NS)
            if rf is not None:
                asc = (rf.get(_q("ascii")) or "").lower()
                if asc in ("consolas", "courier new", "menlo", "monospace", "dejavu sans mono"):
                    mono_chars += n
    return total_chars > 0 and (mono_chars / total_chars) >= 0.8


def _looks_like_caption_text(txt: str) -> bool:
    return bool(
        re.match(r"^(图|表)\s*[0-9]+(?:[-－\u2011][0-9]+)?\s+\S", txt)
        and not txt.endswith(("。", "！", "？", "：", "；"))
        and len(txt) < 80
    )


def _parse_docx_styles(styles_xml):
    def_kn = def_kl = False
    def_sz = def_line = def_line_rule = def_east = def_ascii = None
    def_theme_attrs: Set[str] = set()

    dd = styles_xml.find("w:docDefaults", NS)
    if dd is not None:
        ppr_def = dd.find("w:pPrDefault/w:pPr", NS)
        if ppr_def is not None:
            if ppr_def.find("w:keepNext", NS) is not None:
                def_kn = _xml_bool(ppr_def.find("w:keepNext", NS))
            if ppr_def.find("w:keepLines", NS) is not None:
                def_kl = _xml_bool(ppr_def.find("w:keepLines", NS))
            sp = ppr_def.find("w:spacing", NS)
            if sp is not None:
                def_line = sp.get(_q("line"))
                def_line_rule = sp.get(_q("lineRule"))
        rpr_def = dd.find("w:rPrDefault/w:rPr", NS)
        if rpr_def is not None:
            sz = rpr_def.find("w:sz", NS)
            if sz is not None:
                def_sz = sz.get(_q("val"))
            rf = rpr_def.find("w:rFonts", NS)
            if rf is not None:
                def_east = rf.get(_q("eastAsia"))
                def_ascii = rf.get(_q("ascii"))
                for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                    if rf.get(_q(a)):
                        def_theme_attrs.add(a)

    default_para_sid = ""
    styles: Dict[str, dict] = {}
    for st in styles_xml.findall("w:style", NS):
        if st.get(_q("type")) != "paragraph":
            continue
        sid = st.get(_q("styleId"), "")
        if st.get(_q("default"), "").lower() in ("1", "true"):
            default_para_sid = sid
        name_el = st.find("w:name", NS)
        sname = name_el.get(_q("val"), "") if name_el is not None else ""
        based = st.find("w:basedOn", NS)
        bval = based.get(_q("val"), "") if based is not None else ""
        ppr = st.find("w:pPr", NS)
        rpr = st.find("w:rPr", NS)

        kn = kl = outline = line_val = line_rule = num_id = None
        if ppr is not None:
            if ppr.find("w:keepNext", NS) is not None:
                kn = _xml_bool(ppr.find("w:keepNext", NS))
            if ppr.find("w:keepLines", NS) is not None:
                kl = _xml_bool(ppr.find("w:keepLines", NS))
            ol = ppr.find("w:outlineLvl", NS)
            if ol is not None and ol.get(_q("val"), "").isdigit():
                v = int(ol.get(_q("val")))
                if 0 <= v <= 8:
                    outline = v
            sp = ppr.find("w:spacing", NS)
            if sp is not None:
                if sp.get(_q("line")):
                    line_val = sp.get(_q("line"))
                if sp.get(_q("lineRule")):
                    line_rule = sp.get(_q("lineRule"))
            np = ppr.find("w:numPr/w:numId", NS)
            if np is not None:
                num_id = np.get(_q("val"))

        sz = east = asc = italic = None
        theme_attrs: Set[str] = set()
        if rpr is not None:
            e_sz = rpr.find("w:sz", NS)
            if e_sz is not None:
                sz = e_sz.get(_q("val"))
            rf = rpr.find("w:rFonts", NS)
            if rf is not None:
                east = rf.get(_q("eastAsia"))
                asc = rf.get(_q("ascii"))
                for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                    if rf.get(_q(a)):
                        theme_attrs.add(a)
            e_i = rpr.find("w:i", NS)
            if e_i is not None:
                italic = _xml_bool(e_i)

        styles[sid] = {
            "name": sname, "basedOn": bval, "kn": kn, "kl": kl, "outline": outline,
            "line": line_val, "lineRule": line_rule, "numId": num_id,
            "sz": sz, "east": east, "ascii": asc, "italic": italic, "themes": theme_attrs,
        }

    def resolve(sid: str) -> dict:
        eff_sid = sid or default_para_sid
        res = {
            "sid": eff_sid, "name": styles[eff_sid]["name"] if eff_sid in styles else "",
            "kn": def_kn, "kl": def_kl, "outline": None,
            "line": def_line, "lineRule": def_line_rule, "numId": None,
            "sz": def_sz, "east": def_east, "ascii": def_ascii, "italic": False,
            "themes": set(def_theme_attrs),
        }
        seen = set()
        chain = []
        cur = eff_sid
        while cur and cur in styles and cur not in seen:
            seen.add(cur)
            chain.append(styles[cur])
            cur = styles[cur]["basedOn"]
        for item in reversed(chain):
            for k in ("kn", "kl", "outline", "line", "lineRule", "numId", "sz", "east", "ascii", "italic"):
                if item[k] is not None:
                    res[k] = item[k]
            if item["east"] or item["ascii"]:
                res["themes"] = set(item["themes"])
            else:
                res["themes"].update(item["themes"])
        return res

    return styles, default_para_sid, resolve


def _check_default_styles(styles: Dict[str, dict], resolve) -> List[Finding]:
    findings: List[Finding] = []
    name_to_sid = {v["name"].lower(): k for k, v in styles.items()}

    if "normal" in name_to_sid:
        n = resolve(name_to_sid["normal"])
        if n["sz"] != "24":
            findings.append(Finding("ERROR", "docx-normal-size", "styles.xml",
                                    f"Normal有效字号为sz={n['sz']}，默认要求为小四(24)"))
        if n["line"] != "360" or (n["lineRule"] not in (None, "auto")):
            findings.append(Finding("ERROR", "docx-normal-spacing", "styles.xml",
                                    f"Normal有效行距为line={n['line']},lineRule={n['lineRule']}，默认要求为1.5倍行距(360/auto)"))
        if n["east"] != "宋体" or n["ascii"] != "Times New Roman":
            findings.append(Finding("ERROR", "docx-normal-font", "styles.xml",
                                    f"Normal有效字体为eastAsia={n['east']},ascii={n['ascii']}，默认要求宋体+Times New Roman"))
        if n["themes"]:
            findings.append(Finding("WARN", "docx-theme-font", "styles.xml",
                                    f"Normal残留主题字体属性: {sorted(n['themes'])}"))

    expected_h = [
        ("heading 1", "黑体", "32"),
        ("heading 2", "黑体", "28"),
        ("heading 3", "宋体", "24"),
        ("heading 4", "宋体", "24"),
    ]
    for hname, exp_east, exp_sz in expected_h:
        if hname not in name_to_sid:
            continue
        h = resolve(name_to_sid[hname])
        if h["sz"] != exp_sz:
            findings.append(Finding("ERROR", "docx-heading-size", "styles.xml",
                                    f"{hname}有效字号为sz={h['sz']}，默认要求{exp_sz}"))
        if h["east"] != exp_east:
            findings.append(Finding("ERROR", "docx-heading-font", "styles.xml",
                                    f"{hname}有效中文字体为{h['east']}，默认要求{exp_east}"))
        if h["italic"]:
            findings.append(Finding("ERROR", "docx-heading-italic", "styles.xml",
                                    f"{hname}启用了斜体，默认标题不应斜体"))
        if not h["numId"]:
            findings.append(Finding("ERROR", "docx-heading-numbering", "styles.xml",
                                    f"{hname}未绑定多级自动编号(numPr)"))
    return findings


def _collect_paragraphs(body) -> List[Tuple[ET.Element, str, bool]]:
    """Collect paragraphs in document order including inside tables and SDTs."""
    items: List[Tuple[ET.Element, str, bool]] = []
    p_counter = 0
    tbl_counter = 0

    def walk_container(container, prefix: str, in_table: bool) -> None:
        nonlocal p_counter, tbl_counter
        local_p = 0
        for child in container:
            tag = child.tag
            if tag == _q("p"):
                if not in_table:
                    p_counter += 1
                    items.append((child, f"P{p_counter}", False))
                else:
                    local_p += 1
                    items.append((child, f"{prefix}P{local_p}", True))
            elif tag == _q("tbl"):
                tbl_counter += 1
                tid = tbl_counter
                for r_i, tr in enumerate(child.findall("w:tr", NS), start=1):
                    for c_i, tc in enumerate(tr.findall("w:tc", NS), start=1):
                        walk_container(tc, f"T{tid}R{r_i}C{c_i}", True)
            elif tag == _q("sdt"):
                sdtc = child.find("w:sdtContent", NS)
                if sdtc is not None:
                    walk_container(sdtc, prefix, in_table)

    walk_container(body, "", False)
    return items


def _audit_bookmarks_and_fields(para_items: List[Tuple[ET.Element, str, bool]]):
    findings: List[Finding] = []
    bm_start_ids: Dict[str, Tuple[str, str]] = {}
    bm_end_ids: Set[str] = set()
    bm_names: Dict[str, str] = {}
    field_stack: List[list] = []
    p_fields: Dict[int, List[Tuple[str, str]]] = {}
    p_in_toc: Set[int] = set()
    all_completed_fields: List[Tuple[str, str, str]] = []

    for idx, (p_el, loc, _) in enumerate(para_items):
        p_fields[idx] = []
        if any(fr[4] and fr[1] for fr in field_stack):
            p_in_toc.add(idx)

        for fs in p_el.findall(".//w:fldSimple", NS):
            instr = (fs.get(_q("instr")) or "").strip()
            res = _extract_visible_p_text(fs)
            p_fields[idx].append((instr, res))
            all_completed_fields.append((instr, res, loc))

        for el in p_el.iter():
            tag = el.tag
            if tag == _q("bookmarkStart"):
                bid = el.get(_q("id"), "")
                bname = el.get(_q("name"), "")
                if bid in bm_start_ids:
                    findings.append(Finding("ERROR", "docx-dup-bookmark-id", loc, f"书签ID重复: {bid}"))
                else:
                    bm_start_ids[bid] = (bname, loc)
                if bname and not bname.startswith("_GoBack"):
                    if bname in bm_names:
                        findings.append(Finding("ERROR", "docx-dup-bookmark-name", loc,
                                                f"书签名称重复: {bname}（首次出现在{bm_names[bname]}）"))
                    else:
                        bm_names[bname] = loc
            elif tag == _q("bookmarkEnd"):
                bid = el.get(_q("id"), "")
                if bid:
                    bm_end_ids.add(bid)
            elif tag == _q("fldChar"):
                ft = el.get(_q("fldCharType"), "")
                if ft == "begin":
                    field_stack.append([[], False, [], loc, False])
                elif ft == "separate":
                    if field_stack:
                        instr_now = "".join(field_stack[-1][0]).strip()
                        field_stack[-1][1] = True
                        if instr_now.upper().startswith("TOC"):
                            field_stack[-1][4] = True
                            p_in_toc.add(idx)
                elif ft == "end":
                    if not field_stack:
                        findings.append(Finding("ERROR", "docx-unmatched-field", loc, "发现多余的fldChar end节点"))
                    else:
                        fr = field_stack.pop()
                        instr = "".join(fr[0]).strip()
                        res = "".join(fr[2]).strip()
                        p_fields[idx].append((instr, res))
                        all_completed_fields.append((instr, res, fr[3]))
            elif tag == _q("instrText"):
                if field_stack and not field_stack[-1][1]:
                    field_stack[-1][0].append(el.text or "")
            elif tag == _q("t"):
                if field_stack and field_stack[-1][1]:
                    field_stack[-1][2].append(el.text or "")
            elif tag == _q("noBreakHyphen"):
                if field_stack and field_stack[-1][1]:
                    field_stack[-1][2].append("\u2011")

    for fr in field_stack:
        findings.append(Finding("ERROR", "docx-unclosed-field", fr[3],
                                f"域缺少结束节点(fldChar end): {''.join(fr[0]).strip()[:60]}"))

    for bid, (bname, loc) in bm_start_ids.items():
        if bid not in bm_end_ids:
            findings.append(Finding("ERROR", "docx-unclosed-bookmark", loc, f"书签缺少bookmarkEnd: id={bid} name={bname}"))

    valid_bms = set(bm_names.keys())
    for instr, res, loc in all_completed_fields:
        m_ref = re.match(r"^REF\s+([^\s\\]+)", instr, re.IGNORECASE)
        if m_ref:
            target = m_ref.group(1)
            if target not in valid_bms:
                findings.append(Finding("ERROR", "docx-broken-ref", loc, f"交叉引用书签不存在: {target}", target))
            if re.match(r"^_Ref\d+$", res):
                findings.append(Finding("ERROR", "docx-ref-leaked-name", loc,
                                        f"交叉引用缓存残留书签名“{res}”，尚未回填实际显示编号", res))
        if instr.upper().startswith("TOC") and "右键更新域" in res:
            findings.append(Finding("ERROR", "docx-toc-placeholder", loc,
                                    "目录缓存残留制作提示文字，请清除或填入实际目录缓存", res[:60]))

    return findings, p_fields, p_in_toc, bool(all_completed_fields)


def _check_caption_fields(p_el, label: str, norm_num: str,
                          flds: List[Tuple[str, str]], loc: str,
                          mode: str) -> List[Finding]:
    findings: List[Finding] = []
    instrs = [i for i, _ in flds]
    seq_instrs = [i for i in instrs if i.upper().startswith("SEQ ")]
    if not seq_instrs:
        findings.append(Finding("ERROR", "docx-static-caption", loc,
                                f"静态纯文本题注（未使用Word原生SEQ域代码）: {label}{norm_num}"))
        return findings

    m_seq = re.match(r"^SEQ\s+(\S+)", seq_instrs[0], re.IGNORECASE)
    if m_seq and m_seq.group(1) != label:
        findings.append(Finding("ERROR", "docx-seq-label-mismatch", loc,
                                f"题注标签“{label}”与SEQ序列名“{m_seq.group(1)}”不一致"))

    if "-" in norm_num and mode == "new":
        has_styleref = any(re.match(r"^STYLEREF\s+1\b", i, re.IGNORECASE) for i in instrs)
        has_s1 = any(re.search(r"\\s\s+1\b", i) for i in seq_instrs)
        has_nbh = p_el.find(".//w:noBreakHyphen", NS) is not None
        if not has_styleref:
            findings.append(Finding("ERROR", "docx-caption-missing-styleref", loc,
                                    f"按章编号题注缺少STYLEREF 1域: {label}{norm_num}"))
        if not has_s1:
            findings.append(Finding("ERROR", "docx-caption-missing-reset", loc,
                                    f"按章编号题注的SEQ域缺少\\s 1按章重置开关: {label}{norm_num}"))
        if not has_nbh:
            findings.append(Finding("WARN", "docx-caption-plain-hyphen", loc,
                                    f"按章编号题注未使用Word原生w:noBreakHyphen: {label}{norm_num}"))

    if mode == "new":
        bms = [bm for bm in p_el.findall("w:bookmarkStart", NS) if not (bm.get(_q("name")) or "").startswith("_Toc")]
        for bm in bms:
            bid = bm.get(_q("id"))
            inside = []
            recording = False
            for ch in p_el:
                if ch is bm:
                    recording = True
                    continue
                if ch.tag == _q("bookmarkEnd") and ch.get(_q("id")) == bid:
                    break
                if recording:
                    inside.append(_extract_visible_p_text(ch))
            bm_txt = "".join(inside).strip()
            if " " in bm_txt:
                findings.append(Finding("ERROR", "docx-bookmark-includes-title", loc,
                                        f"题注书签“{bm.get(_q('name'))}”包含了标题文字，交叉引用会带出整句题注", bm_txt[:60]))

    return findings


def _check_caption_sequences(caption_entries: List[Tuple[str, str, str, str]]) -> List[Finding]:
    findings: List[Finding] = []
    seen_num: Dict[Tuple[str, str], str] = {}
    last_seq: Dict[Tuple[str, Optional[int]], int] = {}

    for label, raw_num, title, loc in caption_entries:
        norm_num = raw_num.replace("\u2011", "-").replace("－", "-")
        num_key = (label, norm_num)
        if num_key in seen_num:
            findings.append(Finding(
                "ERROR", "duplicate-caption-number", loc,
                f"{label}编号重复：{label}{norm_num}（首次出现在{seen_num[num_key]}）",
                f"{label}{norm_num} {title}"[:80],
            ))
        else:
            seen_num[num_key] = loc

        m = RE_CAP_SPLIT_NUM.match(norm_num)
        if m:
            chap = int(m.group(1)) if m.group(2) is not None else None
            seq = int(m.group(2)) if m.group(2) is not None else int(m.group(1))
            seq_key = (label, chap)
            prev = last_seq.get(seq_key, 0)
            if seq != prev + 1:
                findings.append(Finding(
                    "WARN", "caption-number-jump", loc,
                    f"{label}编号跳号或未从1连续递增：{label}{norm_num}（期望序号{prev + 1}）",
                    f"{label}{norm_num} {title}"[:80],
                ))
            last_seq[seq_key] = seq

    return findings


def check_docx(path: str, *, mode: str = "new") -> List[Finding]:
    findings: List[Finding] = []
    with zipfile.ZipFile(path) as z:
        doc_xml = ET.fromstring(z.read("word/document.xml"))
        styles_xml = ET.fromstring(z.read("word/styles.xml"))
        settings_xml = ET.fromstring(z.read("word/settings.xml")) if "word/settings.xml" in z.namelist() else None

    styles, _, resolve = _parse_docx_styles(styles_xml)
    if mode == "new":
        findings.extend(_check_default_styles(styles, resolve))

    body = doc_xml.find("w:body", NS)
    para_items = _collect_paragraphs(body)
    bf_findings, p_fields, p_in_toc, has_fields = _audit_bookmarks_and_fields(para_items)
    findings.extend(bf_findings)

    caption_entries: List[Tuple[str, str, str, str]] = []
    keep_offenders: List[Tuple[str, str]] = []

    for idx, (p_el, loc, in_table) in enumerate(para_items):
        ppr = p_el.find("w:pPr", NS)
        sid = ""
        if ppr is not None:
            ps = ppr.find("w:pStyle", NS)
            if ps is not None:
                sid = ps.get(_q("val"), "")

        eff = resolve(sid)
        sname = eff["name"]

        if mode == "new":
            d_kn = ppr.find("w:keepNext", NS) if ppr is not None else None
            d_kl = ppr.find("w:keepLines", NS) if ppr is not None else None
            eff_kn = _xml_bool(d_kn) if d_kn is not None else eff["kn"]
            eff_kl = _xml_bool(d_kl) if d_kl is not None else eff["kl"]
            if eff_kn or eff_kl:
                txt_snip = _extract_visible_p_text(p_el).strip()[:40]
                keep_offenders.append((loc, txt_snip or f"(style={sname or sid})"))

        if idx in p_in_toc or sname.lower().startswith("toc") or sname.lower() == "table of figures":
            continue

        txt = _extract_visible_p_text(p_el).strip()
        if not txt:
            continue

        is_cap_style = (not in_table) and (sname.lower() == "caption" or "题注" in sname)
        if is_cap_style or ((not in_table) and _looks_like_caption_text(txt)):
            mc = RE_CAP_STRICT.match(txt)
            if mc:
                label = mc.group(1)
                norm_num = mc.group(2).replace("\u2011", "-").replace("－", "-")
                title = (mc.group(3) or "").strip()
                caption_entries.append((label, norm_num, title, loc))
                if mode in ("new", "template"):
                    findings.extend(_check_caption_fields(p_el, label, norm_num, p_fields[idx], loc, mode))

        if in_table and _is_predominantly_monospace_p(p_el):
            continue

        m_p = RE_DOUBLE_PUNCT.search(txt)
        if m_p:
            s = max(0, m_p.start() - 8)
            e = min(len(txt), m_p.end() + 8)
            findings.append(Finding("ERROR", "punctuation", loc, "重复标点或中文标点前多余空格", txt[s:e]))

        m_ph = RE_PLACEHOLDER.search(txt)
        if m_ph:
            findings.append(Finding("ERROR", "placeholder", loc, f"存在未完成占位符: {m_ph.group(0)}", txt[:100]))

    findings.extend(_check_caption_sequences(caption_entries))

    if keep_offenders:
        samples = "; ".join(f"{l}:{s}" for l, s in keep_offenders[:5])
        findings.append(Finding(
            "ERROR", "docx-keep-markers", f"{len(keep_offenders)}处段落",
            f"段落存在有效keepNext/keepLines（视图下会显示段首黑块▪），共{len(keep_offenders)}处",
            samples,
        ))

    if has_fields and settings_xml is not None:
        uf = settings_xml.find("w:updateFields", NS)
        if uf is None or not _xml_bool(uf):
            findings.append(Finding(
                "WARN", "docx-update-fields", "settings.xml",
                "文档包含域代码，建议在settings.xml启用updateFields=true以请求应用打开时刷新域",
            ))

    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description="Structural OOXML verifier for Word (.docx) documents.")
    ap.add_argument("path", help="Target .docx file")
    ap.add_argument("--mode", choices=("new", "template", "edit"), default="new",
                    help="new: default styles + strict native fields + no keep markers; "
                         "template: preserve template styles, check native fields/bookmarks; "
                         "edit: check field/bookmark integrity and hard text defects only")
    ap.add_argument("--json", action="store_true", help="Output findings as JSON")
    args = ap.parse_args()

    if not os.path.isfile(args.path):
        print(f"error: file not found: {args.path}", file=sys.stderr)
        return 2
    if not args.path.lower().endswith(".docx"):
        print("error: check_docx.py only inspects .docx files", file=sys.stderr)
        return 2

    findings = check_docx(args.path, mode=args.mode)
    errors = [f for f in findings if f.severity == "ERROR"]
    warns = [f for f in findings if f.severity == "WARN"]

    if args.json:
        print(json.dumps({
            "file": args.path,
            "mode": args.mode,
            "error_count": len(errors),
            "warn_count": len(warns),
            "findings": [asdict(f) for f in findings],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"File: {args.path} | mode={args.mode} | ERROR={len(errors)} WARN={len(warns)}")
        for f in findings:
            snip = f" | {f.snippet}" if f.snippet else ""
            print(f"[{f.severity}] ({f.rule}) {f.location}: {f.message}{snip}")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
