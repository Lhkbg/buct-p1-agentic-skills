#!/usr/bin/env python3
"""Deterministic, evidence-anchored PDF extraction using Poppler and optional OCR."""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET

PARSER_VERSION = "1.0.0"


class ParserError(Exception):
    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def run(command: list[str], timeout: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, text=True, encoding="utf-8", errors="replace",
                              capture_output=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise ParserError(f"required executable not found: {command[0]}", 3) from exc
    except subprocess.TimeoutExpired as exc:
        raise ParserError(f"command timed out: {command[0]} ({timeout}s)", 4) from exc


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_pdfinfo(text: str) -> dict:
    result = {}
    for raw in text.splitlines():
        if ":" in raw:
            key, value = raw.split(":", 1)
            result[key.strip()] = value.strip()
    pages = result.get("Pages", "0")
    try:
        result["Pages"] = int(pages)
    except ValueError:
        result["Pages"] = 0
    return result


def native_lines(pdf: Path, timeout: int) -> tuple[list[dict], str]:
    proc = run(["pdftotext", "-enc", "UTF-8", "-bbox-layout", str(pdf), "-"], timeout)
    if proc.returncode:
        raise ParserError("pdftotext -bbox-layout failed: " + proc.stderr.strip()[:1000], 5)
    try:
        root = ET.fromstring(proc.stdout)
    except ET.ParseError as exc:
        raise ParserError(f"invalid bbox XHTML from pdftotext: {exc}", 5) from exc
    pages = []
    for page_no, node in enumerate((n for n in root.iter() if local_name(n.tag) == "page"), 1):
        try:
            width, height = float(node.attrib["width"]), float(node.attrib["height"])
        except (KeyError, ValueError) as exc:
            raise ParserError(f"page {page_no} has invalid dimensions", 5) from exc
        lines = []
        for line_node in (n for n in node.iter() if local_name(n.tag) == "line"):
            words = []
            for word in (n for n in line_node.iter() if local_name(n.tag) == "word"):
                try:
                    box = [float(word.attrib[k]) for k in ("xMin", "yMin", "xMax", "yMax")]
                except (KeyError, ValueError):
                    continue
                words.append({"text": word.text or "", "bbox": box})
            if not words:
                continue
            text = " ".join(w["text"] for w in words).strip()
            if not text:
                continue
            try:
                box = [float(line_node.attrib[k]) for k in ("xMin", "yMin", "xMax", "yMax")]
            except (KeyError, ValueError):
                box = union_boxes([w["bbox"] for w in words])
            lines.append({"id": f"p{page_no:04d}-s{len(lines)+1:04d}", "text": text,
                          "bbox": box, "words": words, "source_order": len(lines),
                          "role": "body", "excluded_from_body": False,
                          "extraction_method": "native_text", "confidence": None})
        pages.append({"page": page_no, "width": width, "height": height, "lines": lines,
                      "extraction_method": "native_text", "ocr_attempted": False})
    return pages, proc.stdout


def union_boxes(boxes: list[list[float]]) -> list[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def percentile(values: list[float], fraction: float) -> float:
    values = sorted(values)
    if not values:
        return 0.0
    return values[min(len(values) - 1, max(0, round((len(values) - 1) * fraction)))]


def normalized_running_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold()
    value = re.sub(r"\d+", "#", value)
    return re.sub(r"\s+", " ", value).strip()


def mark_running_matter(pages: list[dict]) -> dict:
    candidates = {}
    for page in pages:
        h = page["height"]
        for line in page["lines"]:
            y0, y1 = line["bbox"][1], line["bbox"][3]
            zone = "running_header" if y1 <= h * 0.12 else "running_footer" if y0 >= h * 0.88 else None
            if zone:
                candidates.setdefault((zone, normalized_running_text(line["text"])), set()).add(page["page"])
    required = max(2, math.ceil(len(pages) * 0.5)) if len(pages) >= 2 else len(pages) + 1
    repeated = {key: numbers for key, numbers in candidates.items() if len(numbers) >= required}
    marked = 0
    for page in pages:
        h = page["height"]
        for line in page["lines"]:
            y0, y1 = line["bbox"][1], line["bbox"][3]
            zone = "running_header" if y1 <= h * 0.12 else "running_footer" if y0 >= h * 0.88 else None
            if zone and (zone, normalized_running_text(line["text"])) in repeated:
                line["role"] = zone
                line["excluded_from_body"] = True
                marked += 1
    return {"marked_lines": marked, "minimum_distinct_pages": required,
            "repeated_patterns": [{"role": role, "normalized_text": text, "pages": sorted(numbers)}
                                  for (role, text), numbers in sorted(repeated.items())]}


def detect_columns(lines: list[dict], left: float, right: float) -> tuple[float, list[dict], list[dict]] | None:
    width = right - left
    if len(lines) < 4 or width <= 0:
        return None
    center = (left + right) / 2
    best = None
    for step in range(41):
        cut = center + width * (step - 20) / 200
        lhs = [l for l in lines if (l["bbox"][0] + l["bbox"][2]) / 2 < cut]
        rhs = [l for l in lines if (l["bbox"][0] + l["bbox"][2]) / 2 >= cut]
        if len(lhs) < max(2, math.ceil(len(lines) * .2)) or len(rhs) < max(2, math.ceil(len(lines) * .2)):
            continue
        left_edge = percentile([l["bbox"][2] for l in lhs], .9)
        right_edge = percentile([l["bbox"][0] for l in rhs], .1)
        gap = right_edge - left_edge
        if gap < max(6.0, width * .012):
            continue
        if min(l["bbox"][0] for l in lhs) > left + width * .22:
            continue
        if max(l["bbox"][2] for l in rhs) < right - width * .22:
            continue
        ly0, ly1 = min(l["bbox"][1] for l in lhs), max(l["bbox"][3] for l in lhs)
        ry0, ry1 = min(l["bbox"][1] for l in rhs), max(l["bbox"][3] for l in rhs)
        overlap = max(0.0, min(ly1, ry1) - max(ly0, ry0))
        if overlap < min(ly1 - ly0, ry1 - ry0) * .15:
            continue
        score = gap + width * .03 * min(len(lhs), len(rhs)) / len(lines)
        if best is None or score > best[0]:
            best = (score, cut, lhs, rhs)
    if best is None:
        return None
    return best[1], best[2], best[3]


def order_page_lines(page: dict) -> list[dict]:
    lines = [l for l in page["lines"] if not l["excluded_from_body"]]
    if not lines:
        return []
    left, right = min(l["bbox"][0] for l in lines), max(l["bbox"][2] for l in lines)
    width = max(1.0, right - left)
    center = page.get("width", left + right) / 2

    def is_span(line: dict) -> bool:
        x0, _, x1, _ = line["bbox"]
        return x1 - x0 > width * .15 and x0 < center - width * .10 and x1 > center + width * .10

    bands, current = [], []
    for line in sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0])):
        if is_span(line):
            if current:
                bands.append(current)
                current = []
            bands.append([line])
        else:
            current.append(line)
    if current:
        bands.append(current)
    ordered = []
    for band in bands:
        band_left = min(l["bbox"][0] for l in band)
        band_right = max(l["bbox"][2] for l in band)
        columns = detect_columns(band, min(left, band_left), max(right, band_right))
        if columns:
            cut, lhs, rhs = columns
            for group, name in ((lhs, "left"), (rhs, "right")):
                for line in sorted(group, key=lambda l: (l["bbox"][1], l["bbox"][0])):
                    line["column"] = name
                    line["column_gutter_x"] = cut
                    ordered.append(line)
        else:
            for line in sorted(band, key=lambda l: (l["bbox"][1], l["bbox"][0])):
                line["column"] = "span" if is_span(line) else "single"
                ordered.append(line)
    for index, line in enumerate(ordered):
        line["reading_order"] = index
        line["id"] = f"p{page['page']:04d}-b{index:04d}"
    for line in page["lines"]:
        line.setdefault("column", "running_matter")
        line.setdefault("reading_order", None)
        line.setdefault("kind", line["role"])
        line.setdefault("block_id", None)
    return ordered


