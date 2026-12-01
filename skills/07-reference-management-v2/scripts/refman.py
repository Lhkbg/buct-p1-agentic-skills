#!/usr/bin/env python3
"""Deterministic, fail-closed reference parsing, rewriting and audit support.

Semantic support and duplicate identity remain agent decisions.  The mechanical
layer validates exact evidence quotes, but never treats that validation as a
semantic-support judgment.  Network access is opt-in and uses only Crossref.
"""
from __future__ import annotations

import argparse
import copy
import datetime as _datetime
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from xml.etree import ElementTree as ET

VERSION = "2.0.0"
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$", re.I)
CITE_RE = re.compile(r"(?:<sup>\s*)?[\[［](\d+(?:\s*[-–,，;；]\s*\d+)*)[\]］](?:\s*</sup>)?", re.I)
KEY_CITE_RE = re.compile(r"\[@([A-Za-z0-9_:.+\-/]+)\]")
KEY_RUN_RE = re.compile(r"(?:\[@([A-Za-z0-9_:.+\-/]+)\])+")
REF_HEAD_RE = re.compile(r"^\s*(#{1,6}\s*)?(references|bibliography|参考文献|文献目录)\s*[:：]?\s*$", re.I)
REF_ITEM_RE = re.compile(r"^\s*(?:\[(\d+)\]|(\d+)[.、)])\s*(.*)$")
APPENDIX_RE = re.compile(r"^\s*(?:#{1,6}\s*)?(?:appendix\b|附录)", re.I)
LIB_SUFFIXES = {".bib", ".ris", ".enw", ".json"}
DOC_SUFFIXES = {".md", ".txt", ".docx"}
ACTIONS = (
    "citation_insertion",
    "renumbering",
    "dedup",
    "format_conversion",
    "source_verification",
    "consistency_audit",
)
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MANAGED_ROOT_FILES = {
    "manuscript.md", "manuscript.txt", "manuscript.docx", "references.md",
    "library.bib", "library.ris", "changes.json", "verification.json",
    "coverage.json", "docx_audit.json", "result.json",
    "reference-management-bundle.zip",
}


class InputError(Exception):
    """An invalid input or decision, safe to report without a traceback."""


