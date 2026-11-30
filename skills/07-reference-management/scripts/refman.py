#!/usr/bin/env python3
"""Deterministic reference parsing, candidate matching, citation rewriting and audits.

Semantic support and duplicate merge/reject decisions are deliberately external JSON
inputs. No network access occurs unless verify_online=True is explicitly requested.
"""
from __future__ import annotations

import argparse
import copy
import difflib
import hashlib
import json
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from xml.etree import ElementTree as ET

VERSION = "1.0.0"
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.I)
CITE_RE = re.compile(r"(?:<sup>\s*)?[\[［](\d+(?:\s*[-–,，;；]\s*\d+)*)[\]］](?:\s*</sup>)?", re.I)
KEY_CITE_RE = re.compile(r"\[@([A-Za-z0-9_:.+\-/]+)\]")
REF_HEAD_RE = re.compile(r"^\s*(#{1,6}\s*)?(references|bibliography|参考文献|文献目录)\s*[:：]?\s*$", re.I)
REF_ITEM_RE = re.compile(r"^\s*(?:\[(\d+)\]|(\d+)[.、)])\s*(.*)$")
LIB_SUFFIXES = {".bib", ".ris", ".enw", ".json"}
DOC_SUFFIXES = {".md", ".txt", ".docx"}


class InputError(Exception):
    pass


def norm(text: Any) -> str:
    text = re.sub(r"[{}\\]", "", str(text or ""))
    text = re.sub(r"(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)", "", text, flags=re.I)
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower()).strip()