HEADING_RE = re.compile(r"^(?:([1-9]\d*(?:\.\d+)*)[.)]?\s+\S|(?:abstract|introduction|conclusions?|references|bibliography|acknowledg(?:e)?ments?|appendix|摘要|引言|结论|参考文献|附录)\s*$)", re.I)
CAPTION_RE = re.compile(r"^(figure|fig\.?|table|scheme|chart|图|表)\s*([A-Za-z]?\d+[A-Za-z0-9.-]*)?\s*[:.]?", re.I)
REF_RE = re.compile(r"^(?:\[(\d+)\]|(\d+)[.)])\s+")
FORMULA_NUMBER_RE = re.compile(r"[\[(]([A-Za-z]?\d+(?:[.-]\d+)*)[\])]\s*$")


def classify_line(line: dict, in_references: bool) -> tuple[str, int | None]:
    text = line["text"].strip()
    heading = HEADING_RE.match(text)
    if heading and (heading.group(1) or len(text) < 80):
        numbering = heading.group(1)
        return "heading", len(numbering.split(".")) if numbering else 1
    caption = CAPTION_RE.match(text)
    if caption:
        label = caption.group(1).casefold()
        return ("table_caption" if label.startswith("table") or label == "表" else "figure_caption"), None
    number = FORMULA_NUMBER_RE.search(text)
    math_symbols = re.search(r"[=≈≠≤≥±∑∏∫√∞α-ωΑ-Ω\U0001D538-\U0001D7FF]|\^{|\\(?:frac|sum|int|alpha|beta|gamma)\b", text)
    if number and math_symbols:
        return "formula_candidate", None
    if in_references and REF_RE.match(text):
        return "reference", None
    if line["bbox"][1] > 0 and re.match(r"^(?:[*†‡§]|\[\d+\])\s+", text):
        return "footnote_candidate", None
    return ("reference" if in_references else "body"), None