class ParseDiagnostics(list[str]):
    """Backwards-compatible string list with structured loss/failure records."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[dict[str, Any]] = []
        self.fatal = False

    def add(
        self,
        message: str,
        code: str,
        *,
        fatal: bool = False,
        loss: bool = False,
        entry_id: str | None = None,
        source_index: int | None = None,
        fields: list[str] | None = None,
    ) -> None:
        self.append(message)
        self.records.append({
            "code": code,
            "message": message,
            "severity": "error" if fatal else ("loss" if loss else "warning"),
            "fatal": fatal,
            "conversion_loss": loss,
            "entry_id": entry_id,
            "source_index": source_index,
            "fields": fields or [],
        })
        self.fatal = self.fatal or fatal


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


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
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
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
    for index, char in enumerate(text):
        if char == '"' and depth == 0 and (index == 0 or text[index - 1] != "\\"):
            quote = not quote
        if not quote:
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            elif char == delimiter and depth == 0:
                result.append(text[start:index])
                start = index + 1
    result.append(text[start:])
    return result


def _single_delimited_value(value: str, opener: str, closer: str) -> bool:
    """True only for one balanced braced/quoted value with no trailing junk."""
    if not value.startswith(opener):
        return False
    depth = 0
    escaped = False
    for index, char in enumerate(value):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if opener == "{":
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth < 0:
                    return False
        elif char == '"':
            depth = 0 if depth else 1
        if depth == 0 and index < len(value) - 1 and value[index + 1:].strip():
            return False
    return depth == 0 and not escaped


def parse_bibtex(text: str, source: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse complete records while retaining fatal diagnostics for bad tails."""
    entries: list[dict[str, Any]] = []
    diagnostics = ParseDiagnostics()
    pos, count = 0, 0
    while True:
        at = text.find("@", pos)
        if at < 0:
            break
        match = re.match(r"@\s*([A-Za-z]+)\s*([({])", text[at:])
        if not match:
            diagnostics.add(f"Malformed BibTeX @ near character {at} in {source}", "malformed_bibtex", fatal=True)
            pos = at + 1
            continue
        kind, opener = match.groups()
        closer = "}" if opener == "{" else ")"
        cursor = at + match.end()
        depth, quote, brace_depth, structure_error = 1, False, 0, False
        while cursor < len(text) and depth:
            char = text[cursor]
            escaped = cursor > 0 and text[cursor - 1] == "\\"
            if quote:
                if char == '"' and not escaped:
                    quote = False
            elif opener == "{":
                # Quotes delimit values only at the outer entry level.  Inside
                # a braced value they are literal characters.
                if char == '"' and depth == 1:
                    quote = True
                elif char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
            else:
                # In @entry(...), parentheses inside balanced braces do not
                # terminate the record; unbalanced braces still fail closed.
                if char == '"' and brace_depth == 0:
                    quote = True
                elif char == "{":
                    brace_depth += 1
                elif char == "}" and brace_depth:
                    brace_depth -= 1
                elif char == "}":
                    structure_error = True
                elif not brace_depth and char == "(":
                    depth += 1
                elif not brace_depth and char == ")":
                    depth -= 1
            cursor += 1
        if depth or quote or brace_depth:
            diagnostics.add(f"Unclosed/truncated BibTeX entry near character {at} in {source}", "truncated_bibtex_record", fatal=True, source_index=count + 1)
            break
        body = text[at + match.end():cursor - 1]
        pos = cursor
        if kind.lower() in {"comment", "preamble", "string"}:
            continue
        parts = split_top_level(body)
        if not parts or not parts[0].strip():
            diagnostics.add(f"Missing citation key near character {at} in {source}", "missing_citation_key", fatal=True, source_index=count + 1)
            continue
        key = parts[0].strip()
        if not re.fullmatch(r"[A-Za-z0-9_:.+\-/]+", key):
            diagnostics.add(f"Invalid citation key {key!r} in {source}", "invalid_citation_key", fatal=True, source_index=count + 1)
        fields: dict[str, str] = {}
        record_bad = structure_error
        if structure_error:
            diagnostics.add(f"Unmatched closing brace in {key} ({source})", "malformed_bibtex_record", fatal=True)
        for part in parts[1:]:
            if not part.strip():
                continue
            if "=" not in part:
                diagnostics.add(f"Field without '=' in {key}: {part[:60]}", "malformed_bibtex_field", fatal=True)
                record_bad = True
                continue
            name, value = part.split("=", 1)
            name, value = name.strip().lower(), value.strip()
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]*", name) or not value:
                diagnostics.add(f"Malformed field name/value in {key}: {part[:60]}", "malformed_bibtex_field", fatal=True)
                record_bad = True
                continue
            if value[0] == "{":
                if not _single_delimited_value(value, "{", "}"):
                    diagnostics.add(f"Unclosed/trailing-junk braced value in {key}.{name}", "malformed_bibtex_value", fatal=True)
                    record_bad = True
                    continue
                value = value[1:-1]
            elif value[0] == '"':
                if not _single_delimited_value(value, '"', '"'):
                    diagnostics.add(f"Unclosed/trailing-junk quoted value in {key}.{name}", "malformed_bibtex_value", fatal=True)
                    record_bad = True
                    continue
                value = value[1:-1]
            elif not re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]*|\d+(?:\s*#\s*[A-Za-z][A-Za-z0-9_\-]*)*", value):
                diagnostics.add(f"Unsupported/truncated bare value in {key}.{name}", "malformed_bibtex_value", fatal=True)
                record_bad = True
                continue
            if name in fields and fields[name] != value.strip():
                diagnostics.add(f"Conflicting duplicate field {key}.{name}", "duplicate_bibtex_field", fatal=True)
                record_bad = True
            fields[name] = value.strip()
        count += 1
        entry = make_entry(key, kind.lower(), fields, source, count)
        if record_bad:
            for record in diagnostics.records:
                if record["source_index"] is None and record["entry_id"] is None and key in record["message"]:
                    record["entry_id"] = key
                    record["source_index"] = count
        entries.append(entry)
    if not entries and text.strip():
        diagnostics.add(f"No valid BibTeX entries in {source}", "no_valid_bibtex_entries", fatal=True)
    return entries, diagnostics


RIS_MAP = {
    "TI": "title", "T1": "title", "BT": "title", "AU": "author", "A1": "author",
    "PY": "year", "Y1": "year", "JO": "journal", "JF": "journal", "T2": "journal",
    "VL": "volume", "IS": "number", "SP": "pages_start", "EP": "pages_end", "DO": "doi",
    "UR": "url", "AB": "abstract", "SN": "issn", "PB": "publisher", "CY": "address",
    "ET": "edition", "N1": "note", "KW": "keywords", "M3": "type_extra",
}
RIS_TYPES = {
    "JOUR": "article", "ART": "article", "BOOK": "book", "CHAP": "incollection",
    "CONF": "inproceedings", "CPAPER": "inproceedings", "THES": "phdthesis",
    "RPRT": "techreport", "ELEC": "misc", "UNPB": "unpublished", "GEN": "misc",
}


def parse_ris(text: str, source: str) -> tuple[list[dict[str, Any]], list[str]]:
    entries: list[dict[str, Any]] = []
    diagnostics = ParseDiagnostics()
    records: list[tuple[list[tuple[str, str]], int, bool]] = []
    current: list[tuple[str, str]] = []
    last_tag = ""
    start_line = 0
    for number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^([A-Z][A-Z0-9])  ?- ?(.*)$", line)
        if not match:
            if line.strip() and current and last_tag:
                if re.match(r"^[A-Z][A-Z0-9]\s*-", line):
                    diagnostics.add(f"Malformed RIS tag at line {number} in {source}", "malformed_ris_record", fatal=True, source_index=len(records) + 1)
                else:
                    tag, old = current[-1]
                    current[-1] = (tag, old + " " + line.strip())
            elif line.strip():
                diagnostics.add(f"Unparsed RIS line {number} in {source}", "malformed_ris_line", fatal=True)
            continue
        tag, value = match.groups()
        last_tag = tag
        if tag == "TY":
            if current:
                diagnostics.add(f"RIS record missing ER before line {number} in {source}", "truncated_ris_record", fatal=True, source_index=len(records) + 1)
                records.append((current, start_line, False))
            current = [(tag, value)]
            start_line = number
        elif tag == "ER":
            if current:
                records.append((current, start_line, True))
                current = []
                last_tag = ""
            else:
                diagnostics.add(f"RIS ER without TY at line {number} in {source}", "malformed_ris_record", fatal=True)
        elif current:
            current.append((tag, value))
        else:
            diagnostics.add(f"RIS field before TY at line {number} in {source}", "malformed_ris_record", fatal=True)
    if current:
        records.append((current, start_line, False))
        diagnostics.add(f"Final RIS record missing ER in {source}", "truncated_ris_record", fatal=True, source_index=len(records))
    for index, (record, _line, closed) in enumerate(records, 1):
        fields: dict[str, Any] = {}
        entry_type = "misc"
        unknown: dict[str, list[str]] = {}
        for tag, value in record:
            if tag == "TY":
                entry_type = RIS_TYPES.get(value.strip().upper(), "misc")
                if value.strip().upper() not in RIS_TYPES:
                    unknown.setdefault("TY:" + value.strip(), []).append(value)
                continue
            if tag == "ER":
                continue
            key = RIS_MAP.get(tag)
            if not key:
                unknown.setdefault(tag, []).append(value)
                continue
            if key in {"author", "keywords"}:
                fields.setdefault(key, []).append(value)
            elif key in fields:
                fields[key] = str(fields[key]) + "; " + value
            else:
                fields[key] = value
        if fields.get("pages_start"):
            start = fields.pop("pages_start")
            end = fields.pop("pages_end", "")
            fields["pages"] = start + ("--" + end if end else "")
            fields.pop("pages_end", None)
        fields["year"] = str(fields.get("year", ""))[:4]
        if fields.get("author"):
            fields["author"] = " and ".join(fields["author"])
        if fields.get("keywords"):
            fields["keywords"] = ", ".join(fields["keywords"])
        key = "ris_" + hashlib.sha1((source + str(index) + str(fields.get("title", ""))).encode()).hexdigest()[:12]
        entries.append(make_entry(key, entry_type, fields, source, index))
        for tag, values in unknown.items():
            diagnostics.add(f"Unconverted RIS field {tag} in record {index} ({source})", "unknown_ris_field", loss=True, entry_id=key, source_index=index, fields=[tag])
        if not fields.get("title"):
            diagnostics.add(f"RIS record {index} has no title in {source}", "missing_ris_title", loss=True, entry_id=key, source_index=index, fields=["title"])
        if not closed:
            for item in diagnostics.records:
                if item["fatal"] and item["source_index"] == index and item["entry_id"] is None:
                    item["entry_id"] = key
    if not entries and text.strip():
        diagnostics.add(f"No valid RIS records in {source}", "no_valid_ris_records", fatal=True)
    return entries, diagnostics


def parse_endnote(text: str, source: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Convert tagged EndNote without discarding private/unknown fields."""
    mapping = {
        "%0": "TY", "%A": "AU", "%T": "TI", "%D": "PY", "%J": "JO", "%V": "VL",
        "%N": "IS", "%P": "SP", "%R": "DO", "%U": "UR", "%X": "AB", "%I": "PB", "%B": "T2",
    }
    type_map = {
        "Journal Article": "JOUR", "Book": "BOOK", "Conference Paper": "CPAPER",
        "Conference Proceedings": "CONF", "Thesis": "THES", "Report": "RPRT",
        "Generic": "GEN", "Unpublished Work": "UNPB", "Electronic Article": "ELEC",
    }
    lines: list[str] = []
    diagnostics = ParseDiagnostics()
    unknown_original: dict[str, str] = {}
    has_record = False
    record_number = 0
    for number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^(%[A-Z0-9])\s?(.*)$", line)
        if not match:
            if line.strip():
                if line.lstrip().startswith("%"):
                    diagnostics.add(f"Malformed EndNote tag at line {number} in {source}", "malformed_endnote_record", fatal=True)
                lines.append(line)
            continue
        tag, value = match.groups()
        if tag == "%0" and has_record:
            lines.append("ER  - ")
            has_record = False
        if tag not in mapping:
            # A deterministic private RIS tag lets the RIS loss ledger retain it.
            ris = "X" + tag[1]
            unknown_original[ris] = tag
        else:
            ris = mapping[tag]
        if tag == "%0":
            record_number += 1
            original_type = value.strip()
            value = type_map.get(original_type, "GEN")
            if original_type not in type_map:
                diagnostics.add(f"Unknown EndNote reference type {original_type!r} in {source}", "unknown_endnote_type", loss=True, source_index=record_number, fields=["%0"])
            has_record = True
        if tag == "%P" and "-" in value:
            first, last = value.split("-", 1)
            lines.extend([f"SP  - {first.strip()}", f"EP  - {last.strip()}"])
            continue
        lines.append(f"{ris}  - {value}")
    if has_record:
        lines.append("ER  - ")
    entries, ris_diagnostics = parse_ris("\n".join(lines), source)
    diagnostics.extend(ris_diagnostics)
    diagnostics.records.extend(ris_diagnostics.records)
    diagnostics.fatal = diagnostics.fatal or ris_diagnostics.fatal
    entry_by_index = {entry["source_index"]: entry["id"] for entry in entries}
    for record in diagnostics.records:
        if record.get("entry_id") is None and record.get("source_index") in entry_by_index:
            record["entry_id"] = entry_by_index[record["source_index"]]
        for converted, original in unknown_original.items():
            if converted in record.get("fields", []):
                record["fields"] = [original if item == converted else item for item in record["fields"]]
                record["code"] = "unknown_endnote_field"
                record["message"] = record["message"].replace("RIS field " + converted, "EndNote field " + original)
    return entries, diagnostics


def parse_csl_json(text: str, source: str) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"Invalid CSL JSON {source}: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("items", data.get("references", [data]))
    if not isinstance(data, list):
        raise InputError(f"CSL JSON must be a list or contain items: {source}")
    entries: list[dict[str, Any]] = []
    diagnostics = ParseDiagnostics()
    type_map = {
        "article-journal": "article", "paper-conference": "inproceedings", "book": "book",
        "chapter": "incollection", "thesis": "phdthesis", "report": "techreport",
        "posted-content": "unpublished", "article": "article", "webpage": "misc",
    }
    converted = {
        "title": "title", "DOI": "doi", "URL": "url", "container-title": "journal",
        "volume": "volume", "issue": "number", "page": "pages", "publisher": "publisher",
        "abstract": "abstract", "note": "note", "publisher-place": "address", "edition": "edition",
        "ISBN": "isbn", "ISSN": "issn", "shortTitle": "shorttitle",
    }
    structural = {"id", "type", "author", "issued"}
    # Common CSL keys are known, but unsupported ones are still explicit losses.
    common_unconverted = {
        "editor", "translator", "collection-title", "event", "event-place", "archive",
        "archive_location", "archive-place", "authority", "chapter-number", "citation-label",
        "citation-number", "collection-number", "dimensions", "genre", "jurisdiction",
        "keyword", "language", "license", "medium", "number", "number-of-pages",
        "number-of-volumes", "original-date", "original-publisher", "original-title",
        "part", "part-title", "PMID", "PMCID", "references", "reviewed-title", "scale",
        "section", "source", "status", "supplement", "title-short", "version", "year-suffix",
        "accessed", "available-date", "event-date", "issued-date", "original-date",
        "submitted", "custom",
    }
    for index, item in enumerate(data, 1):
        if not isinstance(item, dict):
            diagnostics.add(f"Non-object CSL item {index} in {source}", "malformed_csl_item", fatal=True, source_index=index)
            continue
        fields: dict[str, Any] = {}
        for old, new in converted.items():
            if item.get(old) is not None:
                if isinstance(item[old], (dict, list)):
                    diagnostics.add(f"Structured CSL field {old} requires manual conversion in item {index}", "unsupported_csl_value", loss=True, source_index=index, fields=[old])
                else:
                    fields[new] = item[old]
        issued = item.get("issued")
        if isinstance(issued, dict):
            date_parts = issued.get("date-parts", [])
            if isinstance(date_parts, list) and date_parts and isinstance(date_parts[0], list) and date_parts[0]:
                fields["year"] = str(date_parts[0][0])
            elif issued:
                diagnostics.add(f"Unsupported CSL issued value in item {index}", "unsupported_csl_date", loss=True, source_index=index, fields=["issued"])
        elif issued is not None:
            diagnostics.add(f"Wrong CSL issued type in item {index}", "malformed_csl_item", fatal=True, source_index=index, fields=["issued"])
        authors: list[str] = []
        raw_authors = item.get("author", [])
        if isinstance(raw_authors, list):
            for author in raw_authors:
                if isinstance(author, dict):
                    name = author.get("literal") or " ".join(str(author.get(k, "")) for k in ("family", "given")).strip()
                    if name:
                        authors.append(str(name))
                    unknown_author = set(author) - {"literal", "family", "given", "dropping-particle", "non-dropping-particle", "suffix", "comma-suffix"}
                    if unknown_author:
                        diagnostics.add(f"Unconverted CSL author fields in item {index}: {sorted(unknown_author)}", "unknown_csl_field", loss=True, source_index=index, fields=sorted(unknown_author))
                else:
                    authors.append(str(author))
        elif raw_authors is not None:
            diagnostics.add(f"Wrong CSL author type in item {index}", "malformed_csl_item", fatal=True, source_index=index, fields=["author"])
        if authors:
            fields["author"] = " and ".join(authors)
        key = str(item.get("id") or f"csl_{index}")
        entry_type = type_map.get(str(item.get("type")), "misc")
        entries.append(make_entry(key, entry_type, fields, source, index))
        for old in sorted(set(item) - set(converted) - structural - common_unconverted):
            diagnostics.add(f"Unknown CSL field {old} in item {index} ({source})", "unknown_csl_field", loss=True, entry_id=key, source_index=index, fields=[old])
        for old in sorted(set(item) & common_unconverted):
            diagnostics.add(f"Known but unconverted CSL field {old} in item {index} ({source})", "unconverted_csl_field", loss=True, entry_id=key, source_index=index, fields=[old])
        if item.get("type") not in type_map:
            diagnostics.add(f"Unknown CSL type {item.get('type')!r} in item {index}", "unknown_csl_type", loss=True, entry_id=key, source_index=index, fields=["type"])
        for record in diagnostics.records:
            if record["source_index"] == index and record["entry_id"] is None:
                record["entry_id"] = key
    return entries, diagnostics


def make_entry(key: str, entry_type: str, fields: dict[str, Any], source: str, index: int) -> dict[str, Any]:
    fields = {str(k).lower(): str(v).strip() for k, v in fields.items() if str(v).strip()}
    if "doi" in fields:
        fields["doi"] = clean_doi(fields["doi"])
    return {"id": key, "entry_type": entry_type, "fields": fields, "source": source, "source_index": index}


def parse_library(path: Path, source_name: str | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    suffix = path.suffix.lower()
    text = read_utf8(path)
    source = source_name or path.name
    if suffix == ".bib":
        return parse_bibtex(text, source)
    if suffix == ".ris":
        return parse_ris(text, source)
    if suffix == ".enw":
        return parse_endnote(text, source)
    if suffix == ".json":
        return parse_csl_json(text, source)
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
            doc.blocks = [{"id": f"B{index:04d}", "text": line, "line": index} for index, line in enumerate(doc.text.splitlines(), 1)]
        elif path.suffix.lower() == ".docx":
            doc = cls(path, "docx")
            try:
                with zipfile.ZipFile(path) as archive:
                    raw = archive.read("word/document.xml")
                doc.xml = ET.fromstring(raw)
            except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
                raise InputError(f"Invalid DOCX {path.name}: {exc}") from exc
            doc.paragraphs = doc.xml.findall(".//w:p", {"w": W_NS})
            for index, paragraph in enumerate(doc.paragraphs, 1):
                text = "".join(node.text or "" for node in paragraph.findall(".//w:t", {"w": W_NS}))
                block = {"id": f"B{index:04d}", "text": text, "paragraph": index}
                style = paragraph.find("./w:pPr/w:pStyle", {"w": W_NS})
                style_name = style.get(f"{{{W_NS}}}val", "") if style is not None else ""
                style_match = re.fullmatch(r"(?:Heading|heading|标题)\s*([1-6])", style_name)
                if style_match:
                    block["heading_level"] = int(style_match.group(1))
                doc.blocks.append(block)
        else:
            raise InputError(f"Unsupported manuscript format: {path.name}")
        doc.find_references()
        return doc

    def find_references(self) -> None:
        """Recompute reference bounds; callers invoke this after every move."""
        self.ref_start = None
        self.ref_end = None
        for index, block in enumerate(self.blocks):
            if REF_HEAD_RE.match(block["text"]):
                self.ref_start = index
                self.ref_end = len(self.blocks)
                level = _block_heading_level(block) or 0
                for cursor in range(index + 1, len(self.blocks)):
                    text = self.blocks[cursor]["text"]
                    if APPENDIX_RE.match(text) and not REF_ITEM_RE.match(text):
                        self.ref_end = cursor
                        break
                    next_level = _block_heading_level(self.blocks[cursor])
                    if level and next_level is not None and next_level <= level:
                        self.ref_end = cursor
                        break
                    if not level and (next_level is not None or re.match(r"^[一二三四五六七八九十]+[、.]", text)) and not REF_ITEM_RE.match(text):
                        self.ref_end = cursor
                        break
                break

    def reference_items(self) -> list[dict[str, Any]]:
        if self.ref_start is None:
            return []
        items = []
        for block in self.blocks[self.ref_start + 1:self.ref_end]:
            match = REF_ITEM_RE.match(block["text"])
            if match:
                items.append({"number": int(match.group(1) or match.group(2)), "text": match.group(3), "block_id": block["id"]})
        return items

    def body_indices(self) -> list[int]:
        excluded = set(range(self.ref_start, self.ref_end if self.ref_end is not None else len(self.blocks))) if self.ref_start is not None else set()
        return [index for index in range(len(self.blocks)) if index not in excluded]


def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for match in re.finditer(r"[。！？!?](?:[”’」』】])?|(?<=[A-Za-z0-9)\]])\.(?:\s|$)", text):
        end = match.end()
        while True:
            citation = CITE_RE.match(text, end)
            if not citation:
                break
            end = citation.end()
            while end < len(text) and text[end] in " \t":
                end += 1
        if text[start:end].strip():
            spans.append((start, end))
        start = end
        while start < len(text) and text[start].isspace():
            start += 1
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


def build_claims(doc: Document) -> list[dict[str, Any]]:
    claims = []
    for block_index in doc.body_indices():
        block = doc.blocks[block_index]
        if not block["text"].strip() or block["text"].lstrip().startswith("#"):
            continue
        for sentence_index, (start, end) in enumerate(sentence_spans(block["text"]), 1):
            claims.append({
                "id": f"C{len(claims) + 1:04d}", "block_id": block["id"],
                "sentence_index": sentence_index, "start": start, "end": end,
                "text": block["text"][start:end].strip(),
                "existing_citations": [match.group(0) for match in CITE_RE.finditer(block["text"], start, end)],
            })
    return claims


def first_author(fields: dict[str, str]) -> str:
    authors = re.split(r"(?:\s+and\s+|;)", fields.get("author", ""), flags=re.I)
    return norm(authors[0]) if authors else ""


def author_tokens(fields: dict[str, str]) -> set[str]:
    return {norm(author) for author in re.split(r"(?:\s+and\s+|;)", fields.get("author", ""), flags=re.I) if norm(author)}


def author_family(author: str) -> str:
    author = author.strip()
    if not author:
        return ""
    if "," in author:
        return author.split(",", 1)[0].strip()
    if re.search(r"[\u4e00-\u9fff]", author):
        return re.sub(r"\s+", "", author)
    parts = [part for part in author.strip().split() if part]
    return parts[-1].strip(".") if parts else ""


def arxiv_id(fields: dict[str, str]) -> str:
    if fields.get("eprint") and norm(fields.get("archiveprefix")) == "arxiv":
        return fields["eprint"].strip().lower().removesuffix(".pdf")
    value = " ".join(fields.get(key, "") for key in ("eprint", "archiveprefix", "journal", "url", "note"))
    match = re.search(r"(?:arxiv\s*:?\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5}|[a-z-]+/\d{7})", value, re.I)
    return match.group(1).lower().removesuffix(".pdf") if match else ""


def dedup_candidates(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Generate explainable pairs from deterministic blocks, never all-pairs."""
    blocks: dict[tuple[str, str], set[int]] = {}
    pair_blocks: dict[tuple[int, int], set[str]] = {}

    def add_block(kind: str, value: str, index: int) -> None:
        if value:
            blocks.setdefault((kind, value), set()).add(index)

    for index, entry in enumerate(entries):
        fields = entry["fields"]
        title = norm(fields.get("title"))
        doi = clean_doi(fields.get("doi")).lower()
        arxiv = arxiv_id(fields)
        author = first_author(fields)
        raw_authors = [item for item in re.split(r"(?:\s+and\s+|;)", fields.get("author", ""), flags=re.I) if item.strip()]
        family = norm(author_family(raw_authors[0])) if raw_authors else ""
        year = str(fields.get("year", ""))
        add_block("doi", doi, index)
        add_block("arxiv", arxiv, index)
        add_block("title", title, index)
        add_block("author_year", author + "@" + year if author and year else "", index)
        add_block("author_family_year", family + "@" + year if family and year else "", index)
        add_block("author_title_prefix", author + "@" + title[:32] if author and len(title) >= 12 else "", index)
        add_block("author_family_title_prefix", family + "@" + title[:32] if family and len(title) >= 12 else "", index)
        add_block("title_prefix_year", title[:40] + "@" + year if len(title) >= 20 and year else "", index)
    for (kind, value), indices in blocks.items():
        if len(indices) < 2:
            continue
        for left in sorted(indices):
            for right in sorted(indices):
                if left >= right:
                    continue
                pair_blocks.setdefault((left, right), set()).add(kind + ":" + value[:80])
    candidates = []
    for left_index, right_index in sorted(pair_blocks):
        left, right = entries[left_index], entries[right_index]
        lf, rf = left["fields"], right["fields"]
        ld, rd = clean_doi(lf.get("doi")).lower(), clean_doi(rf.get("doi")).lower()
        la, ra = arxiv_id(lf), arxiv_id(rf)
        lt, rt = norm(lf.get("title")), norm(rf.get("title"))
        similarity = difflib.SequenceMatcher(None, lt, rt).ratio() if lt and rt else 0.0
        authors_l, authors_r = author_tokens(lf), author_tokens(rf)
        overlap = len(authors_l & authors_r) / max(1, min(len(authors_l), len(authors_r))) if authors_l and authors_r else 0.0
        signals, conflicts = [], []
        if ld and ld == rd:
            signals.append("exact_normalized_doi")
        if la and la == ra:
            signals.append("exact_arxiv_id")
        if lt and lt == rt:
            signals.append("exact_normalized_title")
        elif similarity >= 0.8:
            signals.append(f"title_similarity_{similarity:.3f}")
        if overlap:
            signals.append(f"author_overlap_{overlap:.3f}")
        if lf.get("year") and rf.get("year"):
            if lf["year"] == rf["year"]:
                signals.append("same_year")
            else:
                conflicts.append(f"year_differs:{lf['year']}vs{rf['year']}")
        if ld and rd and ld != rd:
            conflicts.append("different_doi")
        if lf.get("volume") and rf.get("volume") and lf["volume"] != rf["volume"]:
            conflicts.append("different_volume")
        if lf.get("pages") and rf.get("pages") and norm(lf["pages"]) != norm(rf["pages"]):
            conflicts.append("different_pages")
        likely_version = (left["entry_type"] in {"unpublished", "misc"} or right["entry_type"] in {"unpublished", "misc"}) and similarity >= 0.8
        same_author_year = first_author(lf) and first_author(lf) == first_author(rf) and lf.get("year") == rf.get("year")
        if not ({"exact_normalized_doi", "exact_arxiv_id"} & set(signals) or (similarity >= 0.8 and (overlap or same_author_year)) or (similarity >= 0.65 and same_author_year)):
            continue
        recommendation = "likely_same" if {"exact_normalized_doi", "exact_arxiv_id"} & set(signals) else ("review_version" if likely_version else "review_possible_duplicate")
        candidates.append({
            "id": f"D{len(candidates) + 1:04d}", "left": left["id"], "right": right["id"],
            "recommendation": recommendation, "signals": signals, "conflicts": conflicts,
            "blocking_keys": sorted(pair_blocks[(left_index, right_index)]),
            "title_similarity": round(similarity, 4), "decision_required": True,
            "note": "Candidate only; merge/reject/defer requires an explicit decision. Related versions are not automatically identical.",
        })
    return candidates


def citation_candidates(claims: list[dict[str, Any]], entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for claim in claims:
        claim_tokens = set(re.findall(r"[a-zA-Z]{4,}|[\u4e00-\u9fff]{2,}", claim["text"].lower()))
        scored = []
        for entry in entries:
            fields = entry["fields"]
            target = (fields.get("title", "") + " " + fields.get("abstract", "")).lower()
            tokens = set(re.findall(r"[a-zA-Z]{4,}|[\u4e00-\u9fff]{2,}", target))
            overlap = sorted(claim_tokens & tokens)
            if overlap:
                scored.append((len(overlap), entry["id"], overlap[:12]))
        if scored:
            result.append({
                "claim_id": claim["id"],
                "candidates": [
                    {"entry_id": entry_id, "lexical_overlap": count, "terms": terms, "semantic_support": "unverified"}
                    for count, entry_id, terms in sorted(scored, key=lambda item: (-item[0], item[1]))[:5]
                ],
            })
    return result


@dataclass
class Discovery:
    case: dict[str, Any]
    task: str
    manuscript: Path
    libraries: list[Path]
    evidence: list[Path]
    paths: list[tuple[Path, str]]


def portable_path(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return "external/" + path.name


def discover_detailed(input_dir: Path) -> Discovery:
    input_dir = input_dir.resolve()
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        raise InputError(f"Missing {case_path}")
    try:
        case = json.loads(read_utf8(case_path))
    except json.JSONDecodeError as exc:
        raise InputError(f"Invalid case.json: {exc}") from exc
    if not isinstance(case, dict):
        raise InputError("case.json must contain an object")
    task_path = input_dir / "task.md"
    task = read_utf8(task_path) if task_path.is_file() else ""
    paths: list[tuple[Path, str]] = []

    def add_path(value: Any, role: str = "") -> None:
        if isinstance(value, dict):
            role = str(value.get("role", value.get("type", role)))
            value = value.get("path", value.get("file", value.get("name")))
        if not isinstance(value, str):
            return
        path = Path(value)
        path = path if path.is_absolute() else input_dir / path
        if path.is_file():
            paths.append((path.resolve(), role))

    for key in ("manuscript", "library", "materials", "files", "artifacts", "evidence", "evidence_documents", "text_evidence"):
        value = case.get(key)
        if isinstance(value, list):
            for item in value:
                add_path(item, key)
        elif isinstance(value, dict) and key in {"materials", "evidence", "evidence_documents", "text_evidence"}:
            for child_role, item in value.items():
                add_path(item, key + ":" + child_role)
        else:
            add_path(value, key)
    materials = input_dir / "materials"
    if materials.is_dir():
        for path in sorted(materials.rglob("*")):
            if path.is_file():
                paths.append((path.resolve(), "material"))
    unique: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for path, role in paths:
        if path not in seen:
            unique.append((path, role))
            seen.add(path)
    explicit_docs = [path for path, role in unique if path.suffix.lower() in DOC_SUFFIXES and "manuscript" in role.lower()]
    if explicit_docs:
        manuscripts = list(dict.fromkeys(explicit_docs))
    else:
        manuscripts = [
            path for path, role in unique
            if path.suffix.lower() in DOC_SUFFIXES and path.name.lower() != "task.md"
            and "evidence" not in role.lower() and path != case_path
        ]
    libraries = [path for path, _role in unique if path.suffix.lower() in LIB_SUFFIXES and path.name != "case.json"]
    libraries = list(dict.fromkeys(libraries))
    if len(manuscripts) != 1:
        raise InputError(f"Expected exactly one manuscript (.md/.txt/.docx), found {[path.name for path in manuscripts]}")
    if not libraries:
        raise InputError("No .bib/.ris/.enw/CSL .json library found")
    manuscript = manuscripts[0]
    evidence = []
    for path, role in unique:
        if path in {manuscript, case_path, task_path} or path in libraries:
            continue
        declared = "evidence" in role.lower()
        material_text = role == "material" and path.suffix.lower() in {".md", ".txt"}
        if declared or material_text:
            evidence.append(path)
            if declared:
                read_utf8(path)  # Declared text evidence must be decodable at inspection time.
    return Discovery(case, task, manuscript, libraries, list(dict.fromkeys(evidence)), unique)


def discover(input_dir: Path) -> tuple[dict[str, Any], str, Path, list[Path]]:
    bundle = discover_detailed(input_dir)
    return bundle.case, bundle.task, bundle.manuscript, bundle.libraries


def build_input_manifest(
    input_dir: Path,
    case: dict[str, Any],
    task: str,
    manuscript: Path,
    libraries: list[Path],
    evidence: list[Path] | None = None,
    discovered_paths: list[tuple[Path, str]] | None = None,
) -> dict[str, Any]:
    evidence = evidence or []
    roles: dict[Path, str] = {}
    for path, role in discovered_paths or []:
        roles[path.resolve()] = role
    roles[manuscript.resolve()] = "manuscript"
    for path in libraries:
        roles[path.resolve()] = "library"
    for path in evidence:
        roles[path.resolve()] = "text_evidence"
    case_path = (input_dir / "case.json").resolve()
    task_path = (input_dir / "task.md").resolve()
    roles[case_path] = "case"
    if task_path.is_file():
        roles[task_path] = "task"
    files = []
    for path in sorted(roles, key=lambda item: (portable_path(input_dir, item), roles[item])):
        if not path.is_file():
            continue
        files.append({
            "path": portable_path(input_dir, path), "role": roles[path],
            "sha256": sha256(path), "size": path.stat().st_size,
        })
    contract = case.get("output_contract", {})
    coverage = {
        "case_json": sha256(case_path) if case_path.is_file() else digest_bytes(canonical_json(case).encode("utf-8")),
        "task_md": sha256(task_path) if task_path.is_file() else digest_bytes(task.encode("utf-8")),
        "task_present": task_path.is_file(),
        "output_contract": digest_bytes(canonical_json(contract).encode("utf-8")),
        "manuscript": sha256(manuscript),
        "libraries": {portable_path(input_dir, path): sha256(path) for path in libraries},
        "text_evidence": {portable_path(input_dir, path): sha256(path) for path in evidence},
    }
    manifest = {"manifest_version": "2.0", "files": files, "coverage": coverage}
    manifest["fingerprint"] = digest_bytes(canonical_json(manifest).encode("utf-8"))
    return manifest


def map_references(entries: list[dict[str, Any]], refs: list[dict[str, Any]]) -> tuple[dict[str, str], list[dict[str, Any]], list[str]]:
    number_map: dict[str, str] = {}
    details: list[dict[str, Any]] = []
    diagnostics: list[str] = []
    for ref in refs:
        raw = ref["text"]
        text_norm = norm(raw)
        doi_match = re.search(r"10\.\d{4,9}/[^\s.]+(?:\.[^\s.]+)*", raw, re.I)
        ref_doi = clean_doi(doi_match.group(0)) if doi_match else ""
        ref_arxiv = arxiv_id({"note": raw})
        matched = None
        candidates: list[str] = []
        method = "none"
        ambiguous = False
        if ref_doi:
            candidates = [entry["id"] for entry in entries if clean_doi(entry["fields"].get("doi")).lower() == ref_doi.lower()]
            method = "doi"
            if len(candidates) == 1:
                matched = candidates[0]
            elif len(candidates) > 1:
                ambiguous = True
        if not matched and not ambiguous and ref_arxiv:
            candidates = [entry["id"] for entry in entries if arxiv_id(entry["fields"]) == ref_arxiv]
            method = "arxiv"
            if len(candidates) == 1:
                matched = candidates[0]
            elif len(candidates) > 1:
                ambiguous = True
        if not matched and not ambiguous:
            candidates = [entry["id"] for entry in entries if re.search(r"(?<![A-Za-z0-9_])" + re.escape(entry["id"]) + r"(?![A-Za-z0-9_])", raw)]
            if candidates:
                method = "citation_key"
                if len(candidates) == 1:
                    matched = candidates[0]
                else:
                    ambiguous = True
        if not matched and not ambiguous:
            title_matches = [(len(norm(entry["fields"].get("title"))), entry["id"]) for entry in entries if norm(entry["fields"].get("title")) and norm(entry["fields"].get("title")) in text_norm]
            if title_matches:
                longest = max(length for length, _entry_id in title_matches)
                candidates = sorted(entry_id for length, entry_id in title_matches if length == longest)
                method = "unique_longest_normalized_title"
                if len(candidates) == 1:
                    matched = candidates[0]
                else:
                    ambiguous = True
        if matched:
            number_map[str(ref["number"])] = matched
            status = "matched"
        else:
            status = "unresolved_ambiguous" if ambiguous else "unresolved_no_match"
            diagnostics.append(f"Reference [{ref['number']}] {status}; candidates={candidates}; library order is never used")
        details.append({"number": ref["number"], "block_id": ref["block_id"], "status": status, "entry_id": matched, "method": method if matched or ambiguous else "none", "candidate_entry_ids": candidates})
    return number_map, details, diagnostics


def decision_fingerprint(inspection: dict[str, Any]) -> str:
    anchor = {
        "input_fingerprint": inspection.get("input_fingerprint"),
        "task": inspection.get("task"), "output_contract": inspection.get("output_contract"),
        "claims": inspection.get("claims"),
        "manuscript": inspection.get("manuscript"),
        "entries": inspection.get("entries"),
        "dedup_candidates": inspection.get("dedup_candidates"),
        "reference_number_map": inspection.get("reference_number_map"),
        "reference_mapping": inspection.get("reference_mapping"),
        "parser_failed": inspection.get("parser_failed"),
        "conversion_loss_ledger": inspection.get("conversion_loss_ledger"),
        "evidence_documents": inspection.get("evidence_documents"),
        "sources": inspection.get("sources"),
    }
    return digest_bytes(canonical_json(anchor).encode("utf-8"))


def base_inspection(
    case: dict[str, Any],
    task: str,
    manuscript: Path,
    libraries: list[Path],
    *,
    input_dir: Path | None = None,
    evidence: list[Path] | None = None,
    discovered_paths: list[tuple[Path, str]] | None = None,
) -> dict[str, Any]:
    input_dir = input_dir or manuscript.parent.parent
    evidence = evidence or []
    doc = Document.load(manuscript)
    entries: list[dict[str, Any]] = []
    diagnostics: list[str] = []
    loss_ledger: list[dict[str, Any]] = []
    parser_failed = False
    for path in libraries:
        source = portable_path(input_dir, path)
        parsed, issues = parse_library(path, source)
        if not parsed:
            raise InputError(f"Library contains no valid records: {path.name}; " + "; ".join(issues))
        entries.extend(parsed)
        diagnostics.extend(issues)
        loss_ledger.extend(getattr(issues, "records", []))
        parser_failed = parser_failed or bool(getattr(issues, "fatal", False))
    identifiers = [entry["id"] for entry in entries]
    duplicates = sorted({item for item in identifiers if identifiers.count(item) > 1})
    if duplicates:
        raise InputError(f"Duplicate citation keys across library files: {duplicates}")
    for path in evidence:
        read_utf8(path)
    manifest = build_input_manifest(input_dir, case, task, manuscript, libraries, evidence, discovered_paths)
    claims = build_claims(doc)
    refs = doc.reference_items()
    ref_number_map, reference_mapping, mapping_diagnostics = map_references(entries, refs)
    diagnostics.extend(mapping_diagnostics)
    sources = [{key: item[key] for key in ("path", "role", "sha256")} for item in manifest["files"]]
    inspection = {
        "schema_version": "2.0", "skill_version": VERSION, "case_id": case.get("case_id"),
        "task": task, "output_contract": copy.deepcopy(case.get("output_contract", {})),
        "manuscript": {"name": manuscript.name, "path": portable_path(input_dir, manuscript), "kind": doc.kind, "blocks": doc.blocks, "reference_items": refs},
        "entries": entries, "claims": claims, "citation_candidates": citation_candidates(claims, entries),
        "dedup_candidates": dedup_candidates(entries), "reference_number_map": ref_number_map,
        "reference_mapping": reference_mapping, "diagnostics": diagnostics,
        "parser_failed": parser_failed, "conversion_loss_ledger": loss_ledger,
        "evidence_documents": [{"path": portable_path(input_dir, path), "sha256": sha256(path)} for path in evidence],
        "sources": sources, "input_manifest": manifest, "input_fingerprint": manifest["fingerprint"],
    }
    inspection["decision_fingerprint"] = decision_fingerprint(inspection)
    return inspection


def inspect_case(input_dir: Path, work: Path) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    bundle = discover_detailed(input_dir)
    inspection = base_inspection(
        bundle.case, bundle.task, bundle.manuscript, bundle.libraries,
        input_dir=input_dir, evidence=bundle.evidence, discovered_paths=bundle.paths,
    )
    (work / "inspection.json").write_text(json.dumps(inspection, ensure_ascii=False, indent=2), encoding="utf-8")
    return inspection


def _unknown_keys(value: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise InputError(f"Unknown {where} fields: {unknown}")


def _required_str(obj: dict[str, Any], key: str, where: str, minimum: int = 1) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or len(value.strip()) < minimum:
        raise InputError(f"{where}.{key} must be a string of at least {minimum} nonblank characters")
    return value


def _optional_str(obj: dict[str, Any], key: str, where: str) -> str | None:
    if key not in obj:
        return None
    value = obj[key]
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{where}.{key} must be a nonblank string when present; null is invalid")
    return value


def load_decisions(path: Path, inspection: dict[str, Any]) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        decisions = json.loads(read_utf8(path))
    except json.JSONDecodeError as exc:
        raise InputError(f"Invalid decisions.json: {exc}") from exc
    if not isinstance(decisions, dict):
        raise InputError("decisions.json must be an object")
    allowed = {"citation_insertions", "citation_deletions", "block_moves", "dedup_decisions", "options", "action_dispositions"}
    _unknown_keys(decisions, allowed, "decision")
    for key in ("citation_insertions", "citation_deletions", "block_moves", "dedup_decisions"):
        if key in decisions and (not isinstance(decisions[key], list) or any(not isinstance(item, dict) for item in decisions[key])):
            raise InputError(f"{key} must be a list of objects; null is invalid")
    seen_insertions: set[str] = set()
    for index, decision in enumerate(decisions.get("citation_insertions", []), 1):
        where = f"citation_insertions[{index}]"
        _unknown_keys(decision, {"claim_id", "entry_ids", "position", "rationale", "evidence"}, where)
        claim_id = _required_str(decision, "claim_id", where)
        if claim_id in seen_insertions:
            raise InputError(f"Duplicate/conflicting insertion decisions for {claim_id}; combine entry_ids in one decision")
        seen_insertions.add(claim_id)
        ids = decision.get("entry_ids")
        if not isinstance(ids, list) or not ids or any(not isinstance(item, str) or not item.strip() for item in ids):
            raise InputError(f"{where}.entry_ids must be a nonempty list of nonblank strings")
        if len(set(ids)) != len(ids):
            raise InputError(f"{where}.entry_ids contains duplicates")
        _required_str(decision, "rationale", where, 8)
        if "position" in decision and decision["position"] not in {"before_punctuation", "after_punctuation"}:
            raise InputError(f"{where}.position must be before_punctuation or after_punctuation")
        evidence = decision.get("evidence")
        if not isinstance(evidence, dict):
            raise InputError(f"{where}.evidence must be an object")
        _unknown_keys(evidence, {"source_entry", "locator", "quote", "source_document"}, where + ".evidence")
        _required_str(evidence, "source_entry", where + ".evidence")
        _required_str(evidence, "locator", where + ".evidence")
        if "quote" not in evidence or not isinstance(evidence["quote"], str) or not evidence["quote"].strip():
            raise InputError(f"{where}.evidence.quote must be a nonempty exact string")
        _optional_str(evidence, "source_document", where + ".evidence")
    seen_deletions: set[str] = set()
    for index, decision in enumerate(decisions.get("citation_deletions", []), 1):
        where = f"citation_deletions[{index}]"
        _unknown_keys(decision, {"claim_id", "number", "entry_id", "reason"}, where)
        claim_id = _required_str(decision, "claim_id", where)
        if claim_id in seen_deletions:
            raise InputError(f"Duplicate/conflicting deletion decisions for {claim_id}")
        seen_deletions.add(claim_id)
        _required_str(decision, "reason", where)
        if "number" in decision and (isinstance(decision["number"], bool) or not isinstance(decision["number"], int) or decision["number"] < 1):
            raise InputError(f"{where}.number must be a positive integer; null is invalid")
        _optional_str(decision, "entry_id", where)
    seen_moves: set[str] = set()
    for index, decision in enumerate(decisions.get("block_moves", []), 1):
        where = f"block_moves[{index}]"
        _unknown_keys(decision, {"block_id", "before_block_id", "after_block_id", "reason"}, where)
        block_id = _required_str(decision, "block_id", where)
        if block_id in seen_moves:
            raise InputError(f"Duplicate/conflicting move decisions for {block_id}")
        seen_moves.add(block_id)
        before = _optional_str(decision, "before_block_id", where)
        after = _optional_str(decision, "after_block_id", where)
        if (before is None) == (after is None):
            raise InputError(f"{where} requires exactly one non-null move target: before_block_id xor after_block_id")
        if block_id in {before, after}:
            raise InputError(f"{where} cannot target itself")
        _required_str(decision, "reason", where)
    seen_candidates: set[str] = set()
    removed_entries: dict[str, str] = {}
    kept_entries: dict[str, str] = {}
    for index, decision in enumerate(decisions.get("dedup_decisions", []), 1):
        where = f"dedup_decisions[{index}]"
        _unknown_keys(decision, {"candidate_id", "action", "keep", "remove", "reason"}, where)
        candidate_id = _required_str(decision, "candidate_id", where)
        if candidate_id in seen_candidates:
            raise InputError(f"Duplicate/conflicting dedup decisions for {candidate_id}")
        seen_candidates.add(candidate_id)
        action = _required_str(decision, "action", where)
        if action not in {"merge", "reject", "defer"}:
            raise InputError(f"{where}.action must be merge, reject or defer")
        _required_str(decision, "reason", where, 4)
        if action == "merge":
            keep = _required_str(decision, "keep", where)
            remove = _required_str(decision, "remove", where)
            if keep == remove:
                raise InputError(f"{where} keep and remove must differ")
            if remove in removed_entries or remove in kept_entries or keep in removed_entries:
                raise InputError(f"Chained/conflicting merges involving {keep}/{remove} are not allowed")
            removed_entries[remove] = candidate_id
            kept_entries[keep] = candidate_id
        elif "keep" in decision or "remove" in decision:
            raise InputError(f"{where}.keep/remove are valid only for merge and cannot be null")
    options = decisions.get("options", {})
    if not isinstance(options, dict):
        raise InputError("options must be an object; null is invalid")
    _unknown_keys(options, {"bibliography_scope", "citation_style", "reference_format", "require_doi", "office_preview", "verification_deadline_seconds"}, "options")
    if options.get("bibliography_scope", "cited") not in {"cited", "all"}:
        raise InputError("options.bibliography_scope must be cited or all")
    if options.get("citation_style", "bracket") not in {"bracket", "superscript", "author_date"}:
        raise InputError("options.citation_style must be bracket, superscript or author_date")
    if options.get("reference_format", "gbt7714") not in {"gbt7714", "apa7"}:
        raise InputError("options.reference_format must be gbt7714 or apa7")
    for key in ("require_doi", "office_preview"):
        if key in options and not isinstance(options[key], bool):
            raise InputError(f"options.{key} must be boolean; null is invalid")
    if "verification_deadline_seconds" in options:
        deadline = options["verification_deadline_seconds"]
        if isinstance(deadline, bool) or not isinstance(deadline, (int, float)) or not 1 <= deadline <= 120:
            raise InputError("options.verification_deadline_seconds must be a number between 1 and 120")
    dispositions = decisions.get("action_dispositions", {})
    if not isinstance(dispositions, dict):
        raise InputError("action_dispositions must be an object keyed by action; null is invalid")
    unknown_actions = sorted(set(dispositions) - set(ACTIONS))
    if unknown_actions:
        raise InputError(f"Unknown action_dispositions actions: {unknown_actions}")
    for action, disposition in dispositions.items():
        if not isinstance(disposition, dict):
            raise InputError(f"action_dispositions.{action} must be an object")
        _unknown_keys(disposition, {"status", "reason"}, f"action_dispositions.{action}")
        if disposition.get("status") not in {"completed", "not_applicable", "blocked", "failed"}:
            raise InputError(f"action_dispositions.{action}.status must be completed, not_applicable, blocked or failed")
        _required_str(disposition, "reason", f"action_dispositions.{action}")
    return decisions


def expand_numbers(content: str) -> list[int]:
    numbers = []
    for part in re.split(r"[,，;；]", content):
        part = part.strip()
        match = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", part)
        if match:
            first, last = map(int, match.groups())
            numbers.extend(range(first, last + 1) if first <= last else [first, last])
        elif part.isdigit():
            numbers.append(int(part))
    return numbers


def format_citation(numbers: Iterable[int], style: str = "bracket") -> str:
    ordered = sorted(set(numbers))
    groups: list[list[int]] = []
    for number in ordered:
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    parts = [str(group[0]) if len(group) == 1 else (f"{group[0]},{group[1]}" if len(group) == 2 else f"{group[0]}-{group[-1]}") for group in groups]
    text = "[" + ",".join(parts) + "]"
    return f"<sup>{text}</sup>" if style == "superscript" else text


def format_authors(value: str, apa: bool = False) -> str:
    authors = [author.strip() for author in re.split(r"(?:\s+and\s+|;)", value, flags=re.I) if author.strip()]
    if not apa:
        return ", ".join(authors)
    rendered = []
    for author in authors:
        if "," in author:
            family, given = [part.strip() for part in author.split(",", 1)]
            initials = " ".join(part[0].upper() + "." for part in re.findall(r"[A-Za-z]+", given) if part)
            rendered.append((family + ", " + initials).strip())
        else:
            family = author_family(author)
            given = author[:author.rfind(family)].strip() if family and author.endswith(family) else ""
            initials = " ".join(part[0].upper() + "." for part in re.findall(r"[A-Za-z]+", given) if part)
            rendered.append((family + (", " + initials if initials else "")) if family else author)
    if len(rendered) > 1:
        return ", ".join(rendered[:-1]) + ", & " + rendered[-1]
    return "".join(rendered)


def format_reference(entry: dict[str, Any], style: str) -> str:
    fields = entry["fields"]
    authors = format_authors(fields.get("author", ""), style == "apa7")
    title, year = fields.get("title", "[title missing]"), fields.get("year", "[year missing]")
    doi = clean_doi(fields.get("doi"))
    journal = fields.get("journal", fields.get("booktitle", ""))
    if style == "apa7":
        text = f"{authors + '. ' if authors else ''}({year}). {title}."
        if journal:
            text += f" {journal}"
        if fields.get("volume"):
            text += f", {fields['volume']}"
        if fields.get("number"):
            text += f"({fields['number']})"
        if fields.get("pages"):
            text += f", {fields['pages'].replace('--', '–')}"
        text += "."
        if doi:
            text += f" https://doi.org/{doi}"
        elif fields.get("url"):
            text += f" {fields['url']}"
        return re.sub(r"\.\.", ".", text)
    kind = {"article": "J", "book": "M", "inproceedings": "C", "incollection": "G", "phdthesis": "D", "mastersthesis": "D", "techreport": "R", "unpublished": "EB/OL"}.get(entry["entry_type"], "Z")
    text = f"{authors + '. ' if authors else ''}{title}[{kind}]."
    if entry["entry_type"] == "inproceedings" and journal:
        text += f"//{journal}."
    elif journal:
        text += f" {journal}."
    if year:
        text += f" {year}"
    if fields.get("volume"):
        text += f", {fields['volume']}"
    if fields.get("number"):
        text += f"({fields['number']})"
    if fields.get("pages"):
        text += f": {fields['pages'].replace('--', '-')}"
    text += "."
    if fields.get("publisher"):
        text += f" {fields['publisher']}."
    if doi:
        text += f" DOI: {doi}."
    elif fields.get("url"):
        text += f" {fields['url']}."
    return re.sub(r"\.\.", ".", text)


def bibtex_value(value: str) -> str:
    return "{" + value.replace("\n", " ") + "}"


def to_bibtex(entries: list[dict[str, Any]]) -> str:
    chunks = []
    for entry in entries:
        fields = "".join(f"  {key} = {bibtex_value(value)},\n" for key, value in sorted(entry["fields"].items()))
        chunks.append(f"@{entry['entry_type']}{{{entry['id']},\n{fields}}}")
    return "\n\n".join(chunks) + ("\n" if chunks else "")


def to_ris(entries: list[dict[str, Any]]) -> str:
    types = {"article": "JOUR", "book": "BOOK", "inproceedings": "CPAPER", "incollection": "CHAP", "phdthesis": "THES", "mastersthesis": "THES", "techreport": "RPRT", "unpublished": "UNPB"}
    lines = []
    for entry in entries:
        fields = entry["fields"]
        lines.append(f"TY  - {types.get(entry['entry_type'], 'GEN')}")
        if fields.get("title"):
            lines.append(f"TI  - {fields['title']}")
        for author in re.split(r"(?:\s+and\s+|;)", fields.get("author", ""), flags=re.I):
            if author.strip():
                lines.append(f"AU  - {author.strip()}")
        for key, tag in [("year", "PY"), ("journal", "JO"), ("volume", "VL"), ("number", "IS"), ("doi", "DO"), ("url", "UR"), ("abstract", "AB"), ("publisher", "PB"), ("note", "N1")]:
            if fields.get(key):
                lines.append(f"{tag}  - {fields[key]}")
        if fields.get("pages"):
            pages = re.split(r"--|–", fields["pages"], maxsplit=1)
            lines.append(f"SP  - {pages[0]}")
            if len(pages) > 1:
                lines.append(f"EP  - {pages[1]}")
        lines.extend(["ER  - ", ""])
    return "\n".join(lines)


def _safe_output_location(input_dir: Path, output: Path, sources: list[Path]) -> None:
    output = output.resolve()
    if output == input_dir.resolve():
        raise InputError("Output directory must not be the input directory")
    for source in sources:
        resolved = source.resolve()
        if output == resolved or output in resolved.parents:
            raise InputError("Output directory must not contain or replace an input source")


def prepare_output(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    for name in MANAGED_ROOT_FILES:
        path = output / name
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.exists() and path.is_dir():
            raise InputError(f"Managed output path is unexpectedly a directory: {name}")
    audit = output / "audit"
    if audit.is_dir() and not audit.is_symlink():
        shutil.rmtree(audit)
    elif audit.is_symlink() or audit.is_file():
        audit.unlink()


def copy_snapshots(
    output: Path,
    manuscript: Path,
    libraries: list[Path],
    work: Path,
    extras: list[Path] | None = None,
) -> set[str]:
    snapshot = output / "audit" / "snapshots"
    snapshot.mkdir(parents=True, exist_ok=True)
    managed: set[str] = set()
    ordered = [manuscript] + libraries + (extras or [])
    for index, path in enumerate(ordered, 1):
        if not path.is_file():
            continue
        destination = snapshot / path.name
        if destination.exists():
            destination = snapshot / f"{index:02d}-{path.name}"
        shutil.copy2(path, destination)
        managed.add(destination.relative_to(output).as_posix())
    for name in ("inspection.json", "decisions.json"):
        path = work / name
        if path.is_file():
            destination = output / "audit" / name
            shutil.copy2(path, destination)
            managed.add(destination.relative_to(output).as_posix())
    return managed


def _crossref_metadata(message: dict[str, Any]) -> dict[str, Any]:
    def first(key: str) -> str:
        value = message.get(key)
        if isinstance(value, list):
            return str(value[0]) if value else ""
        return str(value or "")

    year = ""
    for key in ("published", "issued", "published-print", "published-online"):
        value = message.get(key)
        parts = value.get("date-parts", []) if isinstance(value, dict) else []
        if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
            year = str(parts[0][0])
            break
    authors = []
    raw_authors = message.get("author", [])
    if isinstance(raw_authors, list):
        for author in raw_authors:
            if isinstance(author, dict):
                name = author.get("literal") or ", ".join(str(author.get(key, "")) for key in ("family", "given") if author.get(key))
                if name:
                    authors.append(str(name))
    return {
        "DOI": clean_doi(message.get("DOI")), "title": first("title"),
        "author": " and ".join(authors), "year": year,
        "container": first("container-title"), "volume": str(message.get("volume") or ""),
        "issue": str(message.get("issue") or ""), "pages": first("page"),
    }


def _compare_metadata(local: dict[str, str], returned: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    pairs = {
        "doi": (clean_doi(local.get("doi")), returned.get("DOI", "")),
        "title": (local.get("title", ""), returned.get("title", "")),
        "author": (local.get("author", ""), returned.get("author", "")),
        "year": (local.get("year", ""), returned.get("year", "")),
        "container": (local.get("journal", local.get("booktitle", "")), returned.get("container", "")),
        "volume": (local.get("volume", ""), returned.get("volume", "")),
        "issue": (local.get("number", ""), returned.get("issue", "")),
        "pages": (local.get("pages", ""), returned.get("pages", "")),
    }
    comparisons, mismatches = [], []
    for field_name, (left, right) in pairs.items():
        left, right = str(left or ""), str(right or "")
        if not left or not right:
            comparisons.append({"field": field_name, "local": left or None, "crossref": right or None, "status": "not_compared_missing_value"})
            continue
        if field_name == "title":
            similarity = difflib.SequenceMatcher(None, norm(left), norm(right)).ratio()
            match = norm(left) == norm(right) or similarity >= 0.9
            detail: dict[str, Any] = {"similarity": round(similarity, 4)}
        elif field_name == "author":
            left_families = [norm(author_family(item)) for item in re.split(r"(?:\s+and\s+|;)", left, flags=re.I) if item.strip()]
            right_families = [norm(author_family(item)) for item in re.split(r"(?:\s+and\s+|;)", right, flags=re.I) if item.strip()]
            overlap = len(set(left_families) & set(right_families)) / max(1, min(len(set(left_families)), len(set(right_families))))
            match = bool(left_families and right_families and left_families[0] == right_families[0] and overlap >= 0.5)
            detail = {"family_overlap": round(overlap, 4)}
        elif field_name == "doi":
            match, detail = left.lower() == right.lower(), {}
        else:
            match, detail = norm(left) == norm(right), {}
        record = {"field": field_name, "local": left, "crossref": right, "status": "match" if match else "mismatch", **detail}
        comparisons.append(record)
        if not match:
            mismatches.append(field_name)
    return comparisons, mismatches


def verify_sources(entries: list[dict[str, Any]], online: bool, deadline_seconds: float = 45.0) -> list[dict[str, Any]]:
    """Offline by default; one monotonic deadline bounds all optional requests."""
    reports = []
    deadline = time.monotonic() + float(deadline_seconds)
    for entry in entries:
        fields = entry["fields"]
        doi = clean_doi(fields.get("doi"))
        url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="") if doi else None
        report: dict[str, Any] = {
            "entry_id": entry["id"], "doi": doi or None, "status": "not_checked",
            "metadata_match": None, "checks": [], "comparisons": [],
            "registry": "Crossref" if doi else None, "query_url": url,
            "retrieval_timestamp": None, "raw_response_sha256": None,
        }
        if not doi:
            report.update(status="missing_doi", checks=["No DOI supplied; absence does not imply a fabricated or nonexistent source"])
        elif not DOI_RE.match(doi):
            report.update(status="invalid_doi_syntax")
        elif not online:
            report.update(status="syntax_valid_not_online_verified", checks=["DOI syntax only; existence and metadata not checked"])
        elif time.monotonic() >= deadline:
            report.update(status="not_checked_deadline", checks=["Per-run online verification deadline exhausted; entry left unchecked"])
        else:
            try:
                remaining = max(0.05, deadline - time.monotonic())
                request = urllib.request.Request(url, headers={"User-Agent": "ReferenceCitationManager/2.0 (metadata verification)"})
                with urllib.request.urlopen(request, timeout=min(8.0, remaining)) as response:
                    raw = response.read(4 * 1024 * 1024 + 1)
                    http_status = getattr(response, "status", None)
                report["retrieval_timestamp"] = _datetime.datetime.now(_datetime.timezone.utc).isoformat()
                report["raw_response_sha256"] = digest_bytes(raw)
                if len(raw) > 4 * 1024 * 1024:
                    raise ValueError("Crossref response exceeded 4 MiB limit")
                if http_status not in {None, 200} or not raw.strip():
                    raise ValueError(f"Empty or non-200 Crossref payload (HTTP {http_status})")
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError(f"Malformed Crossref JSON: {exc}") from exc
                if not isinstance(payload, dict) or not isinstance(payload.get("message"), dict) or not payload["message"]:
                    raise ValueError("Crossref payload has no nonempty message object")
                message = payload["message"]
                returned = _crossref_metadata(message)
                if not returned["DOI"] or not (returned["title"] or returned["author"] or returned["year"]):
                    raise ValueError("Crossref message lacks usable DOI and bibliographic metadata")
                comparisons, mismatches = _compare_metadata(fields, returned)
                report.update(
                    status="metadata_mismatch" if mismatches else "verified_online",
                    metadata_match=not mismatches, comparisons=comparisons,
                    checks=["Metadata fields differ: " + ", ".join(mismatches)] if mismatches else [],
                    crossref=returned,
                )
            except urllib.error.HTTPError as exc:
                raw = b""
                try:
                    raw = exc.read(1024 * 1024)
                except Exception:
                    pass
                report["retrieval_timestamp"] = _datetime.datetime.now(_datetime.timezone.utc).isoformat()
                report["raw_response_sha256"] = digest_bytes(raw)
                if exc.code == 404:
                    report.update(status="not_in_crossref", checks=["Crossref HTTP 404: not_in_crossref; this is not proof that the source does not exist"])
                else:
                    report.update(status="online_unavailable", checks=[f"Crossref HTTP {exc.code}; verification unavailable"])
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError, AttributeError) as exc:
                if report["retrieval_timestamp"] is None:
                    report["retrieval_timestamp"] = _datetime.datetime.now(_datetime.timezone.utc).isoformat()
                report.update(status="verification_error" if "payload" in str(exc).lower() or "crossref" in str(exc).lower() or "json" in str(exc).lower() else "online_unavailable", checks=[f"{type(exc).__name__}: {str(exc)[:300]}"])
        reports.append(report)
    return reports


def consistency_audit(
    text: str,
    entries: list[dict[str, Any]],
    ref_lines: list[str],
    claims: list[dict[str, Any]],
    unresolved_decisions: list[str],
    allow_uncited: bool = False,
    reference_format: str = "gbt7714",
) -> list[dict[str, Any]]:
    diagnostics = []
    if reference_format != "apa7":
        numbers = []
        for match in CITE_RE.finditer(text):
            numbers.extend(expand_numbers(match.group(1)))
        expected = list(range(1, len(ref_lines) + 1))
        if any(number not in expected for number in numbers) or (numbers and not allow_uncited and set(numbers) != set(expected)):
            diagnostics.append({"code": "dangling_or_uncited_number", "detail": f"cited={sorted(set(numbers))}, references={expected}"})
        actual_ref_numbers = [int(match.group(1) or match.group(2)) for line in ref_lines if (match := REF_ITEM_RE.match(line))]
        if actual_ref_numbers != expected:
            diagnostics.append({"code": "noncontiguous_references", "detail": str(expected)})
    else:
        if KEY_CITE_RE.search(text):
            diagnostics.append({"code": "unresolved_author_date_citation", "detail": "Unconverted [@key] citation remains"})
        if any(REF_ITEM_RE.match(line) for line in ref_lines):
            diagnostics.append({"code": "numbered_apa_reference", "detail": "APA7 references must be alphabetical and unnumbered"})
    for entry in entries:
        fields = entry["fields"]
        for key in ("title", "author", "year"):
            if not fields.get(key):
                diagnostics.append({"code": "missing_" + key, "entry_id": entry["id"]})
    for item in unresolved_decisions:
        diagnostics.append({"code": "unresolved_decision", "detail": item})
    return diagnostics


def infer_required_actions(task: str, contract: dict[str, Any]) -> list[str]:
    if "required_actions" in contract:
        required = contract["required_actions"]
        if not isinstance(required, list) or any(not isinstance(item, str) for item in required):
            raise InputError("output_contract.required_actions must be a list of action names")
        unknown = sorted(set(required) - set(ACTIONS))
        if unknown:
            raise InputError(f"Unknown required_actions: {unknown}")
        if len(set(required)) != len(required):
            raise InputError("output_contract.required_actions contains duplicates")
        return list(required)
    patterns = {
        "citation_insertion": r"插入.{0,8}(?:引文|引用|文献)|添加.{0,8}(?:引文|引用)|补充.{0,6}(?:引文|引用)|句末.{0,4}引用|\bcitation insertion\b|\b(?:insert|add)\b.{0,20}\b(?:citations?|references?)\b",
        "renumbering": r"重编号|重新编号|连锁改号|调序|移到|移动|调换|删除.{0,8}(?:引文|引用)|\brenumber(?:ing)?\b|\breorder\b",
        "dedup": r"去重|重复条目|合并预印本|归并|\bdedup(?:licat(?:e|ion))?\b|\bduplicate(?:s|d)?\b.{0,20}\b(?:entries|references|records)\b|\bmerge\b.{0,20}\b(?:entries|references|duplicates)\b",
        "format_conversion": r"格式转换|转换为|转成|\bformat conversion\b|APA\s*7|GB/T|BibTeX|\bRIS\b|EndNote|\bCSL\b",
        "source_verification": r"来源核验|真实性核验|在线核验|Crossref|\bsource verification\b|\bmetadata verification\b|\bverify\b.{0,20}\b(?:sources?|references?|metadata)\b",
        "consistency_audit": r"一致性(?:检查|审计)|全文检查|断号|悬空|孤立引用|\bconsistency (?:check|audit)\b|\bfull[- ]text audit\b",
    }
    return [action for action in ACTIONS if re.search(patterns[action], task, re.I | re.S)]


def build_coverage(
    required: list[str],
    decisions: dict[str, Any],
    reports: list[dict[str, Any]],
    verify_online: bool,
    parser_failed: bool,
    output_losses: list[dict[str, Any]],
    consistency: list[dict[str, Any]],
    reference_count: int,
) -> dict[str, Any]:
    insertions = len(decisions.get("citation_insertions", []))
    candidate_ids = {item["candidate_id"] for item in decisions.get("dedup_decisions", [])}
    all_candidates = set(decisions.get("_all_candidate_ids", []))
    decided = len(decisions.get("dedup_decisions", []))
    deferred = sum(item.get("action") == "defer" for item in decisions.get("dedup_decisions", []))
    automatic: dict[str, dict[str, str]] = {}
    automatic["citation_insertion"] = {
        "status": "completed" if insertions else ("blocked" if "citation_insertion" in required else "not_applicable"),
        "reason": f"Validated and applied {insertions} evidence-bearing insertion decision(s)" if insertions else "No insertion decision was applied",
    }
    automatic["renumbering"] = {
        "status": "completed" if reference_count or not decisions.get("_no_op", False) else ("blocked" if "renumbering" in required else "not_applicable"),
        "reason": "Recomputed citation order/reference section from the moved and edited block graph" if reference_count else "No reference entries were available to renumber",
    }
    if not all_candidates:
        automatic["dedup"] = {"status": "not_applicable", "reason": "Deterministic DOI/arXiv/title/author/year blocking produced no candidate pairs"}
    elif decided == len(all_candidates) and not deferred:
        automatic["dedup"] = {"status": "completed", "reason": f"All {len(all_candidates)} candidate pairs have explicit merge/reject decisions"}
    else:
        automatic["dedup"] = {"status": "blocked", "reason": f"{len(all_candidates - candidate_ids)} undecided and {deferred} deferred candidate pair(s) remain"}
    automatic["format_conversion"] = {
        "status": "failed" if parser_failed or output_losses else "completed",
        "reason": "Malformed input or conversion losses affect cited/output entries" if parser_failed or output_losses else "BibTeX and RIS renditions were generated from the audited entry set",
    }
    if verify_online:
        bad = [report for report in reports if report["status"] != "verified_online"]
        automatic["source_verification"] = {
            "status": "failed" if bad else ("blocked" if not reports else "completed"),
            "reason": (f"{len(bad)} requested verification(s) failed, unavailable, mismatched or unchecked" if bad else ("No entries were available for requested verification" if not reports else "All DOI-bearing entries matched usable Crossref metadata")),
        }
    else:
        automatic["source_verification"] = {
            "status": "blocked" if "source_verification" in required else "not_applicable",
            "reason": "Offline run: DOI syntax was checked, but registry existence/metadata remain unchecked",
        }
    critical = [item for item in consistency if item.get("code") in {"dangling_or_uncited_number", "noncontiguous_references", "unresolved_author_date_citation", "numbered_apa_reference"}]
    automatic["consistency_audit"] = {
        "status": "failed" if critical else "completed",
        "reason": f"Full-text audit produced {len(critical)} critical diagnostic(s)" if critical else "Full-text citation/reference and required-field audit completed",
    }
    dispositions = decisions.get("action_dispositions", {})
    coverage_actions = {}
    for action in ACTIONS:
        observed = automatic[action]
        final = dict(observed)
        final.update({"required": action in required, "disposition_source": "automatic", "observed_status": observed["status"]})
        if action in dispositions:
            supplied = dispositions[action]
            if supplied["status"] == "completed" and observed["status"] in {"blocked", "failed"}:
                final.update(status="failed", reason="Disposition claims completed but mechanical observation is " + observed["status"] + ": " + observed["reason"], disposition_source="decision_conflict")
            elif supplied["status"] == "not_applicable" and observed["status"] == "completed" and ((action == "citation_insertion" and insertions) or (action == "dedup" and decided)):
                final.update(status="failed", reason="not_applicable conflicts with performed work", disposition_source="decision_conflict")
            else:
                final.update(status=supplied["status"], reason=supplied["reason"], disposition_source="decision")
        coverage_actions[action] = final
    unaddressed = [action for action in required if coverage_actions[action]["status"] in {"blocked", "failed"}]
    return {"required_actions": required, "actions": coverage_actions, "unaddressed_required_actions": unaddressed}


def _identity_index(blocks: list[dict[str, Any]], target: dict[str, Any]) -> int:
    for index, block in enumerate(blocks):
        if block is target:
            return index
    raise InputError("Internal block is no longer attached to the manuscript")


def _heading_level(text: str) -> int | None:
    match = re.match(r"^\s*(#{1,6})\s+", text)
    return len(match.group(1)) if match else None


def _block_heading_level(block: dict[str, Any]) -> int | None:
    level = block.get("heading_level")
    if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= 6:
        return level
    return _heading_level(block["text"])


def _heading_section(blocks: list[dict[str, Any]], index: int) -> tuple[int, int] | None:
    level = _block_heading_level(blocks[index])
    if level is None:
        return None
    end = len(blocks)
    for cursor in range(index + 1, len(blocks)):
        next_level = _block_heading_level(blocks[cursor])
        if next_level is not None and next_level <= level:
            end = cursor
            break
    return index, end


def _containing_section(blocks: list[dict[str, Any]], index: int) -> str:
    current = "<preamble>"
    for cursor in range(index + 1):
        if _block_heading_level(blocks[cursor]) is not None:
            current = blocks[cursor]["id"]
    return current


def apply_block_moves(doc: Document, moves: list[dict[str, Any]]) -> list[dict[str, Any]]:
    plans = []
    original_appendices = {block["id"] for block in doc.blocks if APPENDIX_RE.match(block["text"])}
    for move in moves:
        doc.find_references()
        block_by_id = {block["id"]: block for block in doc.blocks}
        block = block_by_id.get(move["block_id"])
        if not block:
            raise InputError(f"Unknown or stale block_id: {move.get('block_id')}")
        protected = {item["id"] for item in doc.blocks[doc.ref_start:doc.ref_end]} if doc.ref_start is not None else set()
        old_index = _identity_index(doc.blocks, block)
        section = _heading_section(doc.blocks, old_index)
        start, end = section if section else (old_index, old_index + 1)
        moving = doc.blocks[start:end]
        if any(item["id"] in protected for item in moving):
            raise InputError("Reference-section blocks (or a heading containing them) cannot be moved")
        target_key = "before_block_id" if move.get("before_block_id") else "after_block_id"
        target_id = move[target_key]
        target = block_by_id.get(target_id)
        if not target:
            raise InputError(f"Unknown or stale block move target: {target_id}")
        if target in moving:
            raise InputError("A heading section cannot be moved relative to a block inside itself")
        target_index = _identity_index(doc.blocks, target)
        if target["id"] in protected:
            raise InputError("Cannot move a body block into the generated reference section")
        if section is None and (_block_heading_level(target) is not None or _containing_section(doc.blocks, old_index) != _containing_section(doc.blocks, target_index)):
            raise InputError("A non-heading block move across Markdown sections or a section boundary is unsafe; move the heading section or provide an explicit revised manuscript")
        effective_target = target
        if section is not None and target_key == "after_block_id":
            target_section = _heading_section(doc.blocks, target_index)
            if target_section:
                effective_target = doc.blocks[target_section[1] - 1]
        moving_ids = [item["id"] for item in moving]
        del doc.blocks[start:end]
        target = next((item for item in doc.blocks if item["id"] == target_id), None)
        effective_target = next((item for item in doc.blocks if item["id"] == effective_target["id"]), None)
        if target is None or effective_target is None:
            raise InputError("Move target disappeared while expanding a heading section")
        anchor = effective_target if target_key == "after_block_id" else target
        insertion = _identity_index(doc.blocks, anchor) + (1 if target_key == "after_block_id" else 0)
        doc.blocks[insertion:insertion] = moving
        doc.find_references()
        if not original_appendices.issubset({item["id"] for item in doc.blocks}):
            raise InputError("Block move would remove an appendix heading")
        plans.append({
            "action": "block_move", "block_id": move["block_id"], "block_ids": moving_ids,
            "before_block_id": move.get("before_block_id"), "after_block_id": move.get("after_block_id"),
            "effective_target_id": anchor["id"], "heading_section_move": section is not None,
            "reason": move["reason"],
        })
    doc.find_references()
    return plans


def _validate_evidence(
    evidence: dict[str, Any],
    inserted_ids: list[str],
    aliases: dict[str, str],
    inspection_entries: dict[str, dict[str, Any]],
    evidence_documents: dict[str, Path],
    input_dir: Path,
) -> dict[str, Any]:
    raw_source = evidence["source_entry"]
    source_id = aliases.get(raw_source, raw_source)
    if source_id not in inserted_ids or raw_source not in inspection_entries:
        raise InputError("evidence.source_entry must be an inspected entry and one of the inserted entries")
    quote = evidence["quote"]
    locator = evidence["locator"]
    fields = inspection_entries[raw_source]["fields"]
    field_name = locator[6:] if locator.startswith("field:") else locator
    if not evidence.get("source_document") and field_name in {"title", "abstract", "note"}:
        haystack = fields.get(field_name, "")
        offset = haystack.find(quote)
        if offset < 0:
            raise InputError(f"Evidence quote does not exactly match {raw_source}.{field_name}")
        return {
            "source_entry": raw_source, "locator": field_name, "quote": quote,
            "match": {"kind": "entry_field", "entry_id": raw_source, "field": field_name, "start": offset, "end": offset + len(quote), "exact": True},
            "semantic_support": "agent_asserted; exact quote matching is not semantic verification",
        }
    document_name = evidence.get("source_document")
    if not document_name:
        document_name = re.sub(r"^(?:document|file)\s*=\s*", "", locator)
        document_name = document_name.split("#", 1)[0]
        # Permit 'relative/path.txt: section 2' without accepting absolute paths.
        if ":" in document_name:
            document_name = document_name.split(":", 1)[0]
    document_name = document_name.strip()
    if Path(document_name).is_absolute():
        raise InputError("Evidence document locators must be relative/portable, not absolute")
    matched_path = None
    for manifest_name, path in evidence_documents.items():
        if document_name in {manifest_name, Path(manifest_name).name, path.name}:
            if matched_path is not None and matched_path != path:
                raise InputError(f"Ambiguous evidence document locator: {document_name}")
            matched_path = path
    if matched_path is None:
        raise InputError(f"Evidence locator is not title/abstract/note or a declared manifest evidence document: {document_name}")
    haystack = read_utf8(matched_path)
    offset = haystack.find(quote)
    if offset < 0:
        raise InputError(f"Evidence quote does not exactly match declared document {portable_path(input_dir, matched_path)}")
    return {
        "source_entry": raw_source, "locator": locator, "quote": quote,
        "source_document": portable_path(input_dir, matched_path),
        "match": {"kind": "evidence_document", "path": portable_path(input_dir, matched_path), "sha256": sha256(matched_path), "start": offset, "end": offset + len(quote), "exact": True},
        "semantic_support": "agent_asserted; exact quote matching is not semantic verification",
    }


def _apa_label(entry: dict[str, Any], year_suffixes: dict[str, str]) -> str:
    fields = entry["fields"]
    authors = [item.strip() for item in re.split(r"(?:\s+and\s+|;)", fields.get("author", ""), flags=re.I) if item.strip()]
    year = fields.get("year", "")
    if not authors or not year:
        raise InputError(f"APA7 author-date conversion requires author and year for cited entry {entry['id']}; refusing numeric APA mislabeling")
    families = [author_family(author) for author in authors]
    if len(families) == 1:
        author_text = families[0]
    elif len(families) == 2:
        author_text = families[0] + " & " + families[1]
    else:
        author_text = families[0] + " et al."
    return f"{author_text}, {year}{year_suffixes.get(entry['id'], '')}"


def _format_key_run(ids: list[str], style: str, number_map: dict[str, int], by_id: dict[str, dict[str, Any]], year_suffixes: dict[str, str]) -> str:
    if style in {"bracket", "superscript"}:
        return format_citation([number_map[item] for item in ids], style)
    labels = sorted({_apa_label(by_id[item], year_suffixes) for item in ids})
    return "(" + "; ".join(labels) + ")"


def _replace_key_runs(text: str, style: str, number_map: dict[str, int], by_id: dict[str, dict[str, Any]], year_suffixes: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        ids = KEY_CITE_RE.findall(match.group(0))
        return _format_key_run(ids, style, number_map, by_id, year_suffixes)
    return re.sub(r"(?:\[@[A-Za-z0-9_:.+\-/]+\])+", replace, text)


def _allocate_text_nodes(old_texts: list[str], new_text: str) -> list[str] | None:
    """Allocate edits to existing w:t nodes without deleting runs or objects."""
    if not old_texts:
        return [new_text]
    old_text = "".join(old_texts)
    starts, cursor = [], 0
    for value in old_texts:
        starts.append(cursor)
        cursor += len(value)
    pieces = ["" for _value in old_texts]

    def node_at(position: int) -> int:
        for index in range(len(old_texts) - 1, -1, -1):
            if starts[index] <= position:
                return index
        return 0

    matcher = difflib.SequenceMatcher(None, old_text, new_text, autojunk=False)
    for operation, i1, i2, j1, j2 in matcher.get_opcodes():
        if operation == "equal":
            for index, value in enumerate(old_texts):
                left, right = starts[index], starts[index] + len(value)
                overlap_left, overlap_right = max(i1, left), min(i2, right)
                if overlap_left < overlap_right:
                    offset = overlap_left - i1
                    pieces[index] += new_text[j1 + offset:j1 + offset + overlap_right - overlap_left]
        elif operation == "replace":
            pieces[node_at(i1 if i1 < len(old_text) else max(0, len(old_text) - 1))] += new_text[j1:j2]
        elif operation == "insert":
            position = i1 if i1 == 0 else i1 - 1
            pieces[node_at(position)] += new_text[j1:j2]
    if "".join(pieces) != new_text:
        return None
    return pieces


def _parent_map(root: Any) -> dict[Any, Any]:
    return {child: parent for parent in root.iter() for child in list(parent)}


def _new_paragraph(value: str, ppr: Any = None) -> Any:
    paragraph = ET.Element(f"{{{W_NS}}}p")
    if ppr is not None:
        paragraph.append(copy.deepcopy(ppr))
    run = ET.SubElement(paragraph, f"{{{W_NS}}}r")
    text = ET.SubElement(run, f"{{{W_NS}}}t")
    text.text = value
    if value[:1].isspace() or value[-1:].isspace():
        text.set(XML_SPACE, "preserve")
    return paragraph


def _serialize_docx(
    doc: Document,
    manuscript: Path,
    output: Path,
    original_text: dict[str, str],
    original_ref_ids: list[str],
    move_plans: list[dict[str, Any]],
    ref_lines: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Edit only changed paragraphs; retain untouched node identity/structure."""
    ET.register_namespace("w", W_NS)
    original_paragraphs = list(doc.paragraphs)
    paragraph_by_id = {f"B{index:04d}": paragraph for index, paragraph in enumerate(original_paragraphs, 1)}
    unchanged_xml = {block_id: ET.tostring(paragraph) for block_id, paragraph in paragraph_by_id.items()}
    final_by_id = {block["id"]: block for block in doc.blocks}
    audit: list[dict[str, Any]] = []
    uncertainty: list[dict[str, Any]] = []
    complex_tags = {"drawing", "pict", "object", "fldChar", "instrText", "footnoteReference", "endnoteReference", "tab", "br", "del", "ins", "sdt", "txbxContent"}
    for block_id, block in final_by_id.items():
        paragraph = paragraph_by_id.get(block_id)
        if paragraph is None or block["text"] == original_text.get(block_id):
            continue
        text_nodes = paragraph.findall(".//w:t", {"w": W_NS})
        old_texts = [node.text or "" for node in text_nodes]
        complex_found = sorted({node.tag.rsplit("}", 1)[-1] for node in paragraph.iter()} & complex_tags)
        if text_nodes:
            allocated = _allocate_text_nodes(old_texts, block["text"])
            if allocated is None:
                raise InputError(f"Could not safely allocate edited DOCX text across runs in {block_id}")
            for node, value in zip(text_nodes, allocated):
                node.text = value
                if value[:1].isspace() or value[-1:].isspace():
                    node.set(XML_SPACE, "preserve")
                elif XML_SPACE in node.attrib:
                    del node.attrib[XML_SPACE]
            method = "existing_text_node_allocation"
        else:
            paragraph.append(_new_paragraph(block["text"]).find(f"{{{W_NS}}}r"))
            method = "appended_run_no_existing_text"
        audit.append({"block_id": block_id, "method": method, "existing_text_nodes": len(text_nodes), "complex_objects": complex_found})
        if complex_found:
            uncertainty.append({"code": "docx_complex_paragraph_edit", "block_id": block_id, "objects": complex_found, "detail": "Runs/nontext nodes were retained, but visual reading order and fields require Office review"})
    parents = _parent_map(doc.xml)
    for plan in move_plans:
        moving = [paragraph_by_id[item] for item in plan["block_ids"] if item in paragraph_by_id]
        target = paragraph_by_id.get(plan["effective_target_id"])
        if len(moving) != len(plan["block_ids"]) or target is None:
            raise InputError("DOCX block move requires existing paragraphs for every expanded Markdown section block")
        parents = _parent_map(doc.xml)
        moving_parent = parents.get(moving[0])
        if any(parents.get(item) is not moving_parent for item in moving) or parents.get(target) is not moving_parent or moving_parent is None:
            raise InputError("DOCX cross-container block/section moves require manual editing")
        for paragraph in moving:
            moving_parent.remove(paragraph)
        target_index = list(moving_parent).index(target)
        after = plan.get("after_block_id") is not None
        insertion = target_index + (1 if after else 0)
        for offset, paragraph in enumerate(moving):
            moving_parent.insert(insertion + offset, paragraph)
    # Reference heading is reused verbatim.  Only old reference-item paragraphs
    # are replaced, leaving following appendix nodes untouched.
    heading_id = original_ref_ids[0] if original_ref_ids else None
    heading_node = paragraph_by_id.get(heading_id) if heading_id else None
    parents = _parent_map(doc.xml)
    old_reference_nodes = [paragraph_by_id[item] for item in original_ref_ids[1:] if item in paragraph_by_id]
    ppr = None
    for node in old_reference_nodes:
        found = node.find(f"{{{W_NS}}}pPr")
        if found is not None:
            ppr = found
            break
    if heading_node is not None:
        parent = parents.get(heading_node)
        if parent is None:
            raise InputError("DOCX reference heading is detached")
        for node in old_reference_nodes:
            node_parent = _parent_map(doc.xml).get(node)
            if node_parent is parent:
                parent.remove(node)
            else:
                raise InputError("DOCX references spanning multiple containers are not safely rewritable")
        insertion = list(parent).index(heading_node) + 1
        for line in ref_lines:
            parent.insert(insertion, _new_paragraph(line, ppr))
            insertion += 1
    else:
        body = doc.xml.find(f".//{{{W_NS}}}body")
        if body is None:
            raise InputError("DOCX document has no body")
        section_properties = body.find(f"{{{W_NS}}}sectPr")
        insertion = list(body).index(section_properties) if section_properties is not None else len(list(body))
        for line in ["参考文献"] + ref_lines:
            body.insert(insertion, _new_paragraph(line, ppr))
            insertion += 1
    untouched = 0
    for block_id, paragraph in paragraph_by_id.items():
        if block_id in final_by_id and block_id not in {item["block_id"] for item in audit} and block_id not in set(original_ref_ids[1:]):
            if ET.tostring(paragraph) == unchanged_xml[block_id]:
                untouched += 1
            else:
                # Moving a node does not alter its own serialization; any such
                # difference is an unsupported implicit mutation and is surfaced.
                uncertainty.append({"code": "docx_unexpected_node_change", "block_id": block_id})
    manuscript_name = "manuscript.docx"
    with zipfile.ZipFile(manuscript) as source, zipfile.ZipFile(output / manuscript_name, "w", zipfile.ZIP_DEFLATED) as destination:
        for item in source.infolist():
            destination.writestr(item, ET.tostring(doc.xml, encoding="utf-8", xml_declaration=True) if item.filename == "word/document.xml" else source.read(item.filename))
    return audit + [{"unchanged_paragraphs_node_verified": untouched}], uncertainty


def run_office_preview(manuscript: Path, output: Path, timeout_seconds: int = 45) -> tuple[list[str], dict[str, Any]]:
    """Optional real LibreOffice -> PDF -> PNG preview, never via a shell."""
    office = shutil.which("libreoffice") or shutil.which("soffice")
    renderer = shutil.which("pdftoppm")
    if not office or not renderer:
        missing = [name for name, present in (("libreoffice/soffice", office), ("pdftoppm", renderer)) if not present]
        return [], {"status": "unavailable", "missing": missing}
    preview_dir = output / "audit" / "preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="refman-preview-") as temporary:
        temp = Path(temporary)
        profile = temp / "profile"
        command = [office, "--headless", f"-env:UserInstallation={profile.resolve().as_uri()}", "--convert-to", "pdf", "--outdir", str(temp), str(manuscript)]
        try:
            converted = subprocess.run(command, shell=False, capture_output=True, text=True, timeout=timeout_seconds, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return [], {"status": "failed", "stage": "libreoffice", "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        pdf = temp / (manuscript.stem + ".pdf")
        if converted.returncode != 0 or not pdf.is_file():
            return [], {"status": "failed", "stage": "libreoffice", "returncode": converted.returncode, "stderr": converted.stderr[-500:], "stdout": converted.stdout[-500:]}
        target_pdf = preview_dir / "manuscript.pdf"
        shutil.copy2(pdf, target_pdf)
        prefix = preview_dir / "page"
        try:
            rendered = subprocess.run([renderer, "-png", "-r", "120", str(target_pdf), str(prefix)], shell=False, capture_output=True, text=True, timeout=timeout_seconds, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return [target_pdf.relative_to(output).as_posix()], {"status": "failed", "stage": "pdftoppm", "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        pages = sorted(preview_dir.glob("page-*.png"))
        if rendered.returncode != 0 or not pages:
            return [target_pdf.relative_to(output).as_posix()], {"status": "failed", "stage": "pdftoppm", "returncode": rendered.returncode, "stderr": rendered.stderr[-500:]}
        files = [target_pdf.relative_to(output).as_posix()] + [path.relative_to(output).as_posix() for path in pages]
        return files, {"status": "completed", "registry": "local LibreOffice", "files": files, "page_count": len(pages)}


def _write_json(output: Path, managed: set[str], name: str, value: Any) -> None:
    path = output / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    managed.add(path.relative_to(output).as_posix())


def apply_case(
    input_dir: Path,
    work: Path,
    output: Path,
    verify_online: bool = False,
    office_preview: bool | None = None,
) -> dict[str, Any]:
    input_dir = input_dir.resolve()
    bundle = discover_detailed(input_dir)
    case, task, manuscript, libraries = bundle.case, bundle.task, bundle.manuscript, bundle.libraries
    inspection_path = work / "inspection.json"
    if not inspection_path.is_file():
        raise InputError("Missing saved inspection.json; run --inspect-only first. Apply never regenerates inspection automatically")
    try:
        inspection = json.loads(read_utf8(inspection_path))
    except json.JSONDecodeError as exc:
        raise InputError(f"Invalid saved inspection.json: {exc}") from exc
    if not isinstance(inspection, dict) or inspection.get("schema_version") != "2.0":
        raise InputError("Saved inspection is missing or uses an old schema; rerun --inspect-only")
    current_manifest = build_input_manifest(input_dir, case, task, manuscript, libraries, bundle.evidence, bundle.paths)
    if inspection.get("input_fingerprint") != current_manifest["fingerprint"] or inspection.get("input_manifest") != current_manifest:
        raise InputError("Input snapshots changed since inspection (case/task/contract/manuscript/library/evidence); rerun inspect before applying decisions")
    if inspection.get("decision_fingerprint") != decision_fingerprint(inspection):
        raise InputError("Saved inspection claim/block/entry/candidate anchors were modified; regenerate inspection and decisions")
    inspection["sources"] = [{key: item[key] for key in ("path", "role", "sha256")} for item in current_manifest["files"]]
    if output.resolve() != work.resolve() and output.resolve() in work.resolve().parents:
        raise InputError("Output directory must not contain the saved work directory")
    _safe_output_location(input_dir, output, [manuscript] + libraries + bundle.evidence + [input_dir / "case.json", input_dir / "task.md"])
    prepare_output(output)
    contract = case.get("output_contract", {})
    if not isinstance(contract, dict):
        contract = {"value": contract}
    # Write an early partial checkpoint before potentially large snapshots and
    # edits, so an abandoned apply cannot leave an old apparent success.
    managed: set[str] = set()
    checkpoint = copy.deepcopy(contract)
    checkpoint.update({"case_id": case.get("case_id"), "status": "partial", "phase": "applying", "skill_version": VERSION, "artifacts": {}, "sources": inspection["sources"], "uncertainty": [{"code": "run_incomplete", "detail": "Apply started; final audit has not completed"}], "change_records": [], "output_contract": copy.deepcopy(contract)})
    _write_json(output, managed, "result.json", checkpoint)
    managed.update(copy_snapshots(output, manuscript, libraries, work, [input_dir / "case.json", input_dir / "task.md"] + bundle.evidence))
    decisions = load_decisions(work / "decisions.json", inspection)
    required_actions = infer_required_actions(task, contract)
    decisions["_all_candidate_ids"] = [item["id"] for item in inspection["dedup_candidates"]]
    decisions["_no_op"] = not any(decisions.get(key) for key in ("citation_insertions", "citation_deletions", "block_moves", "dedup_decisions"))
    entries = copy.deepcopy(inspection["entries"])
    inspection_by_id = {entry["id"]: entry for entry in entries}
    by_id = dict(inspection_by_id)
    candidates = {candidate["id"]: candidate for candidate in inspection["dedup_candidates"]}
    aliases: dict[str, str] = {}
    changes: list[dict[str, Any]] = []
    uncertainty: list[dict[str, Any]] = []
    decided_candidates: set[str] = set()
    for decision in decisions.get("dedup_decisions", []):
        candidate_id = decision["candidate_id"]
        candidate = candidates.get(candidate_id)
        if not candidate:
            raise InputError(f"Unknown or stale dedup candidate: {candidate_id}")
        if candidate_id in decided_candidates:
            raise InputError(f"Duplicate/conflicting decision for {candidate_id}")
        decided_candidates.add(candidate_id)
        if decision["action"] == "merge":
            keep, remove = decision["keep"], decision["remove"]
            if {keep, remove} != {candidate["left"], candidate["right"]} or keep == remove:
                raise InputError(f"merge keep/remove do not match {candidate_id}")
            if keep in aliases or remove in aliases:
                raise InputError(f"Chained/repeated merges at {candidate_id} are unsafe")
            aliases[remove] = keep
            kept, removed = by_id[keep], by_id[remove]
            for key, value in removed["fields"].items():
                if key not in kept["fields"]:
                    kept["fields"][key] = value
                elif norm(kept["fields"][key]) != norm(value):
                    uncertainty.append({"code": "merged_field_conflict", "entry_id": keep, "field": key, "kept": kept["fields"][key], "removed": value})
            changes.append({"action": "dedup_merge", "candidate_id": candidate_id, "keep": keep, "remove": remove, "signals": candidate["signals"], "conflicts": candidate["conflicts"], "blocking_keys": candidate.get("blocking_keys", []), "reason": decision["reason"]})
        else:
            changes.append({"action": "dedup_" + decision["action"], "candidate_id": candidate_id, "left": candidate["left"], "right": candidate["right"], "reason": decision["reason"]})
    # Reject/defer comparisons involving an entry removed by another explicit
    # merge remain useful audit decisions.  Chained or competing merges were
    # already rejected by strict decision validation.
    entries = [entry for entry in entries if entry["id"] not in aliases]
    by_id = {entry["id"]: entry for entry in entries}
    for candidate in inspection["dedup_candidates"]:
        if candidate["id"] not in decided_candidates:
            uncertainty.append({"code": "undecided_duplicate_candidate", "candidate_id": candidate["id"], "left": candidate["left"], "right": candidate["right"]})
        elif next(item for item in decisions["dedup_decisions"] if item["candidate_id"] == candidate["id"])["action"] == "defer":
            uncertainty.append({"code": "deferred_duplicate_candidate", "candidate_id": candidate["id"], "left": candidate["left"], "right": candidate["right"]})
    doc = Document.load(manuscript)
    original_text = {block["id"]: block["text"] for block in doc.blocks}
    original_ref_ids = [block["id"] for block in doc.blocks[doc.ref_start:doc.ref_end]] if doc.ref_start is not None else []
    claims = copy.deepcopy(inspection["claims"])
    claim_by_id = {claim["id"]: claim for claim in claims}
    edits: dict[int, list[tuple[int, int, str, dict[str, Any]]]] = {}
    evidence_documents = {portable_path(input_dir, path): path for path in bundle.evidence}
    for decision in decisions.get("citation_insertions", []):
        claim = claim_by_id.get(decision["claim_id"])
        if not claim:
            raise InputError(f"Unknown or stale claim_id: {decision['claim_id']}")
        ids = []
        for raw_id in decision["entry_ids"]:
            entry_id = aliases.get(raw_id, raw_id)
            if entry_id not in by_id:
                raise InputError(f"Unknown entry_id: {raw_id}")
            if entry_id not in ids:
                ids.append(entry_id)
        validated_evidence = _validate_evidence(decision["evidence"], ids, aliases, inspection_by_id, evidence_documents, input_dir)
        block_index = next((index for index, block in enumerate(doc.blocks) if block["id"] == claim["block_id"]), None)
        if block_index is None:
            raise InputError(f"Stale claim block {claim['block_id']}")
        position = decision.get("position", "before_punctuation")
        end = claim["end"]
        block_text = doc.blocks[block_index]["text"]
        if block_text[claim["start"]:claim["end"]].strip() != claim["text"]:
            raise InputError(f"Claim text/offset mismatch for {claim['id']}; decisions are stale")
        if position == "before_punctuation" and end > claim["start"] and block_text[end - 1] in "。！？!?.":
            end -= 1
        token = "".join(f"[@{entry_id}]" for entry_id in ids)
        record = {
            "action": "citation_insert", "claim_id": claim["id"], "entry_ids": ids,
            "before": claim["text"], "rationale": decision["rationale"],
            "evidence": validated_evidence, "position": position,
            "semantic_support": "agent rationale recorded separately from exact quote validation",
        }
        edits.setdefault(block_index, []).append((end, end, token, record))
    for decision in decisions.get("citation_deletions", []):
        claim = claim_by_id.get(decision["claim_id"])
        if not claim:
            raise InputError(f"Unknown or stale claim_id for deletion: {decision['claim_id']}")
        block_index = next((index for index, block in enumerate(doc.blocks) if block["id"] == claim["block_id"]), None)
        if block_index is None:
            raise InputError(f"Stale deletion block {claim['block_id']}")
        text = doc.blocks[block_index]["text"]
        selected = []
        for match in CITE_RE.finditer(text, claim["start"], claim["end"]):
            numbers = expand_numbers(match.group(1))
            targets: set[int] = set()
            if "number" in decision:
                if decision["number"] not in numbers:
                    continue
                targets.add(decision["number"])
            if "entry_id" in decision:
                wanted = aliases.get(decision["entry_id"], decision["entry_id"])
                mapped = {number: aliases.get(inspection["reference_number_map"].get(str(number), ""), inspection["reference_number_map"].get(str(number), "")) for number in numbers}
                matching = {number for number, entry_id in mapped.items() if entry_id == wanted}
                if not matching:
                    continue
                targets.update(matching)
            if "number" not in decision and "entry_id" not in decision:
                targets.update(numbers)
            selected.append((match, [number for number in numbers if number not in targets]))
        if not selected:
            raise InputError(f"No matching citation to delete at {claim['id']}")
        for match, remaining in selected:
            record = {"action": "citation_delete", "claim_id": claim["id"], "before": match.group(0), "retained_numbers": remaining, "reason": decision["reason"], "requested_number": decision.get("number"), "requested_entry_id": decision.get("entry_id")}
            edits.setdefault(block_index, []).append((match.start(), match.end(), format_citation(remaining) if remaining else "", record))
    for block_index, block_edits in edits.items():
        ordered_edits = sorted(block_edits, key=lambda item: (item[0], item[1]))
        for left, right in zip(ordered_edits, ordered_edits[1:]):
            if left[1] > right[0] or (left[:2] == right[:2] and left[0] != left[1]):
                raise InputError(f"Conflicting/overlapping citation edits in {doc.blocks[block_index]['id']}")
        text = doc.blocks[block_index]["text"]
        for start, end, replacement, record in sorted(block_edits, key=lambda item: (item[0], item[1]), reverse=True):
            text = text[:start] + replacement + text[end:]
            record["block_id"] = doc.blocks[block_index]["id"]
            record["after_fragment"] = text[max(0, start - 40):min(len(text), start + len(replacement) + 40)]
            changes.append(record)
        doc.blocks[block_index]["text"] = text
    move_plans = apply_block_moves(doc, decisions.get("block_moves", []))
    changes.extend(move_plans)
    doc.find_references()
    old_map = {int(number): aliases.get(entry_id, entry_id) for number, entry_id in inspection["reference_number_map"].items()}
    resolved_after_merge: set[int] = set()
    for mapping in inspection.get("reference_mapping", []):
        if mapping.get("status") != "unresolved_ambiguous":
            continue
        resolved = {aliases.get(entry_id, entry_id) for entry_id in mapping.get("candidate_entry_ids", [])}
        if len(resolved) == 1:
            entry_id = next(iter(resolved))
            if entry_id in by_id:
                number = int(mapping["number"])
                old_map[number] = entry_id
                resolved_after_merge.add(number)
                changes.append({"action": "reference_mapping_resolved_by_approved_merge", "number": number, "entry_id": entry_id, "candidate_entry_ids": mapping.get("candidate_entry_ids", [])})
    unresolved_markers = []
    for block_index in doc.body_indices():
        text = doc.blocks[block_index]["text"]

        def old_repl(match: re.Match[str]) -> str:
            ids = []
            for number in expand_numbers(match.group(1)):
                entry_id = old_map.get(number)
                if not entry_id or entry_id not in by_id:
                    unresolved_markers.append({"block_id": doc.blocks[block_index]["id"], "number": number})
                    continue
                ids.append(entry_id)
            return "".join(f"[@{entry_id}]" for entry_id in ids)

        text = CITE_RE.sub(old_repl, text)

        def key_repl(match: re.Match[str]) -> str:
            entry_id = aliases.get(match.group(1), match.group(1))
            if entry_id not in by_id:
                unresolved_markers.append({"block_id": doc.blocks[block_index]["id"], "entry_id": entry_id})
                return match.group(0)
            return f"[@{entry_id}]"

        doc.blocks[block_index]["text"] = KEY_CITE_RE.sub(key_repl, text)
    if unresolved_markers:
        raise InputError(f"Citations without unique valid library entries: {unresolved_markers[:20]}")
    order: list[str] = []
    for block_index in doc.body_indices():
        for match in KEY_CITE_RE.finditer(doc.blocks[block_index]["text"]):
            entry_id = match.group(1)
            if entry_id not in order:
                order.append(entry_id)
    options = decisions.get("options", {})
    scope = options.get("bibliography_scope", contract.get("bibliography_scope", "cited"))
    if (
        "format_conversion" in required_actions
        and "bibliography_scope" not in options and "bibliography_scope" not in contract
        and not re.search(r"只保留.{0,8}(?:引用|引文)|cited.only", task, re.I)
        and ("required_actions" in contract or re.search(r"格式转换|转换为|转成|\bformat conversion\b", task, re.I))
    ):
        scope = "all"
    if scope not in {"cited", "all"}:
        raise InputError("bibliography_scope must be cited or all")
    if scope == "all":
        order.extend(entry["id"] for entry in entries if entry["id"] not in order)
    for entry_id in [entry["id"] for entry in entries if entry["id"] not in order]:
        uncertainty.append({"code": "uncited_library_entry", "entry_id": entry_id})
    reference_format = options.get("reference_format", contract.get("reference_format", ""))
    contract_style = str(contract.get("citation_style", "")).lower().replace("-", "_")
    if not reference_format:
        reference_format = "apa7" if contract_style in {"apa", "apa7", "author_date"} or re.search(r"APA\s*7", task, re.I) else "gbt7714"
    if reference_format not in {"gbt7714", "apa7"}:
        raise InputError("reference_format must be gbt7714 or apa7")
    if "citation_style" in options:
        style = options["citation_style"]
        if reference_format == "apa7" and style != "author_date":
            raise InputError("APA7 requires author_date citations; numeric bracket/superscript APA output is refused")
        if reference_format != "apa7" and style == "author_date":
            raise InputError("author_date citation_style requires reference_format=apa7")
    else:
        style = "author_date" if reference_format == "apa7" else ("superscript" if contract_style == "superscript" else "bracket")
    number_map = {entry_id: index + 1 for index, entry_id in enumerate(order)} if reference_format != "apa7" else {}
    year_suffixes: dict[str, str] = {}
    if reference_format == "apa7":
        if doc.ref_start is not None:
            old_ref_content = [block["text"] for block in doc.blocks[doc.ref_start + 1:doc.ref_end] if block["text"].strip()]
            if old_ref_content and not doc.reference_items():
                raise InputError("Existing unnumbered APA reference lists cannot be safely remapped; supply numeric/[@key] anchors or a revised manuscript")
        groups: dict[tuple[str, str], list[str]] = {}
        for entry_id in order:
            entry = by_id[entry_id]
            _apa_label(entry, {})  # Fail explicitly on unsupported missing author/year.
            fields = entry["fields"]
            authors = [author_family(item) for item in re.split(r"(?:\s+and\s+|;)", fields.get("author", ""), flags=re.I) if item.strip()]
            group_key = (norm(authors[0] if authors else ""), fields.get("year", ""))
            groups.setdefault(group_key, []).append(entry_id)
        for group in groups.values():
            if len(group) > 1:
                for suffix, entry_id in enumerate(sorted(group, key=lambda item: norm(by_id[item]["fields"].get("title")))):
                    year_suffixes[entry_id] = chr(ord("a") + suffix) if suffix < 26 else f"a{suffix}"
        order.sort(key=lambda entry_id: (norm(" ".join(author_family(item) for item in re.split(r"(?:\s+and\s+|;)", by_id[entry_id]["fields"].get("author", ""), flags=re.I))), norm(by_id[entry_id]["fields"].get("year")), norm(by_id[entry_id]["fields"].get("title")), entry_id))
    for block_index in doc.body_indices():
        doc.blocks[block_index]["text"] = _replace_key_runs(doc.blocks[block_index]["text"], style, number_map, by_id, year_suffixes)
    old_to_new = {str(old): number_map[entry_id] for old, entry_id in old_map.items() if entry_id in number_map}
    ordered_entries = [by_id[entry_id] for entry_id in order]
    if reference_format == "apa7":
        for entry in ordered_entries:
            limitations = []
            if entry["entry_type"] != "article":
                limitations.append("only simple journal-article references are mechanically formatted; this entry type needs manual APA review")
            authors = [item for item in re.split(r"(?:\s+and\s+|;)", entry["fields"].get("author", ""), flags=re.I) if item.strip()]
            if len(authors) > 20:
                limitations.append("more than 20 authors require APA ellipsis handling")
            if not entry["fields"].get("title"):
                limitations.append("missing title")
            if limitations:
                uncertainty.append({"code": "apa7_format_limitations", "entry_id": entry["id"], "detail": limitations})
        ref_lines = [format_reference(entry, reference_format) for entry in ordered_entries]
    else:
        ref_lines = [f"[{index}] {format_reference(entry, reference_format)}" for index, entry in enumerate(ordered_entries, 1)]
    if doc.ref_start is None:
        doc.blocks.extend([{"id": "BREFH", "text": "## 参考文献", "synthetic": True}, {"id": "BREFBODY", "text": "\n".join(ref_lines), "synthetic": True}])
    else:
        heading_block = doc.blocks[doc.ref_start]
        replacement = [{"id": f"BREF{index:04d}", "text": line, "synthetic": True} for index, line in enumerate(ref_lines, 1)]
        doc.blocks[doc.ref_start:doc.ref_end] = [heading_block] + replacement
    doc.find_references()
    changes.append({"action": "renumber_and_synchronize", "first_appearance_order": order if reference_format != "apa7" else [], "alphabetical_order": order if reference_format == "apa7" else [], "entry_number_map": number_map, "old_to_new_number_map": old_to_new, "reference_count": len(ref_lines), "citation_style": style, "reference_format": reference_format})
    for issue in inspection["diagnostics"]:
        resolved_match = re.match(r"Reference \[(\d+)\] unresolved_ambiguous", issue)
        if resolved_match and int(resolved_match.group(1)) in resolved_after_merge:
            continue
        uncertainty.append({"code": "input_diagnostic", "detail": issue})
    for mapping in inspection.get("reference_mapping", []):
        if mapping["status"] != "matched" and int(mapping["number"]) not in resolved_after_merge:
            uncertainty.append({"code": mapping["status"], **mapping})
    reports = verify_sources(entries, verify_online, float(options.get("verification_deadline_seconds", 45.0)))
    require_doi = options.get("require_doi", contract.get("require_doi", False))
    if not isinstance(require_doi, bool):
        raise InputError("require_doi must be boolean")
    requested_bad_statuses = {"invalid_doi_syntax", "metadata_mismatch", "not_in_crossref", "online_unavailable", "verification_error", "missing_doi", "not_checked_deadline", "not_checked"}
    for report in reports:
        if verify_online and report["status"] in requested_bad_statuses:
            uncertainty.append({"code": "source_verification", **report})
        elif report["status"] in {"invalid_doi_syntax", "metadata_mismatch"} or (require_doi and report["status"] == "missing_doi"):
            uncertainty.append({"code": "source_verification", **report})
        elif report["status"] == "missing_doi":
            uncertainty.append({"code": "missing_doi_nonfatal", "entry_id": report["entry_id"]})
        elif report["status"] in {"online_unavailable", "verification_error", "not_checked_deadline"}:
            uncertainty.append({"code": "online_verification_unavailable", "entry_id": report["entry_id"], "detail": report["checks"]})
    output_ids = {entry["id"] for entry in ordered_entries}
    output_losses = [record for record in inspection.get("conversion_loss_ledger", []) if record.get("conversion_loss") and aliases.get(record.get("entry_id"), record.get("entry_id")) in output_ids]
    for record in output_losses:
        uncertainty.append({**record, "code": "conversion_loss_affects_output", "ledger_code": record.get("code")})
    if doc.kind == "text":
        manuscript_text = "\n".join(block["text"] for block in doc.blocks) + "\n"
        manuscript_name = "manuscript.md" if manuscript.suffix.lower() == ".md" else "manuscript.txt"
        (output / manuscript_name).write_text(manuscript_text, encoding="utf-8")
        managed.add(manuscript_name)
        docx_audit: list[dict[str, Any]] = []
    else:
        docx_audit, docx_uncertainty = _serialize_docx(doc, manuscript, output, original_text, original_ref_ids, move_plans, ref_lines)
        uncertainty.extend(docx_uncertainty)
        manuscript_name = "manuscript.docx"
        managed.add(manuscript_name)
        manuscript_text = "\n".join(block["text"] for block in doc.blocks) + "\n"
        (output / "manuscript.md").write_text(manuscript_text, encoding="utf-8")
        managed.add("manuscript.md")
        _write_json(output, managed, "docx_audit.json", {"paragraph_edits": docx_audit, "unchanged_paragraph_policy": "Only changed paragraph text nodes were allocated; unchanged node serializations were checked"})
    (output / "references.md").write_text("## 参考文献\n\n" + "\n\n".join(ref_lines) + "\n", encoding="utf-8")
    (output / "library.bib").write_text(to_bibtex(ordered_entries), encoding="utf-8")
    (output / "library.ris").write_text(to_ris(ordered_entries), encoding="utf-8")
    managed.update({"references.md", "library.bib", "library.ris"})
    _write_json(output, managed, "verification.json", {"online_requested": verify_online, "deadline_seconds": options.get("verification_deadline_seconds", 45.0) if verify_online else 0, "reports": reports})
    if office_preview is not None:
        preview_requested = bool(office_preview)
    elif "office_preview" in options:
        preview_requested = options["office_preview"]
    elif "office_preview" in contract:
        preview_requested = contract["office_preview"]
    else:
        preview_requested = doc.kind == "docx"
    if doc.kind == "docx" and preview_requested:
        preview_files, preview_report = run_office_preview(output / manuscript_name, output)
        managed.update(preview_files)
        _write_json(output, managed, "audit/preview/preview.json", preview_report)
        if preview_report["status"] != "completed":
            uncertainty.append({"code": "office_preview_" + preview_report["status"], "detail": preview_report})
    body_text = "\n".join(doc.blocks[index]["text"] for index in doc.body_indices())
    if reference_format == "apa7" and re.search(r"\([^()\n]*[A-Za-z\u4e00-\u9fff][^()\n]*,\s*\d{4}[a-z]?(?:[a-z0-9]*)?\)", body_text):
        # Any author-date text that was not generated from inspected key/numeric
        # anchors remains unverified rather than being silently treated as done.
        generated_labels = {_apa_label(entry, year_suffixes) for entry in ordered_entries}
        for match in re.finditer(r"\(([^()\n]+)\)", body_text):
            content = match.group(1)
            if re.search(r",\s*\d{4}", content) and not any(label in content for label in generated_labels):
                uncertainty.append({"code": "apa_existing_author_date_unresolved", "detail": match.group(0)[:200]})
    unresolved_decision_names = [item["code"] for item in uncertainty if item["code"] in {"undecided_duplicate_candidate", "deferred_duplicate_candidate"}]
    diagnostics = consistency_audit(body_text, ordered_entries, ref_lines, claims, unresolved_decision_names, allow_uncited=scope == "all", reference_format=reference_format)
    coverage = build_coverage(required_actions, decisions, reports, verify_online, bool(inspection.get("parser_failed")), output_losses, diagnostics, len(ref_lines))
    _write_json(output, managed, "coverage.json", coverage)
    critical = {"dangling_or_uncited_number", "noncontiguous_references", "unresolved_author_date_citation", "numbered_apa_reference"}
    failed_diag = [item for item in diagnostics if item["code"] in critical]
    partial_merge_conflict = any(item.get("code") == "merged_field_conflict" and item.get("field") not in {"year", "note", "eprint", "archiveprefix"} for item in uncertainty)
    partial_codes = {
        "undecided_duplicate_candidate", "deferred_duplicate_candidate", "source_verification",
        "conversion_loss_affects_output", "unresolved_ambiguous", "unresolved_no_match",
        "docx_complex_paragraph_edit", "docx_unexpected_node_change", "office_preview_unavailable", "office_preview_failed",
        "online_verification_unavailable", "apa_existing_author_date_unresolved", "apa7_format_limitations",
    }
    coverage_incomplete = bool(coverage["unaddressed_required_actions"]) or any(item["status"] in {"blocked", "failed"} and item["disposition_source"] in {"decision", "decision_conflict"} for item in coverage["actions"].values())
    status = "failed" if failed_diag or inspection.get("parser_failed") else ("partial" if partial_merge_conflict or coverage_incomplete or any(item.get("code") in partial_codes for item in uncertainty) else "success")
    artifact_names = [manuscript_name, "references.md", "library.bib", "library.ris", "changes.json", "verification.json", "coverage.json"]
    if manuscript_name == "manuscript.docx":
        artifact_names.extend(["manuscript.md", "docx_audit.json"])
    result = copy.deepcopy(contract)
    report_by_id = {report["entry_id"]: report for report in reports}
    result.update({
        "case_id": case.get("case_id"), "status": status, "phase": "complete", "skill_version": VERSION,
        "artifacts": {name: name for name in artifact_names},
        "sources": inspection["sources"] + [{"entry_id": entry["id"], "source": entry.get("source"), "doi": entry["fields"].get("doi"), "url": entry["fields"].get("url"), "verification": report_by_id.get(entry["id"], {}).get("status", "not_checked")} for entry in ordered_entries],
        "uncertainty": uncertainty + diagnostics, "change_records": changes,
        "action_coverage": coverage, "conversion_loss_ledger": inspection.get("conversion_loss_ledger", []),
        "counts": {
            "input_entries": len(inspection["entries"]), "output_entries": len(ordered_entries), "claims": len(claims),
            "citation_insertions": len(decisions.get("citation_insertions", [])), "citation_deletions": len(decisions.get("citation_deletions", [])),
            "block_moves": len(decisions.get("block_moves", [])), "dedup_merges": sum(change["action"] == "dedup_merge" for change in changes),
            "evidence_quotes_validated": len(decisions.get("citation_insertions", [])),
        },
        "output_contract": copy.deepcopy(contract),
        "semantic_support": "Agent rationales are separate from mechanical exact-quote validation; lexical candidates are not semantic verification.",
    })
    _write_json(output, managed, "changes.json", {"case_id": case.get("case_id"), "changes": changes})
    result["artifacts"]["reference-management-bundle.zip"] = "reference-management-bundle.zip"
    _write_json(output, managed, "result.json", result)
    archive = output / "reference-management-bundle.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle_zip:
        for relative in sorted(managed):
            path = output / relative
            if path.is_file() and path != archive:
                bundle_zip.write(path, relative)
    return result


def failure_result(input_dir: Path, output: Path, exc: Exception, work: Path | None = None) -> None:
    """Best-effort failed result with raw input/work snapshots, never a traceback-only exit."""
    try:
        output.mkdir(parents=True, exist_ok=True)
        case: dict[str, Any] = {}
        try:
            loaded = json.loads(read_utf8(input_dir / "case.json"))
            if isinstance(loaded, dict):
                case = loaded
        except Exception:
            pass
        contract = case.get("output_contract", {})
        if not isinstance(contract, dict):
            contract = {"value": contract}
        sources: list[dict[str, Any]] = []
        snapshot_paths: list[Path] = [input_dir / "case.json", input_dir / "task.md"]
        try:
            bundle = discover_detailed(input_dir)
            snapshot_paths.extend([bundle.manuscript] + bundle.libraries + bundle.evidence)
            sources = build_input_manifest(input_dir, bundle.case, bundle.task, bundle.manuscript, bundle.libraries, bundle.evidence, bundle.paths)["files"]
        except Exception:
            materials = input_dir / "materials"
            if materials.is_dir():
                snapshot_paths.extend(path for path in sorted(materials.rglob("*")) if path.is_file())
        resolved_sources = {path.resolve() for path in snapshot_paths if path.exists()}
        resolved_output = output.resolve()
        can_clean = resolved_output != input_dir.resolve() and not any(resolved_output == path or resolved_output in path.parents for path in resolved_sources)
        if work is not None and (resolved_output == work.resolve() or resolved_output in work.resolve().parents):
            can_clean = False
        # Never let error cleanup delete a manuscript/library when a caller
        # accidentally chose an input ancestor as the output directory.
        if can_clean:
            prepare_output(output)
        else:
            stale_archive = output / "reference-management-bundle.zip"
            if stale_archive.is_file() and stale_archive.resolve() not in resolved_sources:
                stale_archive.unlink()
        if can_clean:
            snapshot = output / "audit" / "snapshots"
            snapshot.mkdir(parents=True, exist_ok=True)
            for index, path in enumerate(dict.fromkeys(path.resolve() for path in snapshot_paths if path.is_file()), 1):
                try:
                    destination = snapshot / path.name
                    if destination.exists():
                        destination = snapshot / f"{index:02d}-{path.name}"
                    shutil.copy2(path, destination)
                except OSError:
                    continue
            if work:
                for name in ("inspection.json", "decisions.json"):
                    path = work / name
                    if path.is_file():
                        shutil.copy2(path, output / "audit" / name)
        portable_sources = [{"path": item.get("path"), "role": item.get("role"), "sha256": item.get("sha256")} for item in sources]
        result = copy.deepcopy(contract)
        result.update({
            "case_id": case.get("case_id"), "status": "failed", "phase": "complete", "skill_version": VERSION,
            "artifacts": {}, "sources": portable_sources,
            "uncertainty": [{"code": "input_or_runtime_error", "type": type(exc).__name__, "detail": str(exc)}],
            "change_records": [], "output_contract": contract,
        })
        (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as fallback:
        # Last-resort file write avoids hiding the original error behind cleanup.
        try:
            output.mkdir(parents=True, exist_ok=True)
            (output / "result.json").write_text(json.dumps({"status": "failed", "skill_version": VERSION, "artifacts": {}, "sources": [], "uncertainty": [{"code": "failure_result_error", "type": type(exc).__name__, "detail": str(exc)}, {"code": "snapshot_error", "detail": str(fallback)}], "change_records": []}, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inspect", "apply"])
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify-online", action="store_true")
    parser.add_argument("--office-preview", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            result = inspect_case(args.input, args.work)
            status = "partial" if result.get("diagnostics") else "success"
            print(json.dumps({"status": status, "claims": len(result["claims"]), "entries": len(result["entries"]), "dedup_candidates": len(result["dedup_candidates"]), "input_fingerprint": result["input_fingerprint"]}, ensure_ascii=False))
            return 0
        if not args.output:
            parser.error("apply requires --output")
        result = apply_case(args.input, args.work, args.output, args.verify_online, args.office_preview if args.office_preview else None)
        print(json.dumps({"status": result["status"], "case_id": result["case_id"], "uncertainty": len(result["uncertainty"])}, ensure_ascii=False))
        return 0 if result["status"] != "failed" else 1
    except Exception as exc:
        if args.command == "apply" and args.output:
            failure_result(args.input, args.output, exc, args.work)
        elif args.output:
            failure_result(args.input, args.output, exc, args.work)
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
