#!/usr/bin/env python3
"""Local-only RDF dataset writer plus independent Turtle/JSON-LD read-back."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from common import TOOL_URI, local_uri, safe_id

RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
XSD = "http://www.w3.org/2001/XMLSchema#"
NP = "http://www.nanopub.org/nschema#"
PROV = "http://www.w3.org/ns/prov#"
DCT = "http://purl.org/dc/terms/"
NANO = "urn:local:nanopub-vocab:"
ROLES = ("head", "assertion", "provenance", "pubinfo")


def uid(value: str) -> dict:
    return {"@id": value}


def literal(value: Any, datatype: str | None = None) -> dict:
    result = {"@value": str(value)}
    if datatype:
        result["@type"] = datatype
    return result


def add(quads: list, graph: str, subject: str, predicate: str, obj: dict) -> None:
    quads.append((graph, subject, predicate, obj))


def build_quads(case_id: str, assertions: list[dict], source_map: dict[str, dict]) -> list[tuple]:
    quads: list[tuple] = []
    for assertion in assertions:
        aid = assertion["assertion_id"]
        root = local_uri(case_id, aid)
        graphs = {role: root + ":" + role for role in ROLES}
        head, ag, pg, ui = (graphs[role] for role in ROLES)
        statement = root + ":statement"
        add(quads, head, root, RDF + "type", uid(NP + "Nanopublication"))
        add(quads, head, root, NP + "hasAssertion", uid(ag))
        add(quads, head, root, NP + "hasProvenance", uid(pg))
        add(quads, head, root, NP + "hasPublicationInfo", uid(ui))
        add(quads, head, ag, RDF + "type", uid(NP + "Assertion"))
        add(quads, head, pg, RDF + "type", uid(NP + "Provenance"))
        add(quads, head, ui, RDF + "type", uid(NP + "PublicationInfo"))

        subject = root + ":subject"
        obj = root + ":object"
        predicate = NANO + assertion["predicate"]
        add(quads, ag, subject, RDF + "type", uid(NANO + "Entity"))
        add(quads, ag, subject, RDFS + "label", literal(assertion["subject"]))
        add(quads, ag, obj, RDF + "type", uid(NANO + "Entity"))
        add(quads, ag, obj, RDFS + "label", literal(assertion["object"]))
        add(quads, ag, subject, predicate, uid(obj))
        add(quads, ag, statement, RDF + "type", uid(RDF + "Statement"))
        add(quads, ag, statement, RDF + "type", uid(NANO + "AtomicAssertion"))
        add(quads, ag, statement, RDF + "subject", uid(subject))
        add(quads, ag, statement, RDF + "predicate", uid(predicate))
        add(quads, ag, statement, RDF + "object", uid(obj))
        add(quads, ag, statement, NANO + "statementText", literal(assertion["statement"]))
        add(quads, ag, statement, NANO + "supportType", literal(assertion["support_type"]))
        add(quads, ag, statement, NANO + "negated", literal(str(assertion["negated"]).lower(), XSD + "boolean"))
        add(quads, ag, statement, NANO + "confidence", literal(assertion["confidence"]["level"]))
        add(quads, ag, statement, NANO + "confidenceBasis", literal(assertion["confidence"]["basis"]))
        add(quads, ag, statement, NANO + "evidenceSufficiency", literal(assertion["evidence_sufficiency"]))
        for condition in assertion["conditions"]:
            add(quads, ag, statement, NANO + "condition", literal(condition))
        for qualifier in assertion["qualifiers"]:
            add(quads, ag, statement, NANO + "qualifier", literal(qualifier))
        if assertion["predicate"] == "other":
            add(quads, ag, statement, NANO + "relationLabel", literal(assertion["relation_label"]))
        if assertion.get("causal"):
            add(quads, ag, statement, NANO + "causal", literal("true", XSD + "boolean"))
        if assertion["support_type"] == "indirect_inference":
            add(quads, pg, statement, NANO + "inferenceRationale", literal(assertion["inference_rationale"]))
        if assertion["support_type"] == "unsupported":
            add(quads, pg, statement, NANO + "unassessedReason", literal(assertion["unassessed_reason"]))

        for evidence_index, evidence in enumerate(assertion["evidence"], 1):
            evidence_uri = root + f":evidence-{evidence_index}"
            source = source_map[evidence["source_id"]]
            anchor = next(a for a in source["anchors"] if a["anchor_id"] == evidence["anchor_id"])
            source_uri = local_uri("source", evidence["source_id"])
            anchor_uri = local_uri("anchor", evidence["anchor_id"])
            add(quads, ag, statement, NANO + "hasEvidence", uid(evidence_uri))
            add(quads, pg, statement, PROV + "wasDerivedFrom", uid(evidence_uri))
            add(quads, pg, evidence_uri, RDF + "type", uid(PROV + "Entity"))
            add(quads, pg, evidence_uri, PROV + "value", literal(evidence["quote"]))
            add(quads, pg, evidence_uri, PROV + "wasQuotedFrom", uid(anchor_uri))
            add(quads, pg, evidence_uri, NANO + "sourceId", literal(evidence["source_id"]))
            add(quads, pg, evidence_uri, NANO + "anchorId", literal(evidence["anchor_id"]))
            add(quads, pg, evidence_uri, NANO + "page", literal(evidence["page"], XSD + "integer"))
            add(quads, pg, evidence_uri, NANO + "paragraph", literal(evidence["paragraph"], XSD + "integer"))
            add(quads, pg, evidence_uri, NANO + "quoteStart", literal(evidence["quote_start"], XSD + "integer"))
            add(quads, pg, evidence_uri, NANO + "quoteEnd", literal(evidence["quote_end"], XSD + "integer"))
            add(quads, pg, evidence_uri, NANO + "sourceCharStart", literal(anchor["char_start"] + evidence["quote_start"], XSD + "integer"))
            add(quads, pg, evidence_uri, NANO + "sourceCharEnd", literal(anchor["char_start"] + evidence["quote_end"], XSD + "integer"))
            add(quads, pg, evidence_uri, NANO + "covers", literal(",".join(evidence["covers"])))
            add(quads, pg, evidence_uri, NANO + "minimalRationale", literal(evidence["minimal_rationale"]))
            add(quads, pg, anchor_uri, PROV + "wasDerivedFrom", uid(source_uri))
            add(quads, pg, source_uri, DCT + "title", literal(source["metadata"]["title"]))
            add(quads, pg, source_uri, DCT + "identifier", literal(source["sha256"]))
            add(quads, pg, source_uri, NANO + "materialPath", literal(source["material_path"]))
            add(quads, pg, source_uri, NANO + "metadataCompleteness", literal("unreported_fields_are_explicit"))
            for author in ([source["metadata"]["authors"]] if isinstance(source["metadata"]["authors"], str) else source["metadata"]["authors"]):
                add(quads, pg, source_uri, DCT + "creator", literal(author))
            add(quads, pg, source_uri, DCT + "issued", literal(source["metadata"]["year"]))
            add(quads, pg, source_uri, DCT + "hasVersion", literal(source["metadata"]["version"]))
            for identifier in source["metadata"]["identifiers"]:
                add(quads, pg, source_uri, DCT + "identifier", literal(identifier["type"] + ":" + identifier["value"]))
        add(quads, ui, root, DCT + "creator", uid(TOOL_URI))
        add(quads, ui, root, NANO + "caseId", literal(case_id))
        add(quads, ui, root, NANO + "publicationStatus", literal("local-unpublished-no-signature-no-trusty-uri"))
    # RDF graphs are sets. Repeated source metadata must not inflate expected counts.
    unique = {term_key(quad): quad for quad in quads}
    return [unique[key] for key in sorted(unique)]


def escape_literal(value: str) -> str:
    table = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f"}
    return '"' + "".join(table.get(ch, ch) for ch in value) + '"'


def term_turtle(term: dict) -> str:
    if "@id" in term:
        return "<" + term["@id"] + ">"
    value = escape_literal(term["@value"])
    return value + ("^^<" + term["@type"] + ">" if term.get("@type") else "")


def turtle_text(quads: list[tuple]) -> str:
    return "".join(f"<{s}> <{p}> {term_turtle(o)} .\n" for _, s, p, o in sorted(quads, key=term_key))


def term_key(quad: tuple) -> tuple:
    g, s, p, o = quad
    return g, s, p, o.get("@id", o.get("@value", "")), o.get("@type", "")


def jsonld_value(quads: list[tuple]) -> list[dict]:
    graphs: dict[str, list[tuple]] = defaultdict(list)
    for quad in quads:
        graphs[quad[0]].append(quad)
    result = []
    for graph in sorted(graphs):
        nodes: dict[str, dict] = {}
        for _, subject, predicate, obj in sorted(graphs[graph], key=term_key):
            node = nodes.setdefault(subject, {"@id": subject})
            value = uid(obj["@id"]) if "@id" in obj else literal(obj["@value"], obj.get("@type"))
            if predicate == RDF + "type":
                node.setdefault("@type", []).append(value["@id"])
            else:
                node.setdefault(predicate, []).append(value)
        result.append({"@id": graph, "@graph": [nodes[key] for key in sorted(nodes)]})
    return result


def write_dataset(output: Path, case_id: str, assertions: list[dict], source_map: dict[str, dict]) -> tuple[list[tuple], list[str]]:
    quads = build_quads(case_id, assertions, source_map)
    jsonld_path = output / "nanopublications.jsonld"
    jsonld_path.write_text(json.dumps(jsonld_value(quads), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rdf_root = output / "rdf"
    if rdf_root.exists():
        for old in rdf_root.rglob("*.ttl"):
            if old.is_file() and not old.is_symlink():
                old.unlink()
    paths = []
    grouped: dict[tuple[str, str], list[tuple]] = defaultdict(list)
    for quad in quads:
        graph_role = quad[0].rsplit(":", 1)[-1]
        aid = quad[0].split(":")[-2]
        grouped[(aid, graph_role)].append(quad)
    for (aid, role), items in sorted(grouped.items()):
        relative = Path("rdf") / safe_id(aid) / (role + ".ttl")
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(turtle_text(items), encoding="utf-8", newline="\n")
        paths.append(relative.as_posix())
    manifest = [{"assertion_id": safe_id(a["assertion_id"]), **{role: f"rdf/{safe_id(a['assertion_id'])}/{role}.ttl" for role in ROLES}} for a in assertions]
    manifest_path = output / "rdf-manifest.json"
    manifest_path.write_text(json.dumps({"dataset": "nanopublications.jsonld", "uri_scope": "local-unpublished", "graphs": manifest}, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    paths.extend(["nanopublications.jsonld", "rdf-manifest.json"])
    return quads, paths


TOKEN_RE = re.compile(r'^<([^<>\s]+)>\s+<([^<>\s]+)>\s+(<[^<>\s]+>|"(?:[^"\\]|\\.)*"(?:\^\^<[^<>\s]+>)?)\s+\.$')
URI_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:[^\s<>]*$")


def unescape_literal(text: str) -> str:
    table = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", '"': '"', "\\": "\\"}
    output = []
    index = 0
    while index < len(text):
        if text[index] == "\\":
            index += 1
            if index >= len(text) or text[index] not in table:
                raise ValueError("invalid Turtle literal escape")
            output.append(table[text[index]])
        else:
            output.append(text[index])
        index += 1
    return "".join(output)


def parse_turtle(text: str, graph: str) -> list[tuple]:
    quads = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        match = TOKEN_RE.match(line)
        if not match:
            raise ValueError(f"unsupported or invalid Turtle at line {line_number}")
        subject, predicate, raw_obj = match.groups()
        if not URI_RE.match(subject) or not URI_RE.match(predicate):
            raise ValueError(f"invalid absolute IRI at line {line_number}")
        if raw_obj.startswith("<"):
            obj = uid(raw_obj[1:-1])
            if not URI_RE.match(obj["@id"]):
                raise ValueError(f"invalid object IRI at line {line_number}")
        else:
            datatype = None
            raw_literal = raw_obj
            if '"^^<' in raw_obj:
                raw_literal, tail = raw_obj.rsplit('"^^<', 1)
                raw_literal += '"'
                datatype = tail[:-1]
            if len(raw_literal) < 2 or raw_literal[0] != '"' or raw_literal[-1] != '"':
                raise ValueError(f"invalid literal at line {line_number}")
            obj = literal(unescape_literal(raw_literal[1:-1]), datatype)
        quads.append((graph, subject, predicate, obj))
    return quads


def parse_jsonld_subset(value: Any) -> list[tuple]:
    if not isinstance(value, list):
        raise ValueError("expected top-level JSON-LD named-graph array")
    quads = []
    for graph_node in value:
        if not isinstance(graph_node, dict) or not isinstance(graph_node.get("@graph"), list) or not URI_RE.match(graph_node.get("@id", "")):
            raise ValueError("invalid named graph")
        graph = graph_node["@id"]
        for node in graph_node["@graph"]:
            if not isinstance(node, dict) or not URI_RE.match(node.get("@id", "")):
                raise ValueError("invalid JSON-LD node")
            subject = node["@id"]
            for predicate, raw_values in node.items():
                if predicate == "@id":
                    continue
                values = raw_values if isinstance(raw_values, list) else [raw_values]
                if predicate == "@type":
                    for item in values:
                        if not isinstance(item, str) or not URI_RE.match(item):
                            raise ValueError("invalid JSON-LD type")
                        quads.append((graph, subject, RDF + "type", uid(item)))
                    continue
                if not URI_RE.match(predicate):
                    raise ValueError("non-expanded predicate in JSON-LD")
                for item in values:
                    if not isinstance(item, dict):
                        raise ValueError("JSON-LD values must be node/value objects")
                    if "@id" in item:
                        if not URI_RE.match(item["@id"]):
                            raise ValueError("invalid JSON-LD object IRI")
                        quads.append((graph, subject, predicate, uid(item["@id"])))
                    elif "@value" in item:
                        quads.append((graph, subject, predicate, literal(item["@value"], item.get("@type"))))
                    else:
                        raise ValueError("invalid JSON-LD value object")
    return quads


def read_back(output: Path, expected: list[tuple], use_rdflib: bool = True) -> dict:
    expected_sorted = sorted(expected, key=term_key)
    errors = []
    json_path = output / "nanopublications.jsonld"
    try:
        actual_jsonld = sorted(parse_jsonld_subset(json.loads(json_path.read_text(encoding="utf-8"))), key=term_key)
        if actual_jsonld != expected_sorted:
            errors.append({"code": "JSONLD_DATASET_MISMATCH", "message": "JSON-LD read-back differs from source assertions"})
    except Exception as exc:
        errors.append({"code": "INVALID_JSONLD", "message": str(exc)})
    # Reparse graph names from expected rather than relying on source assertions.
    graph_names = {q[0].split(":")[-2] + "/" + q[0].rsplit(":", 1)[-1]: q[0] for q in expected}
    builtin_turtle = []
    for relative, graph in sorted(graph_names.items()):
        path = output / "rdf" / (relative + ".ttl")
        try:
            builtin_turtle.extend(parse_turtle(path.read_text(encoding="utf-8"), graph))
        except Exception as exc:
            if not any(e.get("path") == str(path.relative_to(output)) for e in errors):
                errors.append({"code": "INVALID_TURTLE", "path": str(path.relative_to(output)), "message": str(exc)})
    if sorted(builtin_turtle, key=term_key) != expected_sorted and not any(e["code"] == "INVALID_TURTLE" for e in errors):
        errors.append({"code": "TURTLE_DATASET_MISMATCH", "message": "Turtle read-back differs from JSON-LD/source assertions"})
    parser = "builtin-fallback: exported expanded JSON-LD and one-triple-per-line Turtle subset"
    if use_rdflib:
        try:
            import rdflib
            graph = rdflib.ConjunctiveGraph()
            graph.parse(str(json_path), format="json-ld")
            total = 0
            for relative, graph_name in graph_names.items():
                turtle_graph = rdflib.Graph()
                turtle_graph.parse(str(output / "rdf" / (relative + ".ttl")), format="turtle")
                total += len(turtle_graph)
            jsonld_quads = len(list(graph.quads()))
            if total != len(expected) or jsonld_quads != len(expected):
                errors.append({"code": "RDFLIB_COUNT_MISMATCH", "message": f"expected unique quads {len(expected)}, JSON-LD quads {jsonld_quads}, Turtle quads {total}"})
            parser = "rdflib " + rdflib.__version__ + " plus builtin structural/read-back checks"
        except ImportError:
            pass
        except Exception as exc:
            errors.append({"code": "RDFLIB_PARSE_FAILURE", "message": str(exc)})
    return {"parser": parser, "expected_quads": len(expected), "errors": errors}