def make_blocks(page: dict, ordered: list[dict], starting_section: list[str], in_references: bool) -> tuple[list[dict], list[str], bool]:
    blocks, current = [], None
    section = list(starting_section)
    median_height = statistics.median([l["bbox"][3] - l["bbox"][1] for l in ordered]) if ordered else 10
    for line in ordered:
        kind, level = classify_line(line, in_references)
        line["kind"] = kind
        if kind == "heading":
            text = re.sub(r"^[1-9]\d*(?:\.\d+)*[.)]?\s+", "", line["text"]).strip()
            level = level or 1
            section = section[:level-1] + [text]
            in_references = bool(re.fullmatch(r"references|bibliography|参考文献", text, re.I))
            if current:
                blocks.append(current)
                current = None
        singleton = kind in {"heading", "formula_candidate"} or (kind == "reference" and bool(REF_RE.match(line["text"])))
        same = current and current["column"] == line["column"] and current["kind"] == kind and not singleton
        if same:
            gap = line["bbox"][1] - current["bbox"][3]
            same = gap <= max(12.0, median_height * 1.9)
        if not same:
            if current:
                blocks.append(current)
            current = {"id": f"p{page['page']:04d}-block{len(blocks):03d}", "page": page["page"],
                       "kind": kind, "level": level, "column": line["column"], "lines": [line],
                       "section_path": list(section), "bbox": list(line["bbox"])}
        else:
            current["lines"].append(line)
            current["bbox"] = union_boxes([current["bbox"], line["bbox"]])
        line["block_id"] = current["id"]
    if current:
        blocks.append(current)
    for block in blocks:
        block["line_ids"] = [l["id"] for l in block["lines"]]
        block["text"] = "\n".join(l["text"] for l in block["lines"])
        has_math = re.search(r"[=≈≠≤≥±∑∏∫√∞α-ωΑ-Ω\U0001D538-\U0001D7FF]|\^{|\\(?:frac|sum|int|alpha|beta|gamma)\b", block["text"])
        if block["kind"] == "body" and len(block["lines"]) > 1 and FORMULA_NUMBER_RE.search(block["text"]) and has_math:
            block["kind"] = "formula_candidate"
            for line in block["lines"]:
                line["kind"] = "formula_candidate"
        if block["kind"] == "formula_candidate":
            match = FORMULA_NUMBER_RE.search(block["text"])
            block["formula_number"] = match.group(1) if match else None
            block["raw_text_verbatim"] = block["text"]
            block["latex"] = None
            block["structure_status"] = "raw_text_only_not_semantic_latex"
        if block["kind"] == "reference":
            match = REF_RE.match(block["text"])
            block["reference_number"] = (match.group(1) or match.group(2)) if match else None
    return blocks, section, in_references