def clean_doi(value: Any) -> str:
    value = str(value or "").strip().rstrip(".;,，；")
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)", "", value, flags=re.I)
    return value.strip()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_utf8(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError(f"Not valid UTF-8: {path.name}: {exc}") from exc
    if "\x00" in text:
        raise InputError(f"NUL/binary content in text input: {path.name}")
    return text


def split_top_level(text: str, delimiter: str = ",") -> list[str]:
    result, start, depth, quote = [], 0, 0, False
    for i, char in enumerate(text):
        if char == '"' and (i == 0 or text[i - 1] != "\\"):
            quote = not quote
        if not quote:
            if char == "{": depth += 1
            elif char == "}": depth -= 1
            elif char == delimiter and depth == 0:
                result.append(text[start:i]); start = i + 1
    result.append(text[start:])
    return result


def parse_bibtex(text: str, source: str) -> tuple[list[dict[str, Any]], list[str]]:
    entries, diagnostics = [], []
    pos, count = 0, 0
    while True:
        at = text.find("@", pos)
        if at < 0: break
        match = re.match(r"@\s*([A-Za-z]+)\s*([({])", text[at:])
        if not match:
            diagnostics.append(f"Unparsed @ near character {at} in {source}")
            pos = at + 1; continue
        kind, opener = match.groups(); closer = "}" if opener == "{" else ")"
        cursor = at + match.end(); depth = 1; quote = False
        while cursor < len(text) and depth:
            char = text[cursor]
            if char == '"' and text[cursor - 1:cursor] != "\\": quote = not quote
            if not quote:
                if char == opener: depth += 1
                elif char == closer: depth -= 1
            cursor += 1
        if depth:
            diagnostics.append(f"Unclosed BibTeX entry near character {at} in {source}")
            break
        body = text[at + match.end():cursor - 1]
        pos = cursor
        if kind.lower() in {"comment", "preamble", "string"}: continue
        parts = split_top_level(body)
        if not parts or not parts[0].strip():
            diagnostics.append(f"Missing citation key in {source}"); continue
        key = parts[0].strip(); fields: dict[str, str] = {}
        for part in parts[1:]:
            if not part.strip(): continue
            if "=" not in part:
                diagnostics.append(f"Field without '=' in {key}: {part[:40]}"); continue
            name, value = part.split("=", 1); value = value.strip()
            if len(value) >= 2 and ((value[0] == "{" and value[-1] == "}") or (value[0] == '"' and value[-1] == '"')):
                value = value[1:-1]
            fields[name.strip().lower()] = value.strip()
        count += 1
        entries.append(make_entry(key, kind.lower(), fields, source, count))
    if not entries and text.strip(): diagnostics.append(f"No valid BibTeX entries in {source}")
    return entries, diagnostics


RIS_MAP = {"TI":"title", "T1":"title", "BT":"title", "AU":"author", "A1":"author", "PY":"year", "Y1":"year", "JO":"journal", "JF":"journal", "T2":"journal", "VL":"volume", "IS":"number", "SP":"pages_start", "EP":"pages_end", "DO":"doi", "UR":"url", "AB":"abstract", "SN":"issn", "PB":"publisher", "CY":"address", "ET":"edition", "N1":"note", "KW":"keywords", "M3":"type_extra"}
RIS_TYPES = {"JOUR":"article", "ART":"article", "BOOK":"book", "CHAP":"incollection", "CONF":"inproceedings", "CPAPER":"inproceedings", "THES":"phdthesis", "RPRT":"techreport", "ELEC":"misc", "UNPB":"unpublished"}


def parse_ris(text: str, source: str) -> tuple[list[dict[str, Any]], list[str]]:
    entries, diagnostics = [], []
    records: list[list[tuple[str, str]]] = []; current: list[tuple[str, str]] = []; last_tag = ""
    for number, line in enumerate(text.splitlines(), 1):
        m = re.match(r"^([A-Z][A-Z0-9])  ?- ?(.*)$", line)
        if not m:
            if line.strip() and current and last_tag:
                tag, old = current[-1]; current[-1] = (tag, old + " " + line.strip())
            elif line.strip(): diagnostics.append(f"Unparsed RIS line {number} in {source}")
            continue
        tag, value = m.groups(); last_tag = tag
        if tag == "TY":
            if current: diagnostics.append(f"RIS record missing ER before line {number} in {source}"); records.append(current)
            current = [(tag, value)]
        elif tag == "ER":
            if current: records.append(current); current = []
        elif current: current.append((tag, value))
        else: diagnostics.append(f"RIS field before TY at line {number} in {source}")
    if current: records.append(current); diagnostics.append(f"Final RIS record missing ER in {source}")
    for index, record in enumerate(records, 1):
        fields: dict[str, Any] = {}; entry_type = "misc"
        for tag, value in record:
            if tag == "TY": entry_type = RIS_TYPES.get(value.upper(), "misc"); continue
            key = RIS_MAP.get(tag)
            if not key: continue
            if key in {"author", "keywords"}: fields.setdefault(key, []).append(value)
            elif key in fields: fields[key] = str(fields[key]) + "; " + value
            else: fields[key] = value
        if fields.get("pages_start"):
            fields["pages"] = fields.pop("pages_start") + ("--" + fields.pop("pages_end", "") if fields.get("pages_end") else "")
            fields.pop("pages_end", None)
        fields["year"] = str(fields.get("year", ""))[:4]
        if fields.get("author"): fields["author"] = " and ".join(fields["author"])
        if fields.get("keywords"): fields["keywords"] = ", ".join(fields["keywords"])
        key = "ris_" + hashlib.sha1((source + str(index) + str(fields.get("title", ""))).encode()).hexdigest()[:12]
        entries.append(make_entry(key, entry_type, fields, source, index))
    if not entries and text.strip(): diagnostics.append(f"No valid RIS records in {source}")
    return entries, diagnostics


def parse_endnote(text: str, source: str) -> tuple[list[dict[str, Any]], list[str]]:
    # EndNote tagged import uses %0/%A/%T etc.; conversion to RIS keeps one parser.
    mapping = {"%0":"TY", "%A":"AU", "%T":"TI", "%D":"PY", "%J":"JO", "%V":"VL", "%N":"IS", "%P":"SP", "%R":"DO", "%U":"UR", "%X":"AB", "%I":"PB", "%B":"T2"}
    type_map = {"Journal Article":"JOUR", "Book":"BOOK", "Conference Paper":"CPAPER", "Conference Proceedings":"CONF", "Thesis":"THES", "Report":"RPRT"}
    lines, diagnostics = [], []
    for line in text.splitlines():
        m = re.match(r"^(%[A-Z0-9])\s?(.*)$", line)
        if not m:
            if line.strip(): lines.append(line)
            continue
        tag, value = m.groups()
        if tag not in mapping: continue
        ris = mapping[tag]
        if tag == "%0": value = type_map.get(value, "GEN")
        if tag == "%P" and "-" in value:
            first, last = value.split("-", 1); lines.extend([f"SP  - {first.strip()}", f"EP  - {last.strip()}"]); continue
        lines.append(f"{ris}  - {value}")
        if tag == "%0": lines.append("ER  - ")
    # The simple conversion above closes a record only at the next TY; rebuild cleanly.
    fixed, has_record = [], False
    for line in lines:
        if line.startswith("TY  - "):
            if has_record: fixed.append("ER  - ")
            has_record = True
        if line == "ER  - ": continue
        fixed.append(line)
    if has_record: fixed.append("ER  - ")
    return parse_ris("\n".join(fixed), source)


def parse_csl_json(text: str, source: str) -> tuple[list[dict[str, Any]], list[str]]:
    try: data = json.loads(text)
    except json.JSONDecodeError as exc: raise InputError(f"Invalid CSL JSON {source}: {exc}") from exc
    if isinstance(data, dict): data = data.get("items", data.get("references", [data]))
    if not isinstance(data, list): raise InputError(f"CSL JSON must be a list or contain items: {source}")
    entries, diagnostics = [], []
    type_map = {"article-journal":"article", "paper-conference":"inproceedings", "book":"book", "chapter":"incollection", "thesis":"phdthesis", "report":"techreport", "posted-content":"unpublished"}
    for index, item in enumerate(data, 1):
        if not isinstance(item, dict): diagnostics.append(f"Non-object CSL item {index} in {source}"); continue
        fields: dict[str, Any] = {}
        for old, new in [("title","title"),("DOI","doi"),("URL","url"),("container-title","journal"),("volume","volume"),("issue","number"),("page","pages"),("publisher","publisher"),("abstract","abstract")]:
            if item.get(old) is not None: fields[new] = item[old]
        issued = item.get("issued", {}).get("date-parts", []) if isinstance(item.get("issued"), dict) else []
        if issued and issued[0]: fields["year"] = str(issued[0][0])
        authors = []
        for author in item.get("author", []) if isinstance(item.get("author"), list) else []:
            if isinstance(author, dict): authors.append(author.get("literal") or " ".join(str(author.get(k, "")) for k in ("family", "given")).strip())
            else: authors.append(str(author))
        if authors: fields["author"] = " and ".join(a for a in authors if a)
        key = str(item.get("id") or f"csl_{index}")
        entries.append(make_entry(key, type_map.get(item.get("type"), "misc"), fields, source, index))
    return entries, diagnostics


def make_entry(key: str, entry_type: str, fields: dict[str, Any], source: str, index: int) -> dict[str, Any]:
    fields = {str(k).lower(): str(v).strip() for k, v in fields.items() if str(v).strip()}
    if "doi" in fields: fields["doi"] = clean_doi(fields["doi"])
    return {"id": key, "entry_type": entry_type, "fields": fields, "source": source, "source_index": index}


def parse_library(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    suffix = path.suffix.lower(); text = read_utf8(path)
    if suffix == ".bib": return parse_bibtex(text, path.name)
    if suffix == ".ris": return parse_ris(text, path.name)
    if suffix == ".enw": return parse_endnote(text, path.name)
    if suffix == ".json": return parse_csl_json(text, path.name)
    raise InputError(f"Unsupported library format: {path.name}")


@dataclass
class Document:
    path: Path
    kind: str
    text: str = ""
    xml: Any = None
    paragraphs: list[Any] = field(default_factory=list)
    blocks: list[dict[str, Any]] = field(default_factory=list)
    ref_start: int | None = None
    ref_end: int | None = None

    @classmethod
    def load(cls, path: Path) -> "Document":
        if path.suffix.lower() in {".md", ".txt"}:
            doc = cls(path, "text", text=read_utf8(path))
            doc.blocks = [{"id":f"B{i:04d}", "text":line, "line":i} for i, line in enumerate(doc.text.splitlines(), 1)]
        elif path.suffix.lower() == ".docx":
            doc = cls(path, "docx")
            try:
                with zipfile.ZipFile(path) as z: raw = z.read("word/document.xml")
                doc.xml = ET.fromstring(raw)
            except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc: raise InputError(f"Invalid DOCX {path.name}: {exc}") from exc
            ns = {"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            doc.paragraphs = doc.xml.findall(".//w:p", ns)
            for i, p in enumerate(doc.paragraphs, 1):
                text = "".join(t.text or "" for t in p.findall(".//w:t", ns))
                doc.blocks.append({"id":f"B{i:04d}", "text":text, "paragraph":i})
        else: raise InputError(f"Unsupported manuscript format: {path.name}")
        doc.find_references(); return doc

    def find_references(self) -> None:
        for i, block in enumerate(self.blocks):
            if REF_HEAD_RE.match(block["text"]):
                self.ref_start = i; self.ref_end = len(self.blocks)
                heading = re.match(r"^\s*(#{1,6})", block["text"]); level = len(heading.group(1)) if heading else 0
                for j in range(i + 1, len(self.blocks)):
                    text = self.blocks[j]["text"]
                    if level and re.match(r"^#{1,%d}(?!#)\s+" % level, text): self.ref_end = j; break
                    if not level and re.match(r"^(?:#{1,6}\s+|[一二三四五六七八九十]+[、.]|附录\s*[A-Z]?[:：])", text) and not REF_ITEM_RE.match(text): self.ref_end = j; break
                break

    def reference_items(self) -> list[dict[str, Any]]:
        if self.ref_start is None: return []
        items = []
        for block in self.blocks[self.ref_start + 1:self.ref_end]:
            m = REF_ITEM_RE.match(block["text"])
            if m: items.append({"number":int(m.group(1) or m.group(2)), "text":m.group(3), "block_id":block["id"]})
        return items

    def body_indices(self) -> list[int]:
        excluded = set(range(self.ref_start, self.ref_end if self.ref_end is not None else len(self.blocks))) if self.ref_start is not None else set()
        return [i for i in range(len(self.blocks)) if i not in excluded]


def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in re.finditer(r"[。！？!?](?:[”’」』】])?|(?<=[A-Za-z0-9)\]])\.(?:\s|$)", text):
        end = m.end()
        # Include numeric markers placed after sentence punctuation in the same claim.
        while True:
            citation = CITE_RE.match(text, end)
            if not citation: break
            end = citation.end()
            while end < len(text) and text[end] in " \t": end += 1
        if text[start:end].strip(): spans.append((start, end))
        start = end
        while start < len(text) and text[start].isspace(): start += 1
    if text[start:].strip(): spans.append((start, len(text)))
    return spans


def build_claims(doc: Document) -> list[dict[str, Any]]:
    claims = []
    for bi in doc.body_indices():
        block = doc.blocks[bi]
        if not block["text"].strip() or block["text"].lstrip().startswith("#"): continue
        for si, (start, end) in enumerate(sentence_spans(block["text"]), 1):
            claims.append({"id":f"C{len(claims)+1:04d}", "block_id":block["id"], "sentence_index":si, "start":start, "end":end, "text":block["text"][start:end].strip(), "existing_citations":[m.group(0) for m in CITE_RE.finditer(block["text"], start, end)]})
    return claims


def first_author(fields: dict[str, str]) -> str:
    authors = re.split(r"\s+and\s+|;", fields.get("author", ""), flags=re.I)
    return norm(authors[0]) if authors else ""


def author_tokens(fields: dict[str, str]) -> set[str]:
    return {norm(a) for a in re.split(r"\s+and\s+|;", fields.get("author", ""), flags=re.I) if norm(a)}


def arxiv_id(fields: dict[str, str]) -> str:
    if fields.get("eprint") and norm(fields.get("archiveprefix")) == "arxiv":
        return fields["eprint"].strip().lower().removesuffix(".pdf")
    value = " ".join(fields.get(k, "") for k in ("eprint", "archiveprefix", "journal", "url", "note"))
    m = re.search(r"(?:arxiv\s*:?\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5}|[a-z-]+/\d{7})", value, re.I)
    return m.group(1).lower().removesuffix(".pdf") if m else ""


def dedup_candidates(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates = []
    for i, left in enumerate(entries):
        for right in entries[i + 1:]:
            lf, rf = left["fields"], right["fields"]
            ld, rd = clean_doi(lf.get("doi")).lower(), clean_doi(rf.get("doi")).lower()
            la, ra = arxiv_id(lf), arxiv_id(rf)
            lt, rt = norm(lf.get("title")), norm(rf.get("title"))
            similarity = difflib.SequenceMatcher(None, lt, rt).ratio() if lt and rt else 0.0
            authors_l, authors_r = author_tokens(lf), author_tokens(rf)
            overlap = len(authors_l & authors_r) / max(1, min(len(authors_l), len(authors_r))) if authors_l and authors_r else 0.0
            signals, conflicts = [], []
            if ld and ld == rd: signals.append("exact_normalized_doi")
            if la and la == ra: signals.append("exact_arxiv_id")
            if lt and lt == rt: signals.append("exact_normalized_title")
            elif similarity >= .8: signals.append(f"title_similarity_{similarity:.3f}")
            if overlap: signals.append(f"author_overlap_{overlap:.3f}")
            if lf.get("year") and rf.get("year"):
                if lf["year"] == rf["year"]: signals.append("same_year")
                else: conflicts.append(f"year_differs:{lf['year']}vs{rf['year']}")
            if ld and rd and ld != rd: conflicts.append("different_doi")
            if lf.get("volume") and rf.get("volume") and lf["volume"] != rf["volume"]: conflicts.append("different_volume")
            if lf.get("pages") and rf.get("pages") and norm(lf["pages"]) != norm(rf["pages"]): conflicts.append("different_pages")
            likely_version = (left["entry_type"] in {"unpublished", "misc"} or right["entry_type"] in {"unpublished", "misc"}) and similarity >= .8
            same_author_year = first_author(lf) and first_author(lf) == first_author(rf) and lf.get("year") == rf.get("year")
            if not (("exact_normalized_doi" in signals) or ("exact_arxiv_id" in signals) or (similarity >= .8 and (overlap or same_author_year)) or (similarity >= .65 and same_author_year)):
                continue
            recommendation = "likely_same" if {"exact_normalized_doi", "exact_arxiv_id"} & set(signals) else ("review_version" if likely_version else "review_possible_duplicate")
            candidates.append({"id":f"D{len(candidates)+1:04d}", "left":left["id"], "right":right["id"], "recommendation":recommendation, "signals":signals, "conflicts":conflicts, "title_similarity":round(similarity, 4), "decision_required":True, "note":"Candidate only; related conference/journal versions are not automatically identical."})
    return candidates


def citation_candidates(claims: list[dict[str, Any]], entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # Lexical retrieval only. These are deliberately not semantic support decisions.
    result = []
    for claim in claims:
        claim_tokens = set(re.findall(r"[a-zA-Z]{4,}|[\u4e00-\u9fff]{2,}", claim["text"].lower()))
        scored = []
        for entry in entries:
            f = entry["fields"]; target = (f.get("title", "") + " " + f.get("abstract", "")).lower()
            tokens = set(re.findall(r"[a-zA-Z]{4,}|[\u4e00-\u9fff]{2,}", target))
            overlap = sorted(claim_tokens & tokens)
            if overlap: scored.append((len(overlap), entry["id"], overlap[:12]))
        if scored:
            result.append({"claim_id":claim["id"], "candidates":[{"entry_id":eid, "lexical_overlap":n, "terms":terms, "semantic_support":"unverified"} for n, eid, terms in sorted(scored, reverse=True)[:5]]})
    return result


def discover(input_dir: Path) -> tuple[dict[str, Any], str, Path, list[Path]]:
    case_path = input_dir / "case.json"
    if not case_path.is_file(): raise InputError(f"Missing {case_path}")
    try: case = json.loads(read_utf8(case_path))
    except json.JSONDecodeError as exc: raise InputError(f"Invalid case.json: {exc}") from exc
    if not isinstance(case, dict): raise InputError("case.json must contain an object")
    task_path = input_dir / "task.md"; task = read_utf8(task_path) if task_path.is_file() else ""
    paths: list[Path] = []
    def add_path(value: Any, role: str = "") -> None:
        if isinstance(value, dict):
            role = str(value.get("role", value.get("type", role)))
            value = value.get("path", value.get("file", value.get("name")))
        if not isinstance(value, str): return
        p = Path(value); p = p if p.is_absolute() else input_dir / p
        if p.is_file():
            item = (p, role); paths.append(item)  # type: ignore
    for key in ("manuscript", "library", "materials", "files", "artifacts"):
        value = case.get(key)
        if isinstance(value, list):
            for item in value: add_path(item, key)
        elif isinstance(value, dict) and key == "materials":
            for k, item in value.items(): add_path(item, k)
        else: add_path(value, key)
    materials = input_dir / "materials"
    if materials.is_dir():
        for p in sorted(materials.rglob("*")):
            if p.is_file(): paths.append((p, "material"))  # type: ignore
    unique, seen = [], set()
    for p, role in paths:  # type: ignore
        rp = p.resolve()
        if rp not in seen: unique.append((rp, role)); seen.add(rp)
    manuscripts = [p for p, role in unique if p.suffix.lower() in DOC_SUFFIXES and ("manuscript" in role.lower() or p.name.lower() not in {"task.md"})]
    libraries = [p for p, role in unique if p.suffix.lower() in LIB_SUFFIXES and p.name != "case.json"]
    # Explicit role/path keys take precedence over broad material discovery.
    explicit_docs = [p for p, role in unique if p.suffix.lower() in DOC_SUFFIXES and "manuscript" in role.lower()]
    if explicit_docs: manuscripts = explicit_docs
    if len(manuscripts) != 1: raise InputError(f"Expected exactly one manuscript (.md/.txt/.docx), found {[p.name for p in manuscripts]}")
    if not libraries: raise InputError("No .bib/.ris/.enw/CSL .json library found")
    return case, task, manuscripts[0], libraries


def base_inspection(case: dict[str, Any], task: str, manuscript: Path, libraries: list[Path]) -> dict[str, Any]:
    doc = Document.load(manuscript)
    entries, diagnostics = [], []
    for path in libraries:
        parsed, issues = parse_library(path)
        if not parsed: raise InputError(f"Library contains no valid records: {path.name}; " + "; ".join(issues))
        entries.extend(parsed); diagnostics.extend(issues)
    ids = [e["id"] for e in entries]
    duplicates = sorted({x for x in ids if ids.count(x) > 1})
    if duplicates: raise InputError(f"Duplicate citation keys across library files: {duplicates}")
    claims = build_claims(doc)
    refs = doc.reference_items()
    ref_number_map, unresolved_refs = {}, []
    for ref in refs:
        matched = None; text_norm = norm(ref["text"]); raw = ref["text"]
        doi_match = re.search(r"10\.\d{4,9}/[^\s.]+(?:\.[^\s.]+)*", raw, re.I)
        ref_doi = clean_doi(doi_match.group(0)) if doi_match else ""
        ref_arxiv = arxiv_id({"note":raw})
        if ref_doi:
            matches = [e["id"] for e in entries if clean_doi(e["fields"].get("doi")).lower() == ref_doi.lower()]
            if len(matches) == 1: matched = matches[0]
        if not matched and ref_arxiv:
            matches = [e["id"] for e in entries if arxiv_id(e["fields"]) == ref_arxiv]
            if len(matches) == 1: matched = matches[0]
        if not matched:
            key_matches = [e["id"] for e in entries if re.search(r"(?<![A-Za-z0-9_])" + re.escape(e["id"]) + r"(?![A-Za-z0-9_])", raw)]
            if len(key_matches) == 1: matched = key_matches[0]
        if not matched:
            title_matches = [(len(norm(e["fields"].get("title"))), e["id"]) for e in entries if norm(e["fields"].get("title")) and norm(e["fields"].get("title")) in text_norm]
            if title_matches:
                longest = max(title_matches)[0]; best = [eid for length, eid in title_matches if length == longest]
                if len(best) == 1: matched = best[0]
                elif 1 <= ref["number"] <= len(entries) and entries[ref["number"] - 1]["id"] in best:
                    matched = entries[ref["number"] - 1]["id"]
                    diagnostics.append(f"Reference [{ref['number']}] disambiguated equal titles by library order")
        if not matched and 1 <= ref["number"] <= len(entries):
            matched = entries[ref["number"] - 1]["id"]
            diagnostics.append(f"Reference [{ref['number']}] matched by library order; verify title mapping")
        if matched: ref_number_map[str(ref["number"])] = matched
        else: unresolved_refs.append(ref["number"])
    sources = [{"path":str(manuscript), "role":"manuscript", "sha256":sha256(manuscript)}] + [{"path":str(p), "role":"library", "sha256":sha256(p)} for p in libraries]
    return {"schema_version":"1.0", "case_id":case.get("case_id"), "task":task, "manuscript":{"name":manuscript.name, "kind":doc.kind, "blocks":doc.blocks, "reference_items":refs}, "entries":entries, "claims":claims, "citation_candidates":citation_candidates(claims, entries), "dedup_candidates":dedup_candidates(entries), "reference_number_map":ref_number_map, "diagnostics":diagnostics + ([f"Unresolved reference numbers: {unresolved_refs}"] if unresolved_refs else []), "sources":sources, "input_fingerprint":hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()}


def inspect_case(input_dir: Path, work: Path) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    case, task, manuscript, libraries = discover(input_dir)
    inspection = base_inspection(case, task, manuscript, libraries)
    (work / "inspection.json").write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")
    return inspection


def load_decisions(path: Path, inspection: dict[str, Any]) -> dict[str, Any]:
    if not path.is_file(): return {}
    try: decisions = json.loads(read_utf8(path))
    except json.JSONDecodeError as exc: raise InputError(f"Invalid decisions.json: {exc}") from exc
    if not isinstance(decisions, dict): raise InputError("decisions.json must be an object")
    allowed = {"citation_insertions", "citation_deletions", "block_moves", "dedup_decisions", "options"}
    unknown = sorted(set(decisions) - allowed)
    if unknown: raise InputError(f"Unknown decision fields: {unknown}")
    return decisions


def expand_numbers(content: str) -> list[int]:
    nums = []
    for part in re.split(r"[,，;；]", content):
        part = part.strip()
        m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", part)
        if m:
            a, b = map(int, m.groups())
            nums.extend(range(a, b + 1) if a <= b else [a, b])
        elif part.isdigit(): nums.append(int(part))
    return nums


def format_citation(numbers: Iterable[int], style: str = "bracket") -> str:
    ordered = sorted(set(numbers)); groups = []
    for n in ordered:
        if groups and n == groups[-1][-1] + 1: groups[-1].append(n)
        else: groups.append([n])
    parts = [str(g[0]) if len(g) == 1 else (f"{g[0]},{g[1]}" if len(g) == 2 else f"{g[0]}-{g[-1]}") for g in groups]
    text = "[" + ",".join(parts) + "]"
    return f"<sup>{text}</sup>" if style == "superscript" else text


def format_authors(value: str, apa: bool = False) -> str:
    authors = [a.strip() for a in re.split(r"\s+and\s+|;", value, flags=re.I) if a.strip()]
    if not apa: return ", ".join(authors)
    rendered = []
    for author in authors:
        if "," in author:
            family, given = [x.strip() for x in author.split(",", 1)]
            initials = " ".join(x[0].upper() + "." for x in re.findall(r"[A-Za-z]+", given) if x)
            rendered.append((family + ", " + initials).strip())
        else: rendered.append(author)
    if len(rendered) > 1: return ", ".join(rendered[:-1]) + ", & " + rendered[-1]
    return "".join(rendered)


def format_reference(entry: dict[str, Any], style: str) -> str:
    f = entry["fields"]; authors = format_authors(f.get("author", ""), style == "apa7")
    title, year = f.get("title", "[title missing]"), f.get("year", "[year missing]")
    doi = clean_doi(f.get("doi")); journal = f.get("journal", f.get("booktitle", ""))
    if style == "apa7":
        text = f"{authors + '. ' if authors else ''}({year}). {title}."
        if journal: text += f" {journal}"
        if f.get("volume"): text += f", {f['volume']}"
        if f.get("number"): text += f"({f['number']})"
        if f.get("pages"): text += f", {f['pages'].replace('--', '–')}"
        text += "."
        if doi: text += f" https://doi.org/{doi}"
        elif f.get("url"): text += f" {f['url']}"
        return re.sub(r"\.\.", ".", text)
    kind = {"article":"J", "book":"M", "inproceedings":"C", "incollection":"G", "phdthesis":"D", "mastersthesis":"D", "techreport":"R", "unpublished":"EB/OL"}.get(entry["entry_type"], "Z")
    text = f"{authors + '. ' if authors else ''}{title}[{kind}]."
    if entry["entry_type"] == "inproceedings" and journal: text += f"//{journal}."
    elif journal: text += f" {journal}."
    if year: text += f" {year}"
    if f.get("volume"): text += f", {f['volume']}"
    if f.get("number"): text += f"({f['number']})"
    if f.get("pages"): text += f": {f['pages'].replace('--', '-')}"
    text += "."
    if f.get("publisher"): text += f" {f['publisher']}."
    if doi: text += f" DOI: {doi}."
    elif f.get("url"): text += f" {f['url']}."
    return re.sub(r"\.\.", ".", text)


def bibtex_value(value: str) -> str:
    return "{" + value.replace("\n", " ") + "}"


def to_bibtex(entries: list[dict[str, Any]]) -> str:
    chunks = []
    for e in entries:
        fields = "".join(f"  {k} = {bibtex_value(v)},\n" for k, v in sorted(e["fields"].items()))
        chunks.append(f"@{e['entry_type']}{{{e['id']},\n{fields}}}")
    return "\n\n".join(chunks) + ("\n" if chunks else "")


def to_ris(entries: list[dict[str, Any]]) -> str:
    types = {"article":"JOUR", "book":"BOOK", "inproceedings":"CPAPER", "incollection":"CHAP", "phdthesis":"THES", "mastersthesis":"THES", "techreport":"RPRT", "unpublished":"UNPB"}
    lines = []
    for e in entries:
        f = e["fields"]; lines.append(f"TY  - {types.get(e['entry_type'], 'GEN')}")
        if f.get("title"): lines.append(f"TI  - {f['title']}")
        for author in re.split(r"\s+and\s+|;", f.get("author", ""), flags=re.I):
            if author.strip(): lines.append(f"AU  - {author.strip()}")
        for key, tag in [("year","PY"),("journal","JO"),("volume","VL"),("number","IS"),("doi","DO"),("url","UR"),("abstract","AB"),("publisher","PB")]:
            if f.get(key): lines.append(f"{tag}  - {f[key]}")
        if f.get("pages"):
            pages = re.split(r"--|–", f["pages"], maxsplit=1); lines.append(f"SP  - {pages[0]}")
            if len(pages) > 1: lines.append(f"EP  - {pages[1]}")
        lines.extend(["ER  - ", ""])
    return "\n".join(lines)


def copy_snapshots(output: Path, manuscript: Path, libraries: list[Path], work: Path) -> None:
    snap = output / "audit" / "snapshots"; snap.mkdir(parents=True, exist_ok=True)
    for index, path in enumerate([manuscript] + libraries, 1):
        destination = snap / path.name
        if destination.exists(): destination = snap / f"{index:02d}-{path.name}"
        shutil.copy2(path, destination)
    for name in ("inspection.json", "decisions.json"):
        p = work / name
        if p.is_file(): shutil.copy2(p, output / "audit" / name)


def verify_sources(entries: list[dict[str, Any]], online: bool) -> list[dict[str, Any]]:
    reports = []
    for e in entries:
        f = e["fields"]; doi = clean_doi(f.get("doi"))
        report: dict[str, Any] = {"entry_id":e["id"], "doi":doi or None, "status":"not_checked", "metadata_match":None, "checks":[]}
        if not doi:
            report.update(status="missing_doi", checks=["No DOI supplied; absence does not imply a fabricated source"])
        elif not DOI_RE.match(doi): report.update(status="invalid_doi_syntax")
        elif online:
            url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
            report["query_url"] = url
            try:
                request = urllib.request.Request(url, headers={"User-Agent":"ReferenceCitationManager/1.0 (metadata verification)"})
                with urllib.request.urlopen(request, timeout=8) as response: payload = json.load(response)
                message = payload.get("message", {}); returned_title = (message.get("title") or [""])[0]
                returned_doi = clean_doi(message.get("DOI")); year_parts = message.get("published", {}).get("date-parts", [])
                returned_year = str(year_parts[0][0]) if year_parts and year_parts[0] else ""
                similarity = difflib.SequenceMatcher(None, norm(f.get("title")), norm(returned_title)).ratio() if returned_title else 0
                mismatches = []
                if returned_doi and returned_doi.lower() != doi.lower(): mismatches.append("returned_doi_differs")
                if returned_title and similarity < .9: mismatches.append(f"title_similarity_{similarity:.3f}")
                if returned_year and f.get("year") and returned_year != f["year"]: mismatches.append(f"year:{f['year']}vs{returned_year}")
                report.update(status="metadata_mismatch" if mismatches else "verified_online", metadata_match=not mismatches, checks=mismatches, crossref={"DOI":returned_doi, "title":returned_title, "year":returned_year})
            except urllib.error.HTTPError as exc:
                status = "doi_not_found" if exc.code == 404 else "online_unavailable"
                report.update(status=status, checks=[f"HTTP {exc.code}: Crossref did not return a usable record"])
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
                report.update(status="online_unavailable", checks=[f"{type(exc).__name__}: {str(exc)[:200]}"])
        else: report.update(status="syntax_valid_not_online_verified", checks=["DOI syntax only; existence and metadata not checked"])
        reports.append(report)
    return reports


def consistency_audit(text: str, entries: list[dict[str, Any]], ref_lines: list[str], claims: list[dict[str, Any]], unresolved_decisions: list[str], allow_uncited: bool = False) -> list[dict[str, Any]]:
    diagnostics = []
    numbers = []
    for m in CITE_RE.finditer(text): numbers.extend(expand_numbers(m.group(1)))
    expected = list(range(1, len(ref_lines) + 1))
    if any(n not in expected for n in numbers) or (numbers and not allow_uncited and set(numbers) != set(expected)): diagnostics.append({"code":"dangling_or_uncited_number", "detail":f"cited={sorted(set(numbers))}, references={expected}"})
    actual_ref_numbers = [int(m.group(1) or m.group(2)) for line in ref_lines if (m := REF_ITEM_RE.match(line))]
    if actual_ref_numbers != expected: diagnostics.append({"code":"noncontiguous_references", "detail":str(expected)})
    for e in entries:
        f = e["fields"]
        if not f.get("title"): diagnostics.append({"code":"missing_title", "entry_id":e["id"]})
        if not f.get("author"): diagnostics.append({"code":"missing_author", "entry_id":e["id"]})
        if not f.get("year"): diagnostics.append({"code":"missing_year", "entry_id":e["id"]})
    for item in unresolved_decisions: diagnostics.append({"code":"unresolved_decision", "detail":item})
    return diagnostics


def apply_case(input_dir: Path, work: Path, output: Path, verify_online: bool = False) -> dict[str, Any]:
    case, task, manuscript, libraries = discover(input_dir)
    inspection_path = work / "inspection.json"
    inspection = json.loads(read_utf8(inspection_path)) if inspection_path.is_file() else inspect_case(input_dir, work)
    fresh = base_inspection(case, task, manuscript, libraries)
    if inspection.get("input_fingerprint") != fresh["input_fingerprint"]:
        raise InputError("Input snapshots changed since inspection; rerun inspect before applying decisions")
    inspection = fresh
    decisions = load_decisions(work / "decisions.json", inspection)
    output.mkdir(parents=True, exist_ok=True); copy_snapshots(output, manuscript, libraries, work)
    entries = copy.deepcopy(inspection["entries"]); by_id = {e["id"]:e for e in entries}
    candidates = {c["id"]:c for c in inspection["dedup_candidates"]}; aliases: dict[str, str] = {}
    changes: list[dict[str, Any]] = []; uncertainty: list[dict[str, Any]] = []
    decided_candidates = set()
    for index, decision in enumerate(decisions.get("dedup_decisions", []), 1):
        cid = decision.get("candidate_id"); candidate = candidates.get(cid)
        if not candidate: raise InputError(f"Unknown dedup candidate: {cid}")
        if decision.get("action") not in {"merge", "reject", "defer"}: raise InputError(f"Invalid dedup action for {cid}")
        reason = str(decision.get("reason", "")).strip()
        if len(reason) < 4: raise InputError(f"Dedup decision {cid} needs a reason of at least 4 characters")
        decided_candidates.add(cid)
        if decision["action"] == "merge":
            keep, remove = decision.get("keep"), decision.get("remove")
            if {keep, remove} != {candidate["left"], candidate["right"]} or keep == remove: raise InputError(f"merge keep/remove do not match {cid}")
            if keep in aliases or remove in aliases: raise InputError(f"Chained/repeated merges at {cid} require one decision naming the final surviving entry")
            aliases[remove] = keep
            kept, removed = by_id[keep], by_id[remove]
            for key, value in removed["fields"].items():
                if key not in kept["fields"]: kept["fields"][key] = value
                elif norm(kept["fields"][key]) != norm(value): uncertainty.append({"code":"merged_field_conflict", "entry_id":keep, "field":key, "kept":kept["fields"][key], "removed":value})
            changes.append({"action":"dedup_merge", "candidate_id":cid, "keep":keep, "remove":remove, "signals":candidate["signals"], "conflicts":candidate["conflicts"], "reason":reason})
        else:
            changes.append({"action":"dedup_" + decision["action"], "candidate_id":cid, "left":candidate["left"], "right":candidate["right"], "reason":reason})
    entries = [e for e in entries if e["id"] not in aliases]; by_id = {e["id"]:e for e in entries}
    for candidate in inspection["dedup_candidates"]:
        if candidate["id"] not in decided_candidates:
            uncertainty.append({"code":"undecided_duplicate_candidate", "candidate_id":candidate["id"], "left":candidate["left"], "right":candidate["right"]})
    doc = Document.load(manuscript); claims = build_claims(doc); claim_by_id = {c["id"]:c for c in claims}
    edits: dict[int, list[tuple[int, int, str, dict[str, Any]]]] = {}
    used_entries: set[str] = set()
    for decision in decisions.get("citation_insertions", []):
        claim = claim_by_id.get(decision.get("claim_id"))
        if not claim: raise InputError(f"Unknown claim_id: {decision.get('claim_id')}")
        if len(str(decision.get("rationale", "")).strip()) < 8: raise InputError(f"Insertion for {claim['id']} needs a substantive rationale")
        evidence = decision.get("evidence")
        if not isinstance(evidence, dict) or not evidence.get("source_entry") or not evidence.get("locator"):
            raise InputError(f"Insertion for {claim['id']} needs evidence.source_entry and evidence.locator")
        ids = []
        for raw_id in decision.get("entry_ids", []):
            eid = aliases.get(raw_id, raw_id)
            if eid not in by_id: raise InputError(f"Unknown entry_id: {raw_id}")
            if eid not in ids: ids.append(eid)
        if not ids: raise InputError(f"No entry_ids for insertion at {claim['id']}")
        if aliases.get(evidence["source_entry"], evidence["source_entry"]) not in ids: raise InputError(f"Evidence source_entry must be one of the inserted entries at {claim['id']}")
        bi = next(i for i, b in enumerate(doc.blocks) if b["id"] == claim["block_id"])
        position = decision.get("position", "before_punctuation"); end = claim["end"]
        if position == "before_punctuation" and end > claim["start"] and doc.blocks[bi]["text"][end - 1] in "。！？!?.": end -= 1
        elif position != "before_punctuation" and position != "after_punctuation": raise InputError(f"Invalid insertion position: {position}")
        token = "".join(f"[@{eid}]" for eid in ids)
        record = {"action":"citation_insert", "claim_id":claim["id"], "entry_ids":ids, "before":claim["text"], "rationale":decision["rationale"], "evidence":decision.get("evidence"), "position":position}
        edits.setdefault(bi, []).append((end, end, token, record)); used_entries.update(ids)
    for decision in decisions.get("citation_deletions", []):
        claim = claim_by_id.get(decision.get("claim_id"))
        if not claim: raise InputError(f"Unknown claim_id for deletion: {decision.get('claim_id')}")
        if not str(decision.get("reason", "")).strip(): raise InputError(f"Deletion for {claim['id']} needs a reason")
        bi = next(i for i, b in enumerate(doc.blocks) if b["id"] == claim["block_id"]); text = doc.blocks[bi]["text"]
        selected = []
        for m in CITE_RE.finditer(text, claim["start"], claim["end"]):
            nums = expand_numbers(m.group(1)); targets: set[int] = set()
            if decision.get("number") is not None:
                if int(decision["number"]) not in nums: continue
                targets.add(int(decision["number"]))
            if decision.get("entry_id"):
                wanted = aliases.get(decision["entry_id"], decision["entry_id"])
                mapped = {n:aliases.get(inspection["reference_number_map"].get(str(n), ""), inspection["reference_number_map"].get(str(n))) for n in nums}
                matching = {n for n, eid in mapped.items() if eid == wanted}
                if not matching: continue
                targets.update(matching)
            if decision.get("number") is None and not decision.get("entry_id"): targets.update(nums)
            remaining = [n for n in nums if n not in targets]
            selected.append((m, remaining))
        if not selected: raise InputError(f"No matching citation to delete at {claim['id']}")
        for m, remaining in selected:
            record = {"action":"citation_delete", "claim_id":claim["id"], "before":m.group(0), "retained_numbers":remaining, "reason":decision["reason"], "requested_number":decision.get("number"), "requested_entry_id":decision.get("entry_id")}
            edits.setdefault(bi, []).append((m.start(), m.end(), format_citation(remaining) if remaining else "", record))
    # Apply from right to left so original claim offsets remain valid.
    for bi, block_edits in edits.items():
        text = doc.blocks[bi]["text"]
        for start, end, replacement, record in sorted(block_edits, key=lambda x:(x[0], x[1]), reverse=True):
            text = text[:start] + replacement + text[end:]; record["block_id"] = doc.blocks[bi]["id"]; record["after_fragment"] = text[max(0, start-40):min(len(text), start+len(replacement)+40)]; changes.append(record)
        doc.blocks[bi]["text"] = text
    block_by_id = {b["id"]:b for b in doc.blocks}
    protected_reference_ids = {b["id"] for b in doc.blocks[doc.ref_start:doc.ref_end]} if doc.ref_start is not None else set()
    for move in decisions.get("block_moves", []):
        block = block_by_id.get(move.get("block_id"))
        if not block: raise InputError(f"Unknown block_id: {move.get('block_id')}")
        if block["id"] in protected_reference_ids: raise InputError("Reference-section blocks cannot be moved; entries are renumbered automatically")
        old_index = doc.blocks.index(block); doc.blocks.pop(old_index)
        target_id = move.get("before_block_id") or move.get("after_block_id"); target = block_by_id.get(target_id)
        if not target or target is block: raise InputError(f"Invalid block move target: {target_id}")
        if target["id"] in protected_reference_ids: raise InputError("Cannot move a body block into the generated reference section")
        target_index = doc.blocks.index(target) + (1 if move.get("after_block_id") else 0)
        doc.blocks.insert(target_index, block)
        changes.append({"action":"block_move", "block_id":block["id"], "before_block_id":move.get("before_block_id"), "after_block_id":move.get("after_block_id"), "reason":move.get("reason", "")})
    # Remap old numeric citations and explicit aliases to entry IDs before renumbering.
    old_map = {int(n):aliases.get(eid, eid) for n, eid in inspection["reference_number_map"].items()}
    unresolved_markers = []
    for bi in doc.body_indices():
        text = doc.blocks[bi]["text"]
        def old_repl(m: re.Match[str]) -> str:
            ids = []
            for number in expand_numbers(m.group(1)):
                eid = old_map.get(number)
                if not eid or eid not in by_id: unresolved_markers.append({"block_id":doc.blocks[bi]["id"], "number":number}); continue
                ids.append(eid)
            return "".join(f"[@{eid}]" for eid in ids)
        text = CITE_RE.sub(old_repl, text)
        def key_repl(m: re.Match[str]) -> str:
            eid = aliases.get(m.group(1), m.group(1))
            if eid not in by_id: unresolved_markers.append({"block_id":doc.blocks[bi]["id"], "entry_id":eid}); return m.group(0)
            return f"[@{eid}]"
        doc.blocks[bi]["text"] = KEY_CITE_RE.sub(key_repl, text)
    if unresolved_markers: raise InputError(f"Citations without valid library entries: {unresolved_markers[:20]}")
    order: list[str] = []
    for bi in doc.body_indices():
        for m in KEY_CITE_RE.finditer(doc.blocks[bi]["text"]):
            eid = m.group(1)
            if eid not in order: order.append(eid)
    options = decisions.get("options", {})
    scope = options.get("bibliography_scope", "cited")
    if scope not in {"cited", "all"}: raise InputError("bibliography_scope must be cited or all")
    if scope == "all": order.extend(e["id"] for e in entries if e["id"] not in order)
    orphans = [e["id"] for e in entries if e["id"] not in order]
    for eid in orphans: uncertainty.append({"code":"uncited_library_entry", "entry_id":eid})
    number_map = {eid:i + 1 for i, eid in enumerate(order)}
    old_to_new = {str(old):number_map[eid] for old, eid in old_map.items() if eid in number_map}
    style = options.get("citation_style", "bracket")
    if style not in {"bracket", "superscript"}: raise InputError("citation_style must be bracket or superscript")
    for bi in doc.body_indices():
        def final_repl(m: re.Match[str]) -> str:
            # Consecutive key tokens are combined into one numeric marker.
            return format_citation([number_map[m.group(1)]], style)
        text = KEY_CITE_RE.sub(final_repl, doc.blocks[bi]["text"])
        # Merge every adjacent marker generated from a multi-source insertion.
        if style == "bracket":
            adjacent = re.compile(r"(?:\[\d+(?:[-,]\d+)*\]){2,}")
            def combine(m: re.Match[str]) -> str:
                contents = re.findall(r"\[(\d+(?:[-,]\d+)*)\]", m.group(0))
                return format_citation(expand_numbers(",".join(contents)), style)
            text = adjacent.sub(combine, text)
        doc.blocks[bi]["text"] = text
    reference_format = options.get("reference_format", "gbt7714")
    if reference_format not in {"gbt7714", "apa7"}: raise InputError("reference_format must be gbt7714 or apa7")
    ordered_entries = [by_id[eid] for eid in order]
    ref_lines = [f"[{i}] {format_reference(e, reference_format)}" for i, e in enumerate(ordered_entries, 1)]
    # Rebuild reference section without disturbing following appendices.
    if doc.ref_start is None:
        doc.blocks.extend([{"id":"BREFH", "text":"## 参考文献"}, {"id":"BREFBODY", "text":"\n".join(ref_lines)}])
    else:
        heading = doc.blocks[doc.ref_start]["text"]
        replacement = [{"id":f"BREF{i:04d}", "text":line, "synthetic":True} for i, line in enumerate(ref_lines, 1)]
        doc.blocks[doc.ref_start:doc.ref_end] = [{"id":"BREFH", "text":heading}] + replacement
    changes.append({"action":"renumber_and_synchronize", "first_appearance_order":order, "entry_number_map":number_map, "old_to_new_number_map":old_to_new, "reference_count":len(ref_lines), "citation_style":style, "reference_format":reference_format})
    for issue in inspection["diagnostics"]: uncertainty.append({"code":"input_diagnostic", "detail":issue})
    reports = verify_sources(entries, verify_online)
    contract = case.get("output_contract", {})
    if not isinstance(contract, dict): contract = {"value":contract}
    require_doi = bool(options.get("require_doi", contract.get("require_doi", False)))
    for report in reports:
        if report["status"] in {"invalid_doi_syntax", "metadata_mismatch", "doi_not_found"} or (require_doi and report["status"] == "missing_doi"):
            uncertainty.append({"code":"source_verification", **report})
        elif report["status"] == "missing_doi": uncertainty.append({"code":"missing_doi_nonfatal", "entry_id":report["entry_id"]})
        elif report["status"] == "online_unavailable": uncertainty.append({"code":"online_verification_unavailable", "entry_id":report["entry_id"], "detail":report["checks"]})
    # Serialize manuscript and create an always-editable Markdown rendition.
    if doc.kind == "text":
        manuscript_text = "\n".join(b["text"] for b in doc.blocks) + "\n"
        manuscript_name = "manuscript.md" if manuscript.suffix.lower() == ".md" else "manuscript.txt"
        (output / manuscript_name).write_text(manuscript_text, encoding="utf-8")
    else:
        ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"; ET.register_namespace("w", ns)
        # Keep original node identity: moves, text edits and reference replacement must affect the same XML tree.
        original_paragraphs = list(doc.paragraphs)
        paragraph_by_id = {f"B{i:04d}":p for i, p in enumerate(original_paragraphs, 1)}
        final_by_id = {b["id"]:b for b in doc.blocks}
        def set_paragraph_text(p: Any, value: str) -> None:
            for child in list(p):
                if child.tag != f"{{{ns}}}pPr": p.remove(child)
            run = ET.SubElement(p, f"{{{ns}}}r"); t = ET.SubElement(run, f"{{{ns}}}t"); t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve"); t.text = value
        def parent_of(node: Any) -> Any:
            return next((parent for parent in doc.xml.iter() if node in list(parent)), None)
        for bid, p in paragraph_by_id.items():
            new_block = final_by_id.get(bid)
            if new_block is not None: set_paragraph_text(p, new_block["text"])
        for move in decisions.get("block_moves", []):
            moving = paragraph_by_id.get(move.get("block_id")); target = paragraph_by_id.get(move.get("before_block_id") or move.get("after_block_id"))
            if moving is None or target is None: raise InputError("DOCX block move requires existing paragraphs")
            moving_parent, target_parent = parent_of(moving), parent_of(target)
            if moving_parent is None or moving_parent is not target_parent: raise InputError("DOCX cross-container block moves require manual editing")
            moving_parent.remove(moving); target_index = list(target_parent).index(target) + (1 if move.get("after_block_id") else 0); target_parent.insert(target_index, moving)
        body = doc.xml.find(f".//{{{ns}}}body")
        def new_paragraph(value: str) -> Any:
            p = ET.Element(f"{{{ns}}}p"); r = ET.SubElement(p, f"{{{ns}}}r"); t = ET.SubElement(r, f"{{{ns}}}t"); t.text = value; return p
        if doc.ref_start is not None:
            old_ref_nodes = original_paragraphs[doc.ref_start:doc.ref_end]
            if not old_ref_nodes: raise InputError("DOCX reference section has no paragraph anchor")
            parent = parent_of(old_ref_nodes[0]); insert_at = list(parent).index(old_ref_nodes[0]) if parent is not None else -1
            if parent is None: raise InputError("DOCX reference paragraph is detached")
            for p in old_ref_nodes:
                if parent_of(p) is parent: parent.remove(p)
            for line in [doc.blocks[doc.ref_start]["text"]] + ref_lines:
                parent.insert(insert_at, new_paragraph(line)); insert_at += 1
        else:
            sect_pr = body.find(f"{{{ns}}}sectPr"); insert_at = list(body).index(sect_pr) if sect_pr is not None else len(list(body))
            for line in ["参考文献"] + ref_lines:
                body.insert(insert_at, new_paragraph(line)); insert_at += 1
        manuscript_name = "manuscript.docx"; manuscript_text = "\n".join(b["text"] for b in doc.blocks) + "\n"
        with zipfile.ZipFile(manuscript) as zin, zipfile.ZipFile(output / manuscript_name, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist(): zout.writestr(item, ET.tostring(doc.xml, encoding="utf-8", xml_declaration=True) if item.filename == "word/document.xml" else zin.read(item.filename))
        (output / "manuscript.md").write_text(manuscript_text, encoding="utf-8")
    (output / "references.md").write_text("## 参考文献\n\n" + "\n\n".join(ref_lines) + "\n", encoding="utf-8")
    (output / "library.bib").write_text(to_bibtex(ordered_entries), encoding="utf-8")
    (output / "library.ris").write_text(to_ris(ordered_entries), encoding="utf-8")
    (output / "verification.json").write_text(json.dumps({"online_requested":verify_online, "reports":reports}, ensure_ascii=False, indent=2), encoding="utf-8")
    doc.find_references()
    body_text = "\n".join(doc.blocks[i]["text"] for i in doc.body_indices())
    diagnostics = consistency_audit(body_text, ordered_entries, ref_lines, claims, [u["code"] for u in uncertainty if u["code"] == "undecided_duplicate_candidate"], allow_uncited=scope == "all")
    critical = {"dangling_or_uncited_number", "noncontiguous_references"}
    failed_diag = [d for d in diagnostics if d["code"] in critical]
    partial_merge_conflict = any(u.get("code") == "merged_field_conflict" and u.get("field") not in {"year", "note", "eprint", "archiveprefix"} for u in uncertainty)
    partial_decision = any(u.get("code") in {"undecided_duplicate_candidate", "source_verification"} for u in uncertainty)
    status = "failed" if failed_diag else ("partial" if partial_merge_conflict or partial_decision else "success")
    # Uncited entries and an explained preprint/formal year change are audited, not automatic failures.
    artifact_names = [manuscript_name, "references.md", "library.bib", "library.ris", "changes.json", "verification.json"]
    if manuscript_name == "manuscript.docx": artifact_names.append("manuscript.md")
    result = copy.deepcopy(contract)
    result.update({"case_id":case.get("case_id"), "status":status, "skill_version":VERSION, "artifacts":{name:name for name in artifact_names}, "sources":inspection["sources"] + [{"entry_id":e["id"], "doi":e["fields"].get("doi"), "url":e["fields"].get("url"), "verification":next(r["status"] for r in reports if r["entry_id"] == e["id"])} for e in ordered_entries], "uncertainty":uncertainty + diagnostics, "change_records":changes, "counts":{"input_entries":len(inspection["entries"]), "output_entries":len(ordered_entries), "claims":len(claims), "citation_insertions":len(decisions.get("citation_insertions", [])), "citation_deletions":len(decisions.get("citation_deletions", [])), "block_moves":len(decisions.get("block_moves", [])), "dedup_merges":sum(c["action"] == "dedup_merge" for c in changes)}, "output_contract":copy.deepcopy(contract), "semantic_support":"Only explicit insertion decisions carry agent-supplied rationale; lexical candidates are not verification."})
    (output / "changes.json").write_text(json.dumps({"case_id":case.get("case_id"), "changes":changes}, ensure_ascii=False, indent=2), encoding="utf-8")
    # Package after result is final, excluding the archive itself.
    result["artifacts"]["reference-management-bundle.zip"] = "reference-management-bundle.zip"
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    archive = output / "reference-management-bundle.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(output.rglob("*")):
            if path.is_file() and path != archive: z.write(path, path.relative_to(output))
    return result


def failure_result(input_dir: Path, output: Path, exc: Exception) -> None:
    output.mkdir(parents=True, exist_ok=True); case, contract, case_id = {}, {}, None
    try:
        case = json.loads(read_utf8(input_dir / "case.json")); contract = case.get("output_contract", {}) if isinstance(case.get("output_contract", {}), dict) else {"value":case.get("output_contract")}; case_id = case.get("case_id")
    except Exception: pass
    result = copy.deepcopy(contract); result.update({"case_id":case_id, "status":"failed", "skill_version":VERSION, "artifacts":{}, "sources":[], "uncertainty":[{"code":"input_or_runtime_error", "type":type(exc).__name__, "detail":str(exc)}], "change_records":[], "output_contract":contract})
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inspect", "apply"])
    parser.add_argument("--input", type=Path, required=True); parser.add_argument("--work", type=Path, required=True); parser.add_argument("--output", type=Path)
    parser.add_argument("--verify-online", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            result = inspect_case(args.input, args.work); print(json.dumps({"status":"success", "claims":len(result["claims"]), "entries":len(result["entries"]), "dedup_candidates":len(result["dedup_candidates"])}, ensure_ascii=False))
        else:
            if not args.output: parser.error("apply requires --output")
            result = apply_case(args.input, args.work, args.output, args.verify_online); print(json.dumps({"status":result["status"], "case_id":result["case_id"], "uncertainty":len(result["uncertainty"])}, ensure_ascii=False))
        return 0
    except (InputError, OSError, KeyError, ValueError) as exc:
        if args.command == "apply" and args.output: failure_result(args.input, args.output, exc)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr); return 2


if __name__ == "__main__": raise SystemExit(main())
