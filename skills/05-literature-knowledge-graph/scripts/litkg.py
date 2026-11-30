#!/usr/bin/env python3
"""Deterministic, standard-library literature knowledge-graph workflow.

The Agent, not this script, performs semantic reading and writes draft.json.
This program registers JATS anchors, validates evidence and identity decisions,
builds stable-ID JSON/GraphML, executes bounded graph queries, and finalizes the
runtime result.json.  It never calls a model, network service, or PDF parser.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path

SCHEMA_VERSION = "litkg-1.0"
ENGINE = "litkg-stdlib-query-v1"
KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,179}$")
ENTITY_TYPES = {
    "researcher", "material", "material_sample", "method", "task", "metric",
    "conclusion", "model", "model_instance", "dataset", "dataset_version",
    "condition", "measurement", "other",
}
IDENTITY_SCOPES = {
    "concept", "physical_sample", "model_instance", "dataset_version",
    "condition_instance", "measurement", "occurrence", "person", "other",
}
INSTANCE_SCOPES = IDENTITY_SCOPES - {"concept", "person"}
RELATIONS = {
    "prepared_using": ({"material_sample"}, {"method"}),
    "under_condition": ({"material_sample", "model_instance", "measurement", "method"}, {"condition"}),
    "uses_task": ({"material_sample", "model_instance", "method", "dataset_version"}, {"task"}),
    "has_measurement": ({"material_sample", "model_instance", "dataset_version"}, {"measurement"}),
    "measures": ({"measurement"}, {"metric", "task"}),
    "outperforms": ({"material_sample", "model_instance", "method"}, {"material_sample", "model_instance", "method"}),
    "compares": ({"material_sample", "model_instance", "method", "conclusion"}, {"material_sample", "model_instance", "method", "conclusion"}),
    "supports": ({"measurement", "conclusion"}, {"conclusion"}),
    "contradicts": ({"measurement", "conclusion"}, {"measurement", "conclusion"}),
    "derived_from": ({"material_sample", "model_instance", "dataset_version", "conclusion"}, {"material_sample", "model", "dataset", "dataset_version", "method"}),
    "part_of": ({"material", "method", "task", "metric", "conclusion", "model", "dataset"}, {"material", "method", "task", "conclusion", "model", "dataset"}),
    "reports": ({"conclusion", "measurement"}, {"task", "metric", "conclusion"}),
}
EVIDENCE_STRENGTHS = {"direct", "direct_limited", "indirect_inference", "conflicting"}
MODALITIES = {"asserted", "hedged", "speculative", "negated"}
MERGE_BASES = {"explicit_cross_source_identity", "explicit_alias_declaration", "shared_persistent_identifier"}


class KGError(Exception):
    def __init__(self, message, exit_code=2, findings=None):
        super().__init__(message)
        self.exit_code = exit_code
        self.findings = findings or []


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise KGError(f"Missing JSON file: {path}")
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise KGError(f"Invalid UTF-8 JSON {path}: {exc}")


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")
    tmp.replace(path)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def stable_id(prefix, kind, key):
    return prefix + hashlib.sha256((kind + "\0" + key).encode("utf-8")).hexdigest()[:16]


def find_named(root, name):
    direct = root / name
    if direct.is_file():
        return direct
    matches = sorted(p for p in root.rglob(name) if p.is_file())
    if len(matches) > 1:
        raise KGError(f"Ambiguous {name}: {', '.join(map(str, matches))}")
    return matches[0] if matches else None


def resolve_material(input_dir, manifest_path, name):
    candidate = manifest_path.parent / name
    if candidate.is_file():
        return candidate
    candidate = input_dir / name
    if candidate.is_file():
        return candidate
    found = find_named(input_dir, Path(name).name)
    if found:
        return found
    raise KGError(f"Manifest material not found: {name}")


def text_value(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return "".join(value)
    return None


def paragraphs_from_json(obj):
    """Read paragraph objects without treating aggregate format copies as new sources."""
    found = []

    def walk(x):
        if isinstance(x, dict):
            text = text_value(x.get("text", x.get("content")))
            pid = x.get("paragraph_id")
            if pid is None and text is not None and x.get("id") is not None:
                pid = x.get("id")
            if isinstance(pid, str) and isinstance(text, str):
                found.append({"paragraph_id": pid, "text": text, "section": x.get("section", "not_reported")})
            for value in x.values():
                if isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(x, list):
            for value in x:
                walk(value)
    walk(obj)
    return found


def paragraphs_from_xml(path):
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise KGError(f"Cannot parse JATS XML {path}: {exc}")
    found = []
    for elem in root.iter():
        if elem.tag.rsplit("}", 1)[-1] != "p" or not elem.get("id"):
            continue
        text = "".join(elem.itertext())
        found.append({"paragraph_id": elem.get("id"), "text": text, "section": "not_reported"})
    return found


def base_result(context, status="partial"):
    contract = copy.deepcopy(context.get("output_contract"))
    result = {
        "case_id": context["case_id"],
        "status": status,
        "answer": {"summary": "Initialization checkpoint; semantic graph not yet validated."},
        "sources": copy.deepcopy(context.get("sources", [])),
        "uncertainty": copy.deepcopy(context.get("ingest_uncertainty", [])),
        "change_records": [],
        "output_contract": contract,
        "schema_version": SCHEMA_VERSION,
    }
    required = contract.get("required_fields", []) if isinstance(contract, dict) else []
    for key in required:
        if key not in result:
            result[key] = None
    return result


def cmd_init(args):
    input_dir = Path(args.input)
    work = Path(args.work)
    output = Path(args.output)
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case = load_json(case_path)
    if not isinstance(case, dict) or not isinstance(case.get("case_id"), str):
        raise KGError("case.json must contain string case_id")
    try:
        task_text = task_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise KGError(f"Cannot read task.md: {exc}")
    if (work / "run_context.json").exists():
        raise KGError("Refusing to overwrite an existing work/run_context.json; use a new work directory")
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    contract = case.get("output_contract")
    if contract is None:
        contract_path = find_named(input_dir, "output_contract.json")
        contract = load_json(contract_path) if contract_path else {}
    manifest_path = find_named(input_dir, "corpus-manifest.json")
    manifest = load_json(manifest_path) if manifest_path else None
    entries = manifest.get("sources", []) if isinstance(manifest, dict) else []
    if not entries:
        for index, name in enumerate(("primary-material.json", "secondary-material.json")):
            path = find_named(input_dir, name)
            if path:
                obj = load_json(path)
                entries.append({"source_id": obj.get("source_id", f"source-{index+1}"), "material_file": name})
    if len(entries) < 2:
        raise KGError("Revised input requires two independently identified papers; fewer than two material entries found", 1)

    sources, anchors, ingest_uncertainty = [], [], []
    seen_source_ids = set()
    for index, entry in enumerate(entries):
        source_id = entry.get("source_id")
        if not isinstance(source_id, str) or not source_id:
            raise KGError(f"Missing source_id for material entry {index}", 1)
        if source_id in seen_source_ids:
            raise KGError(f"Duplicate source_id in corpus manifest: {source_id}", 1)
        seen_source_ids.add(source_id)
        material_name = entry.get("material_file", entry.get("file"))
        if not material_name:
            raise KGError(f"No material_file for {source_id}")
        if manifest_path:
            material_path = resolve_material(input_dir, manifest_path, material_name)
        else:
            material_path = find_named(input_dir, Path(material_name).name)
        raw = material_path.read_bytes()
        actual_hash = sha256_bytes(raw)
        declared_hash = entry.get("sha256", entry.get("source_hash"))
        if declared_hash and declared_hash != actual_hash:
            raise KGError(f"Source hash mismatch for {source_id}: declared {declared_hash}, actual {actual_hash}", 1)
        material = None
        if material_path.suffix.lower() == ".json":
            material = load_json(material_path)
            paragraphs = paragraphs_from_json(material)
        elif material_path.suffix.lower() in {".xml", ".jats"}:
            paragraphs = paragraphs_from_xml(material_path)
        else:
            raise KGError(f"Unsupported source material {material_path}; supply JATS JSON/XML with paragraph_id", 1)
        material_meta = material.get("metadata", {}) if isinstance(material, dict) else {}
        # Root bibliographic fields belong only to the first paper.  They are
        # never a fallback for the secondary source.
        metadata = {
            "title": entry.get("title", material_meta.get("title")),
            "doi": entry.get("doi", material_meta.get("doi")),
            "authors": entry.get("authors", material_meta.get("authors")),
            "license": entry.get("license", material_meta.get("license")),
        }
        if index == 0:
            for field in ("title", "doi", "authors"):
                if metadata[field] is None:
                    metadata[field] = case.get(field)
        source = {
            "source_id": source_id,
            "material_file": material_path.name,
            "sha256": actual_hash,
            "metadata": metadata,
            "paragraph_count": 0,
            "position_kind": "JATS_paragraph",
        }
        local_pids = set()
        for para in paragraphs:
            pid, text = para["paragraph_id"], para["text"]
            if not pid or not text.strip():
                raise KGError(f"Empty paragraph_id/text in {source_id}", 1)
            if pid in local_pids:
                raise KGError(f"Duplicate paragraph_id within {source_id}: {pid}", 1)
            local_pids.add(pid)
            anchors.append({
                "source_id": source_id,
                "paragraph_id": pid,
                "section": para.get("section", "not_reported"),
                "text": text,
                "text_sha256": sha256_bytes(text.encode("utf-8")),
                "locator_type": "JATS_paragraph",
                "material_file": material_path.name,
            })
        if not anchors or not local_pids:
            raise KGError(f"No JATS paragraphs extracted for {source_id}", 1)
        source["paragraph_count"] = len(local_pids)
        sources.append(source)

    context = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case["case_id"],
        "case_sha256": sha256_bytes(case_path.read_bytes()),
        "task_sha256": sha256_bytes(task_path.read_bytes()),
        "output_contract": contract,
        "sources": sources,
        "ingest_uncertainty": ingest_uncertainty,
        "synthetic_example": bool(case["case_id"].startswith("synthetic-")),
    }
    write_json(work / "run_context.json", context)
    write_json(work / "sources.json", sources)
    write_json(work / "anchors.json", anchors)
    result = base_result(context)
    result["answer"]["registered_paragraphs"] = len(anchors)
    write_json(output / "result.json", result)
    print(f"Initialized {len(sources)} independent sources and {len(anchors)} JATS anchors; semantic draft still required.")


def anchor_index(anchors):
    return {(a["source_id"], a["paragraph_id"]): a for a in anchors}


def validate_evidence(items, anchors, path, errors, require=True):
    if not isinstance(items, list) or (require and not items):
        errors.append({"code": "EVIDENCE_REQUIRED", "path": path, "message": "A non-empty evidence list is required"})
        return
    for i, ev in enumerate(items):
        ep = f"{path}[{i}]"
        if not isinstance(ev, dict):
            errors.append({"code": "EVIDENCE_TYPE", "path": ep, "message": "Evidence must be an object"})
            continue
        sid, pid, quote = ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote")
        anchor = anchors.get((sid, pid))
        if not anchor:
            errors.append({"code": "UNKNOWN_ANCHOR", "path": ep, "message": f"No JATS anchor {sid}/{pid}"})
            continue
        if ev.get("locator_type") != "JATS_paragraph":
            errors.append({"code": "LOCATOR_TYPE", "path": ep, "message": "Position must be JATS_paragraph, not a PDF page"})
        if not isinstance(quote, str) or not quote or quote not in anchor["text"]:
            errors.append({"code": "QUOTE_MISMATCH", "path": ep, "message": "quote must be an exact continuous substring of the registered paragraph"})
        if len(quote or "") > 600:
            errors.append({"code": "QUOTE_TOO_LONG", "path": ep, "message": "Use a short sufficient quote, not a whole section"})


def node_origins(node):
    return sorted({e["source_id"] for e in node.get("evidence", [])})


def source_contexts(node):
    contexts = []
    for sid in node_origins(node):
        contexts.append({"source_id": sid, "local_name": node["canonical_name"], "node_key": node["node_key"]})
    return contexts


def merge_nodes(nodes, candidates, previous, anchors, errors):
    by_key = {n["node_key"]: n for n in nodes}
    parent = {key: key for key in by_key}

    def root(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    decisions, change_records = [], []
    for i, candidate in enumerate(candidates):
        path = f"$.alias_candidates[{i}]"
        if not isinstance(candidate, dict):
            errors.append({"code": "CANDIDATE_TYPE", "path": path, "message": "Candidate must be an object"})
            continue
        left, right = candidate.get("left_key"), candidate.get("right_key")
        decision = candidate.get("decision")
        if left not in by_key or right not in by_key or left == right:
            errors.append({"code": "CANDIDATE_KEYS", "path": path, "message": "left_key/right_key must name two distinct existing nodes"})
            continue
        validate_evidence(candidate.get("evidence"), anchors, path + ".evidence", errors)
        if decision not in {"merge", "keep_distinct", "conflict", "pending"}:
            errors.append({"code": "CANDIDATE_DECISION", "path": path, "message": "Unknown candidate decision"})
            continue
        decisions.append(copy.deepcopy(candidate))
        record_base = {"left_key": left, "right_key": right, "decision": decision, "rationale": candidate.get("rationale", "")}
        if decision in {"keep_distinct", "conflict", "pending"}:
            change_records.append({"record_type": {"keep_distinct": "alias_kept_distinct", "conflict": "identity_conflict_retained", "pending": "alias_decision_pending"}[decision], **record_base})
            continue
        a, b = by_key[root(left)], by_key[root(right)]
        if candidate.get("basis") not in MERGE_BASES:
            errors.append({"code": "INSUFFICIENT_MERGE_BASIS", "path": path, "message": "Merging requires explicit identity/alias/persistent-Identifier evidence; shared name is insufficient"})
            continue
        if not candidate.get("rationale") or len(candidate["rationale"].strip()) < 12:
            errors.append({"code": "MERGE_RATIONALE_REQUIRED", "path": path, "message": "Provide a specific human-readable merge rationale"})
        if a["entity_type"] != b["entity_type"] or a["identity_scope"] != b["identity_scope"]:
            errors.append({"code": "MERGE_TYPE_CONFLICT", "path": path, "message": "Cannot merge different entity types or identity scopes"})
            continue
        if a["identity_scope"] in INSTANCE_SCOPES and a.get("instance_key") != b.get("instance_key"):
            errors.append({"code": "INSTANCE_MERGE_BLOCKED", "path": path, "message": f"Different instance_key values block merge: {a.get('instance_key')} != {b.get('instance_key')}"})
            continue
        origins_a, origins_b = set(node_origins(a)), set(node_origins(b))
        ev_sources = {e.get("source_id") for e in candidate.get("evidence", [])}
        if origins_a != origins_b and not (origins_a | origins_b) <= ev_sources:
            errors.append({"code": "CROSS_SOURCE_MERGE_EVIDENCE", "path": path, "message": "Cross-paper merge candidate evidence must independently cover both source_ids"})
        if a.get("attributes", {}) != b.get("attributes", {}):
            if a.get("attributes") and b.get("attributes"):
                errors.append({"code": "MERGE_ATTRIBUTE_CONFLICT", "path": path, "message": "Different attributes are retained as distinct nodes; no value overwriting or aggregation"})
                continue
        survivor = candidate.get("survivor_key")
        if survivor not in {a["node_key"], b["node_key"]}:
            errors.append({"code": "SURVIVOR_KEY", "path": path, "message": "survivor_key must be left_key or right_key (or their current merge root)"})
            continue
        loser = b if survivor == a["node_key"] else a
        keep = a if loser is b else b
        if previous:
            old_keys = {n.get("node_key") for n in previous.get("nodes", [])}
            if loser["node_key"] in old_keys and keep["node_key"] not in old_keys:
                errors.append({"code": "UNSTABLE_SURVIVOR", "path": path, "message": "Incremental merge must retain the previously existing node_key as survivor"})
                continue
        aliases = keep.get("aliases", []) + loser.get("aliases", []) + [loser["canonical_name"]]
        keep["aliases"] = sorted(set(aliases), key=lambda x: (x.casefold(), x))
        keep["evidence"] = keep.get("evidence", []) + loser.get("evidence", [])
        keep["merged_from"] = sorted(set(keep.get("merged_from", []) + loser.get("merged_from", []) + [loser["node_key"]]))
        keep["source_contexts"] = keep.get("source_contexts", source_contexts(keep)) + loser.get("source_contexts", source_contexts(loser))
        if not keep.get("attributes"):
            keep["attributes"] = copy.deepcopy(loser.get("attributes", {}))
        parent[loser["node_key"]] = keep["node_key"]
        change_records.append({"record_type": "alias_merged", **record_base, "survivor_key": keep["node_key"], "retired_key": loser["node_key"]})

    merged, remap = [], {}
    for node in nodes:
        r = root(node["node_key"])
        remap[node["node_key"]] = r
        if r == node["node_key"]:
            if not node.get("source_contexts"):
                node["source_contexts"] = source_contexts(node)
            merged.append(node)
    return merged, remap, decisions, change_records


def make_change_record(kind, key, object_id):
    return {"record_id": stable_id("cr_", kind, key), "record_type": kind, "key": key, "id": object_id}


def graphml_document(graph):
    ns = "http://graphml.graphdrawing.org/xmlns"
    ET.register_namespace("", ns)
    root = ET.Element(f"{{{ns}}}graphml")
    attrs = [
        ("node_key", "node"), ("label", "node"), ("entity_type", "node"),
        ("identity_scope", "node"), ("evidence_json", "node"),
        ("relation_type", "edge"), ("conditions_json", "edge"),
        ("evidence_strength", "edge"), ("evidence_json", "edge"),
    ]
    for index, (name, domain) in enumerate(attrs):
        ET.SubElement(root, f"{{{ns}}}key", {"id": f"d{index}", "for": domain, "attr.name": name, "attr.type": "string"})
    key_ids = {(name, domain): f"d{i}" for i, (name, domain) in enumerate(attrs)}
    g = ET.SubElement(root, f"{{{ns}}}graph", {"id": graph["case_id"], "edgedefault": "directed"})
    for node in graph["nodes"]:
        n = ET.SubElement(g, f"{{{ns}}}node", {"id": node["node_id"]})
        values = {
            "node_key": node["node_key"], "label": node["canonical_name"],
            "entity_type": node["entity_type"], "identity_scope": node["identity_scope"],
            "evidence_json": json.dumps(node["evidence"], ensure_ascii=False, sort_keys=True),
        }
        for name, value in values.items():
            ET.SubElement(n, f"{{{ns}}}data", {"key": key_ids[(name, "node")]}).text = value
    for edge in graph["edges"]:
        e = ET.SubElement(g, f"{{{ns}}}edge", {"id": edge["edge_id"], "source": edge["subject_id"], "target": edge["object_id"]})
        values = {
            "relation_type": edge["relation_type"],
            "conditions_json": json.dumps(edge.get("conditions", []), ensure_ascii=False, sort_keys=True),
            "evidence_strength": edge["evidence_strength"],
            "evidence_json": json.dumps(edge["evidence"], ensure_ascii=False, sort_keys=True),
        }
        for name, value in values.items():
            ET.SubElement(e, f"{{{ns}}}data", {"key": key_ids[(name, "edge")]}).text = value
    return ET.ElementTree(root)


def comparable(item, identifier):
    x = copy.deepcopy(item)
    x.pop(identifier, None)
    return x


def cmd_build(args):
    work, output = Path(args.work), Path(args.output)
    context = load_json(work / "run_context.json")
    try:
        draft = load_json(Path(args.draft))
        if draft.get("case_id") != context["case_id"]:
            raise KGError("Draft case_id differs from run context", 1)
        anchors_list = load_json(work / "anchors.json")
        anchors = anchor_index(anchors_list)
        errors = []
        nodes = copy.deepcopy(draft.get("nodes", []))
        edges = copy.deepcopy(draft.get("edges", []))
        candidates = draft.get("alias_candidates", [])
        if not nodes or not isinstance(nodes, list):
            errors.append({"code": "NODES_REQUIRED", "path": "$.nodes", "message": "At least one node is required"})
        if not isinstance(edges, list) or not isinstance(candidates, list):
            errors.append({"code": "DRAFT_SHAPE", "path": "$", "message": "edges and alias_candidates must be arrays"})
            raise KGError("Invalid draft shape", 1, errors)
        seen = set()
        for i, node in enumerate(nodes):
            path = f"$.nodes[{i}]"
            key = node.get("node_key")
            if not isinstance(key, str) or not KEY_RE.match(key):
                errors.append({"code": "NODE_KEY", "path": path, "message": "Invalid or missing node_key"})
            elif key in seen:
                errors.append({"code": "DUPLICATE_NODE_KEY", "path": path, "message": key})
            seen.add(key)
            if not node.get("canonical_name"):
                errors.append({"code": "CANONICAL_NAME", "path": path, "message": "canonical_name required"})
            if node.get("entity_type") not in ENTITY_TYPES:
                errors.append({"code": "ENTITY_TYPE", "path": path, "message": "Uncontrolled entity_type"})
            if node.get("identity_scope") not in IDENTITY_SCOPES:
                errors.append({"code": "IDENTITY_SCOPE", "path": path, "message": "Uncontrolled identity_scope"})
            elif node["identity_scope"] in INSTANCE_SCOPES and not node.get("instance_key"):
                errors.append({"code": "INSTANCE_KEY", "path": path, "message": "Instance-scoped nodes require a discriminating instance_key"})
            validate_evidence(node.get("evidence"), anchors, path + ".evidence", errors)
            if node.get("identity_scope") == "measurement":
                if len(node_origins(node)) != 1:
                    errors.append({"code": "MEASUREMENT_AGGREGATION", "path": path, "message": "A measurement node cannot aggregate evidence from different papers"})
                value = node.get("attributes", {}).get("value")
                if isinstance(value, (list, dict)):
                    errors.append({"code": "MEASUREMENT_VALUE", "path": path, "message": "Keep each experimental value in its own scalar measurement node"})
            forbidden = {"aggregate_value", "pooled_value", "mean_across_sources"} & set(node.get("attributes", {}))
            if forbidden:
                errors.append({"code": "CROSS_SOURCE_AGGREGATION", "path": path, "message": f"Forbidden aggregation attributes: {sorted(forbidden)}"})
        previous_hash = sha256_bytes(Path(args.previous).read_bytes()) if args.previous else None
        previous = load_json(args.previous) if args.previous else None
        nodes, remap, decisions, identity_changes = merge_nodes(nodes, candidates, previous, anchors, errors)
        by_key = {n["node_key"]: n for n in nodes}
        edge_seen = set()
        for i, edge in enumerate(edges):
            path = f"$.edges[{i}]"
            key = edge.get("edge_key")
            if not isinstance(key, str) or not KEY_RE.match(key) or key in edge_seen:
                errors.append({"code": "EDGE_KEY", "path": path, "message": "Missing, invalid, or duplicate edge_key"})
            edge_seen.add(key)
            edge["subject_key"] = remap.get(edge.get("subject_key"), edge.get("subject_key"))
            edge["object_key"] = remap.get(edge.get("object_key"), edge.get("object_key"))
            if edge["subject_key"] not in by_key or edge["object_key"] not in by_key:
                errors.append({"code": "EDGE_ENDPOINT", "path": path, "message": "Unknown subject/object node_key"})
                continue
            relation = edge.get("relation_type")
            if relation not in RELATIONS:
                errors.append({"code": "RELATION_TYPE", "path": path, "message": "Uncontrolled relation_type"})
            else:
                subject_types, object_types = RELATIONS[relation]
                if by_key[edge["subject_key"]]["entity_type"] not in subject_types or by_key[edge["object_key"]]["entity_type"] not in object_types:
                    errors.append({"code": "RELATION_DOMAIN_RANGE", "path": path, "message": f"Invalid domain/range for directed {relation}"})
            if edge.get("direction") != "subject_to_object":
                errors.append({"code": "EDGE_DIRECTION", "path": path, "message": "direction must explicitly be subject_to_object"})
            if edge.get("evidence_strength") not in EVIDENCE_STRENGTHS:
                errors.append({"code": "EVIDENCE_STRENGTH", "path": path, "message": "Uncontrolled evidence_strength"})
            if edge.get("modality") not in MODALITIES:
                errors.append({"code": "MODALITY", "path": path, "message": "Uncontrolled modality"})
            if edge.get("evidence_strength") == "indirect_inference" and not edge.get("inference_rationale"):
                errors.append({"code": "INFERENCE_RATIONALE", "path": path, "message": "Indirect inference needs a rationale and must not masquerade as a direct quote"})
            if not isinstance(edge.get("conditions"), list):
                errors.append({"code": "CONDITIONS", "path": path, "message": "conditions must be an array (empty only when genuinely unqualified)"})
            validate_evidence(edge.get("evidence"), anchors, path + ".evidence", errors)
            if edge["subject_key"] == edge["object_key"]:
                errors.append({"code": "MERGE_CREATED_SELF_LOOP", "path": path, "message": "Review and remove an edge whose endpoints were merged"})
        uncertainty = copy.deepcopy(draft.get("uncertainty", []))
        if not isinstance(uncertainty, list):
            errors.append({"code": "UNCERTAINTY", "path": "$.uncertainty", "message": "uncertainty must be an array"})
            uncertainty = []
        for i, item in enumerate(uncertainty):
            if item.get("evidence"):
                validate_evidence(item["evidence"], anchors, f"$.uncertainty[{i}].evidence", errors, require=False)
        if any(c.get("decision") == "pending" for c in candidates):
            uncertainty.append({"type": "pending_alias_decision", "description": "At least one alias candidate remains pending and was not merged."})
        if errors:
            raise KGError(f"Draft validation failed with {len(errors)} finding(s)", 1, errors)

        old_nodes = {n["node_key"]: n for n in previous.get("nodes", [])} if previous else {}
        old_edges = {e["edge_key"]: e for e in previous.get("edges", [])} if previous else {}
        out_nodes = []
        for node in sorted(nodes, key=lambda n: n["node_key"]):
            node["node_id"] = old_nodes.get(node["node_key"], {}).get("node_id", stable_id("n_", "node", node["node_key"]))
            out_nodes.append(node)
        node_ids = {n["node_key"]: n["node_id"] for n in out_nodes}
        out_edges = []
        for edge in sorted(edges, key=lambda e: e["edge_key"]):
            edge["edge_id"] = old_edges.get(edge["edge_key"], {}).get("edge_id", stable_id("e_", "edge", edge["edge_key"]))
            edge["subject_id"] = node_ids[edge["subject_key"]]
            edge["object_id"] = node_ids[edge["object_key"]]
            out_edges.append(edge)
        if len({n["node_id"] for n in out_nodes}) != len(out_nodes) or len({e["edge_id"] for e in out_edges}) != len(out_edges):
            raise KGError("Stable ID collision detected", 1)
        changes = identity_changes
        for node in out_nodes:
            old = old_nodes.get(node["node_key"])
            if old is None:
                changes.append(make_change_record("node_added", node["node_key"], node["node_id"]))
            elif comparable(old, "node_id") != comparable(node, "node_id"):
                changes.append(make_change_record("node_updated", node["node_key"], node["node_id"]))
        for edge in out_edges:
            old = old_edges.get(edge["edge_key"])
            if old is None:
                changes.append(make_change_record("edge_added", edge["edge_key"], edge["edge_id"]))
            elif comparable(old, "edge_id") != comparable(edge, "edge_id"):
                changes.append(make_change_record("edge_updated", edge["edge_key"], edge["edge_id"]))
        for key, old in old_nodes.items():
            if key not in node_ids and not any(c.get("retired_key") == key for c in changes):
                changes.append(make_change_record("node_removed", key, old["node_id"]))
        current_edge_keys = {e["edge_key"] for e in out_edges}
        for key, old in old_edges.items():
            if key not in current_edge_keys:
                changes.append(make_change_record("edge_removed", key, old["edge_id"]))
        graph = {
            "schema_version": SCHEMA_VERSION,
            "case_id": context["case_id"],
            "synthetic_example": context.get("synthetic_example", False),
            "nodes": out_nodes,
            "edges": out_edges,
            "alias_decisions": decisions,
            "change_records": sorted(changes, key=lambda x: json.dumps(x, sort_keys=True)),
            "uncertainty": context.get("ingest_uncertainty", []) + uncertainty,
        }
        if previous:
            graph["previous_graph_sha256"] = previous_hash
        write_json(output / "graph.json", graph)
        tree = graphml_document(graph)
        tree.write(output / "graph.graphml", encoding="utf-8", xml_declaration=True)
        ET.parse(output / "graph.graphml")

        query_results = []
        if args.queries:
            requests = load_json(args.queries)
            query_results = execute_queries(graph, requests)
            write_json(output / "query-results.json", {"engine": ENGINE, "results": query_results})
        contract = context.get("output_contract", {})
        minimum = contract.get("minimum_executed_queries", 3) if isinstance(contract, dict) else 3
        complete = len(query_results) >= minimum
        status = "success" if complete else "partial"
        result = base_result(context, status)
        result.update({
            "answer": {
                "summary": "Evidence-bound graph built and queried; no cross-paper numerical aggregation performed." if complete else "Graph built; more executed queries are required by the contract.",
                "node_count": len(out_nodes), "edge_count": len(out_edges),
                "executed_query_count": len(query_results),
                "no_result_query_ids": [q["query_id"] for q in query_results if q["status"] == "no_results"],
                "editable_artifacts": ["graph.json", "graph.graphml", "query-results.json"] if args.queries else ["graph.json", "graph.graphml"],
            },
            "uncertainty": graph["uncertainty"],
            "change_records": graph["change_records"],
            "queries": query_results,
            "validation": {
                "engine": "litkg-stdlib-validator-v1", "status": "passed",
                "checks": ["exact_JATS_quotes", "source_paragraph_ownership", "controlled_relations_and_direction", "instance_merge_guard", "stable_IDs", "GraphML_XML_parse", "query_execution"],
                "official_test": False,
            },
        })
        write_json(output / "result.json", result)
        print(f"Built {len(out_nodes)} nodes, {len(out_edges)} edges; executed {len(query_results)} queries; status={status}.")
    except KGError as exc:
        if exc.exit_code == 1:
            findings = exc.findings or [{"code": "BUILD_FAILED", "path": "$", "message": str(exc)}]
            write_json(work / "validation-errors.json", findings)
            result = base_result(context, "error")
            result["answer"] = {"summary": "Build failed; no invalid graph was finalized.", "validation_errors": findings}
            write_json(output / "result.json", result)
        raise


def request_list(requests):
    if isinstance(requests, list):
        return requests
    if isinstance(requests, dict) and isinstance(requests.get("queries"), list):
        return requests["queries"]
    if isinstance(requests, dict):
        return [requests]
    raise KGError("Query request must be an object, array, or {queries:[...]}")


def execute_queries(graph, requests):
    reqs = request_list(requests)
    if not reqs:
        raise KGError("At least one query request is required")
    results, seen = [], set()
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    by_id = {n["node_id"]: n for n in nodes}

    def target_ids(value):
        if value is None:
            return None
        needle = str(value).casefold()
        return {n["node_id"] for n in nodes if needle in {n["node_id"].casefold(), n["node_key"].casefold(), n["canonical_name"].casefold()} | {a.casefold() for a in n.get("aliases", [])}}

    def evidence_records(sub_nodes, sub_edges):
        records = []
        for owner_type, items, id_field in (("node", sub_nodes, "node_id"), ("edge", sub_edges, "edge_id")):
            for item in items:
                for ev in item.get("evidence", []):
                    records.append({"owner_type": owner_type, "owner_id": item[id_field], **copy.deepcopy(ev)})
        return sorted(records, key=lambda x: (x["owner_type"], x["owner_id"], x["source_id"], x["paragraph_id"], x["quote"]))

    def finish(req, status, sub_nodes, sub_edges, extra=None):
        source_ids = sorted({e["source_id"] for e in evidence_records(sub_nodes, sub_edges)})
        out = {
            "query_id": req.get("query_id"), "query_type": req.get("query_type"),
            "engine": ENGINE, "status": status, "parameters": req.get("parameters", {}),
            "source_ids": source_ids,
            "subgraph": {"nodes": sub_nodes, "edges": sub_edges},
            "evidence_records": evidence_records(sub_nodes, sub_edges),
        }
        if extra:
            out.update(extra)
        return out

    for i, req in enumerate(reqs):
        if not isinstance(req, dict) or not isinstance(req.get("query_id"), str) or not req["query_id"]:
            raise KGError(f"Query {i} requires a non-empty query_id")
        if req["query_id"] in seen:
            raise KGError(f"Duplicate query_id: {req['query_id']}")
        seen.add(req["query_id"])
        qtype, params = req.get("query_type"), req.get("parameters", {})
        if qtype not in {"evidence_neighborhood", "relation_search", "cross_source_evidence"}:
            raise KGError(f"Unknown query_type for {req['query_id']}: {qtype}")
        if not isinstance(params, dict):
            raise KGError(f"parameters must be an object for {req['query_id']}")
        if qtype == "evidence_neighborhood":
            if not params.get("target"):
                raise KGError(f"evidence_neighborhood requires target: {req['query_id']}")
            matched = target_ids(params["target"])
            if not matched:
                results.append(finish(req, "no_results", [], [], {"reason": "No exact node ID/key/name/alias match"}))
                continue
            if len(matched) > 1 and params["target"] not in by_id:
                results.append(finish(req, "ambiguous", [], [], {"candidate_node_ids": sorted(matched), "reason": "Resolve the ambiguous name to a stable node_id; no automatic merge performed"}))
                continue
            depth = params.get("depth", 1)
            if not isinstance(depth, int) or not 0 <= depth <= 3:
                raise KGError(f"depth must be integer 0..3: {req['query_id']}")
            selected, queue = set(matched), deque((n, 0) for n in matched)
            while queue:
                current, d = queue.popleft()
                if d == depth:
                    continue
                for edge in edges:
                    other = None
                    if edge["subject_id"] == current:
                        other = edge["object_id"]
                    elif edge["object_id"] == current:
                        other = edge["subject_id"]
                    if other and other not in selected:
                        selected.add(other)
                        queue.append((other, d + 1))
            sub_edges = [e for e in edges if e["subject_id"] in selected and e["object_id"] in selected]
            sub_nodes = [n for n in nodes if n["node_id"] in selected]
            results.append(finish(req, "success", sub_nodes, sub_edges))
        elif qtype == "relation_search":
            relation = params.get("relation_type")
            if relation is not None and relation not in RELATIONS:
                raise KGError(f"Unknown relation_type in query {req['query_id']}: {relation}")
            subject = target_ids(params.get("subject")) if params.get("subject") is not None else None
            obj = target_ids(params.get("object")) if params.get("object") is not None else None
            if (params.get("subject") is not None and not subject) or (params.get("object") is not None and not obj):
                results.append(finish(req, "no_results", [], [], {"reason": "Subject or object target is absent"}))
                continue
            if (subject is not None and len(subject) > 1) or (obj is not None and len(obj) > 1):
                results.append(finish(req, "ambiguous", [], [], {"reason": "Subject/object name is ambiguous; use stable node_id"}))
                continue
            source_id, condition = params.get("source_id"), params.get("condition_contains", "").casefold()
            matched_edges = []
            for edge in edges:
                if relation and edge["relation_type"] != relation:
                    continue
                if subject is not None and edge["subject_id"] not in subject:
                    continue
                if obj is not None and edge["object_id"] not in obj:
                    continue
                if source_id and source_id not in {e["source_id"] for e in edge["evidence"]}:
                    continue
                if condition and condition not in " ".join(edge.get("conditions", [])).casefold():
                    continue
                matched_edges.append(edge)
            selected = {x for e in matched_edges for x in (e["subject_id"], e["object_id"])}
            sub_nodes = [n for n in nodes if n["node_id"] in selected]
            status = "success" if matched_edges else "no_results"
            results.append(finish(req, status, sub_nodes, matched_edges, {} if matched_edges else {"reason": "No edge satisfies all relation, endpoint, source, and condition filters"}))
        else:
            if not params.get("target"):
                raise KGError(f"cross_source_evidence requires target: {req['query_id']}")
            matched = target_ids(params["target"])
            minimum = params.get("min_sources", 2)
            if not isinstance(minimum, int) or minimum < 2:
                raise KGError(f"min_sources must be an integer >=2: {req['query_id']}")
            if not matched:
                results.append(finish(req, "no_results", [], [], {"reason": "Target absent"}))
                continue
            if len(matched) > 1:
                results.append(finish(req, "ambiguous", [], [], {"candidate_node_ids": sorted(matched), "reason": "Unmerged duplicate names remain distinct"}))
                continue
            sub_nodes = [by_id[n] for n in sorted(matched)]
            sub_edges = [e for e in edges if e["subject_id"] in matched or e["object_id"] in matched]
            endpoint_ids = {x for e in sub_edges for x in (e["subject_id"], e["object_id"])}
            sub_nodes = [n for n in nodes if n["node_id"] in endpoint_ids]
            # Threshold applies to evidence attached to the target node itself;
            # neighboring nodes from another paper do not manufacture cross-
            # paper support for the target's identity.
            found = sorted({e["source_id"] for n in sub_nodes if n["node_id"] in matched for e in n.get("evidence", [])})
            if len(found) >= minimum:
                results.append(finish(req, "success", sub_nodes, sub_edges, {"matched_node_evidence_source_ids": found, "min_sources": minimum}))
            else:
                results.append(finish(req, "no_results", [], [], {"reason": f"Only {len(found)} independent target-node evidence source(s); {minimum} required", "matched_node_evidence_source_ids": found}))
    return results


def cmd_query(args):
    graph = load_json(args.graph)
    results = execute_queries(graph, load_json(args.requests))
    payload = {"engine": ENGINE, "results": results}
    write_json(args.output, payload)
    counts = {s: sum(1 for r in results if r["status"] == s) for s in ("success", "no_results", "ambiguous")}
    print(f"Executed {len(results)} queries: {counts}")


def cmd_check_result(args):
    result = load_json(args.result)
    contract = result.get("output_contract", {})
    required = contract.get("required_fields", ["case_id", "status", "answer", "sources", "uncertainty", "change_records"])
    missing = [key for key in required if key not in result]
    if missing:
        raise KGError(f"Result missing contract fields: {missing}", 1)
    if result.get("status") not in {"success", "partial", "unable_to_determine", "refused", "error"}:
        raise KGError("Invalid result status", 1)
    if len(result.get("sources", [])) < 2:
        raise KGError("Revised case result must retain two independent sources", 1)
    if result.get("status") == "success" and len(result.get("queries", [])) < contract.get("minimum_executed_queries", 3):
        raise KGError("Successful result has too few executed queries", 1)
    print("Result contract/status/source/query checks passed (local validator, not an official test).")


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Register independent sources and exact JATS anchors")
    init.add_argument("--input", required=True)
    init.add_argument("--work", required=True)
    init.add_argument("--output", required=True)
    init.set_defaults(func=cmd_init)
    build = sub.add_parser("build", help="Validate semantic draft and build/finalize graph")
    build.add_argument("--work", required=True)
    build.add_argument("--output", required=True)
    build.add_argument("--draft", required=True)
    build.add_argument("--previous", help="Previous graph.json for stable-ID incremental update")
    build.add_argument("--queries", help="JSON query instances to execute")
    build.set_defaults(func=cmd_build)
    query = sub.add_parser("query", help="Execute real bounded queries against graph.json")
    query.add_argument("--graph", required=True)
    query.add_argument("--requests", required=True)
    query.add_argument("--output", required=True)
    query.set_defaults(func=cmd_query)
    check = sub.add_parser("check-result", help="Check result contract and honest status")
    check.add_argument("--result", required=True)
    check.set_defaults(func=cmd_check_result)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        args.func(args)
        return 0
    except KGError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        for finding in exc.findings:
            print(json.dumps(finding, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return exc.exit_code
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