def word_gap_cells(line: dict, threshold: float) -> list[dict]:
    groups = []
    for word in line["words"]:
        if groups and word["bbox"][0] - groups[-1][-1]["bbox"][2] >= threshold:
            groups.append([word])
        elif groups:
            groups[-1].append(word)
        else:
            groups = [[word]]
    return [{"text": " ".join(w["text"] for w in group), "bbox": union_boxes([w["bbox"] for w in group]),
             "word_count": len(group)} for group in groups]


def is_tabular_line(line: dict, page_width: float) -> bool:
    if line["text"].count("|") >= 1:
        return True
    cells = word_gap_cells(line, max(12.0, page_width * .018))
    return len(line["words"]) >= 3 and len(cells) >= 2


def extract_tables(pages: list[dict], all_blocks: list[dict]) -> list[dict]:
    tables = []
    for page in pages:
        ordered = sorted((l for l in page["lines"] if l.get("reading_order") is not None),
                         key=lambda l: l["reading_order"])
        for index, line in enumerate(ordered):
            if line.get("kind") != "table_caption":
                continue
            following = []
            for candidate in ordered[index+1:index+21]:
                if candidate.get("kind") in {"heading", "table_caption", "figure_caption"}:
                    break
                following.append(candidate)
            tabular = [l for l in following if is_tabular_line(l, page["width"])]
            if len(tabular) < 2:
                tables.append({"id": f"table-{len(tables)+1:03d}", "caption_line_id": line["id"],
                               "page": page["page"], "status": "partial", "rows": [],
                               "uncertainty": "caption found, but at least two geometrically tabular rows were not detected"})
                continue
            selected = following[following.index(tabular[0]):following.index(tabular[-1])+1]
            rows = []
            for row_index, row_line in enumerate(selected):
                if "|" in row_line["text"]:
                    pieces = [p.strip() for p in row_line["text"].strip().strip("|").split("|")]
                    cells = [{"text": p, "bbox": None, "word_count": len(p.split())} for p in pieces]
                else:
                    cells = word_gap_cells(row_line, max(12.0, page["width"] * .018))
                rows.append({"row": row_index, "line_id": row_line["id"],
                             "cells": [{"column": i, "text": c["text"], "bbox": c["bbox"],
                                        "rowspan": None, "colspan": None} for i, c in enumerate(cells)]})
            tables.append({"id": f"table-{len(tables)+1:03d}", "caption": line["text"],
                           "caption_line_id": line["id"], "page": page["page"], "bbox": union_boxes([l["bbox"] for l in selected]),
                           "line_ids": [l["id"] for l in selected], "status": "partial", "rows": rows,
                           "merge_status": "unresolved", "header_levels": "unresolved",
                           "uncertainty": "geometry-based candidate; merged cells, multi-level headers and continuation across pages require visual verification"})
    return tables


def tool_version(executable: str, timeout: int = 15) -> str | None:
    if not shutil.which(executable):
        return None
    args = [executable, "-v"] if executable.startswith("pdf") else [executable, "--version"]
    try:
        proc = run(args, timeout)
        return (proc.stdout or proc.stderr).splitlines()[0].strip()
    except ParserError:
        return None


def ocr_empty_pages(pdf: Path, pages: list[dict], mode: str, language: str, dpi: int,
                    timeout: int, output: Path, warnings: list[str]) -> None:
    targets = [p for p in pages if mode == "always" or not p["lines"]]
    if not targets or mode == "never":
        return
    if not shutil.which("tesseract") or not shutil.which("pdftoppm"):
        warnings.append("ocr_unavailable: empty pages retained; install tesseract and pdftoppm to enable OCR")
        for page in targets:
            page["ocr_status"] = "unavailable"
        return
    render_dir = output / "ocr-work"
    render_dir.mkdir(parents=True, exist_ok=True)
    for page in targets:
        number = page["page"]
        page["ocr_attempted"] = True
        prefix = render_dir / f"page-{number:04d}"
        proc = run(["pdftoppm", "-f", str(number), "-l", str(number), "-singlefile", "-r", str(dpi),
                    "-png", str(pdf), str(prefix)], timeout)
        image = prefix.with_suffix(".png")
        if proc.returncode or not image.exists():
            page["ocr_status"] = "failed"
            warnings.append(f"page {number}: OCR rendering failed: {proc.stderr.strip()[:300]}")
            continue
        proc = run(["tesseract", str(image), "stdout", "-l", language, "--psm", "3", "tsv"], timeout)
        if proc.returncode:
            page["ocr_status"] = "failed"
            warnings.append(f"page {number}: tesseract failed: {proc.stderr.strip()[:300]}")
            continue
        groups = {}
        reader = csv.DictReader(proc.stdout.splitlines(), delimiter="\t")
        for row in reader:
            try:
                if int(row["level"]) != 5 or not row.get("text", "").strip():
                    continue
                key = (row["block_num"], row["par_num"], row["line_num"])
                left, top = int(row["left"]), int(row["top"])
                width, height = int(row["width"]), int(row["height"])
                conf = float(row["conf"])
            except (KeyError, ValueError, TypeError):
                continue
            word = {"text": row["text"], "bbox": [left * 72 / dpi, top * 72 / dpi,
                                                    (left + width) * 72 / dpi, (top + height) * 72 / dpi]}
            groups.setdefault(key, []).append((word, conf))
        lines = []
        for group in groups.values():
            words, confidences = zip(*group)
            ordered_words = sorted(words, key=lambda w: w["bbox"][0])
            lines.append({"id": f"p{number:04d}-s{len(lines)+1:04d}",
                          "text": " ".join(w["text"] for w in ordered_words), "bbox": union_boxes([w["bbox"] for w in ordered_words]),
                          "words": ordered_words, "source_order": len(lines), "role": "body",
                          "excluded_from_body": False, "extraction_method": "ocr",
                          "confidence": round(sum(confidences) / len(confidences), 3)})
        if mode == "always" and page["lines"]:
            page["native_lines_preserved"] = page["lines"]
        page["lines"] = sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0]))
        page["extraction_method"] = "ocr"
        page["ocr_status"] = "success" if lines else "empty"
        if not lines:
            warnings.append(f"page {number}: OCR returned no words")
        try:
            image.unlink()
        except OSError:
            pass
    try:
        render_dir.rmdir()
    except OSError:
        pass


def write_markdown(path: Path, document: dict) -> None:
    lines = ["# Structured PDF extraction", "", "> Generated deterministically. Comments preserve evidence anchors; text is not a scientific summary.", ""]
    for page in document["pages"]:
        lines += [f"## Page {page['page']}", ""]
        running = [l for l in page["lines"] if l["excluded_from_body"]]
        for line in running:
            lines += [f"<!-- {line['id']} {line['role']} bbox={line['bbox']} -->", line["text"], ""]
        for block in page["blocks"]:
            lines += [f"<!-- {block['id']} kind={block['kind']} page={page['page']} bbox={block['bbox']} lines={','.join(block['line_ids'])} -->",
                      block["text"], ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def parse(pdf: Path, output: Path, args: argparse.Namespace) -> dict:
    if not pdf.is_file():
        raise ParserError(f"input PDF does not exist or is not a file: {pdf}", 2)
    if not shutil.which("pdfinfo") or not shutil.which("pdftotext"):
        raise ParserError("Poppler pdfinfo and pdftotext are required", 3)
    output.mkdir(parents=True, exist_ok=True)
    info_proc = run(["pdfinfo", str(pdf)], args.timeout)
    if info_proc.returncode:
        raise ParserError("pdfinfo failed (corrupt or password-protected input is possible): " + info_proc.stderr.strip()[:1000], 4)
    info = parse_pdfinfo(info_proc.stdout)
    pages, raw_xhtml = native_lines(pdf, args.timeout)
    if info.get("Pages") and len(pages) != info["Pages"]:
        raise ParserError(f"page count mismatch: pdfinfo={info['Pages']} bbox={len(pages)}", 5)
    warnings = []
    ocr_empty_pages(pdf, pages, args.ocr, args.language, args.dpi, args.timeout, output, warnings)
    footer_rule = mark_running_matter(pages)
    section, in_references = [], False
    all_blocks = []
    for page in pages:
        ordered = order_page_lines(page)
        page["blocks"], section, in_references = make_blocks(page, ordered, section, in_references)
        all_blocks.extend(page["blocks"])
        if not page["lines"]:
            warnings.append(f"page {page['page']}: no text extracted")
    tables = extract_tables(pages, all_blocks)
    front_matter = []
    if pages:
        for block in pages[0]["blocks"]:
            if block["kind"] == "heading" and front_matter:
                break
            if block["kind"] == "heading" and re.fullmatch(r"abstract|references|bibliography|摘要|参考文献", block["text"], re.I):
                break
            front_matter.append({"block_id": block["id"], "page": 1, "bbox": block["bbox"],
                                 "text": block["text"],
                                 "candidate_role": "title_candidate" if not front_matter else "authors_affiliations_or_other_front_matter"})
            if len(front_matter) >= 12:
                break
    abstract_blocks = [{"block_id": b["id"], "page": b["page"], "bbox": b["bbox"], "text": b["text"]}
                       for b in all_blocks if b["kind"] != "heading" and b.get("section_path") and
                       re.fullmatch(r"abstract|摘要", b["section_path"][-1], re.I)]
    formulas = [{"block_id": b["id"], "page": b["page"], "bbox": b["bbox"],
                 "raw_text": b["text"], "formula_number": b.get("formula_number"),
                 "latex": None, "structure_status": b["structure_status"]}
                for b in all_blocks if b["kind"] == "formula_candidate"]
    references = [{"block_id": b["id"], "page": b["page"], "bbox": b["bbox"],
                   "reference_number": b.get("reference_number"), "text": b["text"]}
                  for b in all_blocks if b["kind"] == "reference"]
    for page in pages:
        bad = [l["id"] for l in page["lines"] if "\ufffd" in l["text"] or "\x00" in l["text"]]
        if bad:
            warnings.append(f"page {page['page']}: replacement/null characters in lines {','.join(bad[:10])}")
    status = "partial" if any("no text" in w or "ocr_" in w or "failed" in w for w in warnings) else "success"
    document = {"schema_version": "1.0", "status": status, "parser_version": PARSER_VERSION,
                "source_sha256": sha256(pdf), "pdfinfo": info, "running_matter_rule": footer_rule,
                "pages": pages, "front_matter_candidates": front_matter, "abstract_blocks": abstract_blocks,
                "tables": tables, "formulas": formulas, "references": references,
                "uncertainty": warnings + ["front matter roles and abstract membership are heuristic candidates, not verified bibliographic metadata",
                                              "formula candidates preserve extracted text only; no LaTeX or scientific interpretation is asserted",
                                              "table candidates do not assert merged cells or multi-level headers"],
                "statistics": {"pages": len(pages), "lines": sum(len(p["lines"]) for p in pages),
                               "body_lines": sum(sum(l.get("reading_order") is not None for l in p["lines"]) for p in pages),
                               "running_matter_lines": footer_rule["marked_lines"], "blocks": len(all_blocks),
                               "native_text_pages": sum(any(l["extraction_method"] == "native_text" for l in p["lines"]) for p in pages),
                               "ocr_pages": sum(p["extraction_method"] == "ocr" and bool(p["lines"]) for p in pages),
                               "empty_pages": sum(not p["lines"] for p in pages), "front_matter_candidates": len(front_matter),
                               "abstract_blocks": len(abstract_blocks), "tables": len(tables),
                               "formula_candidates": len(formulas), "references": len(references)}}
    (output / "document.json").write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (output / "blocks.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for block in all_blocks:
            serializable = {k: v for k, v in block.items() if k != "lines"}
            handle.write(json.dumps(serializable, ensure_ascii=False) + "\n")
    (output / "tables.json").write_text(json.dumps(tables, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown(output / "document.md", document)
    if args.keep_bbox_xhtml:
        (output / "bbox.xhtml").write_text(raw_xhtml, encoding="utf-8")
    return document


def render_pages(pdf: Path, output: Path, specification: str, timeout: int) -> list[str]:
    if not specification:
        return []
    if not shutil.which("pdftoppm"):
        raise ParserError("--render-pages requires pdftoppm", 3)
    pages = [1] if specification == "first" else sorted({int(x) for x in specification.split(",") if x.strip()})
    rendered = []
    target = output / "previews"
    target.mkdir(exist_ok=True)
    for number in pages:
        if number < 1:
            raise ParserError("render page numbers must be positive", 2)
        prefix = target / f"page-{number:04d}"
        proc = run(["pdftoppm", "-f", str(number), "-l", str(number), "-singlefile", "-r", "144",
                    "-png", str(pdf), str(prefix)], timeout)
        if proc.returncode or not prefix.with_suffix(".png").is_file():
            raise ParserError(f"failed to render page {number}: {proc.stderr.strip()[:300]}", 5)
        rendered.append(str(prefix.with_suffix(".png").relative_to(output)))
    return rendered


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--ocr", choices=("auto", "always", "never"), default="auto")
    ap.add_argument("--language", default="eng", help="Tesseract language list, for example eng or chi_sim+eng")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--timeout", type=int, default=120, help="timeout in seconds for each external command")
    ap.add_argument("--render-pages", default="", help="'first' or comma-separated 1-based pages")
    ap.add_argument("--keep-bbox-xhtml", action="store_true")
    args = ap.parse_args(argv)
    if args.dpi < 72 or args.dpi > 600 or args.timeout < 1:
        ap.error("dpi must be 72..600 and timeout must be positive")
    try:
        document = parse(args.pdf.resolve(), args.output.resolve(), args)
        rendered = render_pages(args.pdf.resolve(), args.output.resolve(), args.render_pages, args.timeout)
        manifest = {"schema_version": "1.0", "parser_version": PARSER_VERSION,
                    "source_file": args.pdf.name, "source_sha256": document["source_sha256"],
                    "status": document["status"], "statistics": document["statistics"],
                    "tools": {name: tool_version(name) for name in ("pdfinfo", "pdftotext", "pdftoppm", "tesseract")},
                    "previews": rendered, "uncertainty": document["uncertainty"]}
        (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": document["status"], "output": str(args.output),
                          "statistics": document["statistics"]}, ensure_ascii=False))
        return 0
    except ParserError as exc:
        try:
            args.output.mkdir(parents=True, exist_ok=True)
            (args.output / "failure.json").write_text(json.dumps({"status": "failed", "error": str(exc),
                                                                  "exit_code": exc.code}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.code
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 6


if __name__ == "__main__":
    raise SystemExit(main())
