#!/usr/bin/env python3
"""Run a bounded TeX/BibTeX/Biber loop with real logs and no stale PDF claims."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import time
from typing import Any

from common import VERSION, InputError, assert_no_symlink_path, assert_no_symlinks, command_display, contained_path, read_source, sha256_file, write_json
from parse_log import parse_bibliography_log, parse_log

ENGINES = {"pdflatex", "xelatex", "lualatex"}


def _remaining(deadline: float | None) -> float | None:
    return None if deadline is None else max(0.0, deadline - time.monotonic())


def _text_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)


def tool_version(tool: str, deadline: float | None = None) -> str | None:
    executable = shutil.which(tool)
    if not executable:
        return None
    remaining = _remaining(deadline)
    if remaining is not None and remaining <= 0:
        return "installed; version query skipped at case deadline"
    try:
        proc = subprocess.run([executable, "--version"], capture_output=True, text=True, errors="replace", timeout=min(15, remaining) if remaining is not None else 15, check=False)
        lines = _text_output(proc.stdout or proc.stderr).splitlines()
        return lines[0] if lines else "installed; empty version response"
    except (OSError, subprocess.TimeoutExpired):
        return "installed; version query failed"


def _run(argv: list[str], cwd: Path, env: dict[str, str], timeout: float, deadline: float | None = None) -> dict[str, Any]:
    remaining = _remaining(deadline)
    if remaining is not None:
        timeout = min(timeout, remaining)
    started = time.monotonic()
    if timeout <= 0:
        return {"argv": argv, "returncode": 124, "stdout": "", "stderr": "Case deadline exhausted before command start", "timeout": True, "timeout_seconds": max(0.0, timeout), "duration_seconds": 0.0}
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
        return {"argv": argv, "returncode": proc.returncode, "stdout": _text_output(proc.stdout), "stderr": _text_output(proc.stderr), "timeout": False, "timeout_seconds": timeout, "duration_seconds": time.monotonic() - started}
    except subprocess.TimeoutExpired as exc:
        return {"argv": argv, "returncode": 124, "stdout": _text_output(exc.stdout), "stderr": _text_output(exc.stderr), "timeout": True, "timeout_seconds": timeout, "duration_seconds": time.monotonic() - started}
    except OSError as exc:
        return {"argv": argv, "returncode": 127, "stdout": "", "stderr": str(exc), "timeout": False, "timeout_seconds": timeout, "duration_seconds": time.monotonic() - started}


def _clean_build(build: Path, work: Path) -> None:
    resolved = build.resolve()
    if resolved.parent != work.resolve() or resolved.name != "build":
        raise InputError("Build directory must be exactly work/build")
    if build.exists():
        if not (build / ".latex-qa-build").is_file():
            raise InputError("Refusing to clean an unmarked build directory")
        shutil.rmtree(build)
    build.mkdir(parents=True)
    (build / ".latex-qa-build").write_text("Owned by LaTeX Build QA; safe to replace.\n", encoding="utf-8")


def _aux_state(build: Path, stem: str) -> str:
    digest = hashlib.sha256()
    found = False
    for suffix in (".aux", ".bbl", ".bcf", ".toc", ".out", ".lof", ".lot"):
        path = build / f"{stem}{suffix}"
        if path.is_file():
            found = True
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest() if found else "absent"


def _valid_pdf(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 5 and path.read_bytes()[:5] == b"%PDF-"


def _normalize_pdf_id(path: Path) -> dict[str, Any]:
    """Replace only pdfTeX's path-sensitive 128-bit trailer ID in fixed-epoch mode."""
    data = path.read_bytes()
    pattern = re.compile(rb"/ID\s*\[\s*<([0-9A-Fa-f]{32})>\s*<([0-9A-Fa-f]{32})>\s*\]")
    matches = list(pattern.finditer(data))
    if len(matches) != 1:
        return {"applied": False, "reason": "Expected exactly one pair of 32-hex-digit PDF trailer IDs"}
    match = matches[0]
    zeroed = bytearray(data)
    for group in (1, 2):
        start, end = match.span(group)
        zeroed[start:end] = b"0" * 32
    normalized = hashlib.sha256(zeroed).hexdigest()[:32].upper().encode("ascii")
    changed = bytearray(data)
    for group in (1, 2):
        start, end = match.span(group)
        changed[start:end] = normalized
    path.write_bytes(changed)
    return {"applied": True, "field": "PDF trailer /ID only", "normalized_id": normalized.decode("ascii"), "method": "first 128 bits of SHA-256 over PDF with both IDs zeroed"}


def _dependencies(build: Path, stem: str, source: Path) -> list[dict[str, Any]]:
    fls = build / f"{stem}.fls"
    if not fls.is_file():
        return []
    paths = []
    for line in read_source(fls).splitlines():
        if line.startswith("INPUT "):
            value = line[6:].strip()
            if value:
                paths.append(Path(value))
    records = []
    seen = set()
    for path in paths:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)
        try:
            relative = resolved.relative_to(source.resolve()).as_posix()
            location = "project"
            display = relative
        except ValueError:
            location = "tex_distribution"
            display = str(resolved)
        if location == "tex_distribution" and resolved.suffix.lower() not in {".sty", ".cls", ".clo", ".def", ".cfg", ".bst", ".fd", ".tfm", ".pfb", ".otf", ".ttf"}:
            continue
        record: dict[str, Any] = {"path": display, "location": location, "sha256": sha256_file(resolved)}
        if resolved.suffix.lower() in {".sty", ".cls", ".bst"}:
            head = read_source(resolved)[:12000]
            version = re.search(r"\\Provides(?:Package|Class|ExplPackage)[^\n]*\[([^]]+)\]", head)
            if version:
                record["declared_version"] = version.group(1)
        records.append(record)
        if len(records) >= 400:
            records.append({"path": "dependency list truncated after 400 entries; full .fls is in the build log directory", "location": "limit"})
            break
    return records


def build_document(source: Path, root_relative: str, work: Path, logs: Path, engine: str = "pdflatex", max_runs: int = 6, timeout: float = 120, source_date_epoch: str | None = None, deadline: float | None = None) -> dict[str, Any]:
    source = source.resolve()
    work = work.resolve()
    logs = logs.resolve()
    root = contained_path(source, root_relative)
    if not root.is_file() or engine not in ENGINES:
        raise InputError("A real .tex root and supported engine are required")
    if not 1 <= max_runs <= 12:
        raise InputError("max_runs must be between 1 and 12")
    if timeout <= 0:
        raise InputError("timeout must be positive")
    work.mkdir(parents=True, exist_ok=True)
    assert_no_symlink_path(logs)
    logs.mkdir(parents=True, exist_ok=True)
    assert_no_symlink_path(logs)
    assert_no_symlinks(logs)
    build = work / "build"
    _clean_build(build, work)
    stem = root.stem
    expected_pdf = build / f"{stem}.pdf"
    base: dict[str, Any] = {
        "skill_version": VERSION,
        "root": root_relative,
        "engine": engine, "max_runs": max_runs, "rounds": [], "bibliography_runs": [],
        "bibliography_diagnostics": [], "deadline_exhausted": False,
        "environment": {
            "python": platform.python_version(), "platform": platform.platform(),
            "engine_version": tool_version(engine, deadline), "bibtex_version": tool_version("bibtex", deadline),
            "biber_version": tool_version("biber", deadline), "latexmk_version": tool_version("latexmk", deadline),
            "SOURCE_DATE_EPOCH": source_date_epoch if source_date_epoch is not None else os.environ.get("SOURCE_DATE_EPOCH"),
            "shell_escape": False,
        },
        "status": "failed", "converged": False, "pdf": None, "pdf_sha256": None,
        "limitations": [],
    }
    executable = shutil.which(engine)
    if not executable:
        base["limitations"].append(f"Required compiler {engine} is not installed; no PDF was generated or claimed.")
        base["tool_error"] = {"category": "missing_compiler", "tool": engine, "file": root_relative, "line": 1}
        write_json(logs / "build-report.json", base)
        return base

    env = os.environ.copy()
    env.update({"LC_ALL": "C", "TZ": "UTC", "max_print_line": "10000"})
    if source_date_epoch is not None:
        env["SOURCE_DATE_EPOCH"] = str(source_date_epoch)
    previous_state = None
    previous_unresolved = None
    bibliography_done = False
    bibliography_ok = True
    final_report: dict[str, Any] = {"diagnostics": [], "counts": {}}

    for number in range(1, max_runs + 1):
        # A failed later pass must never inherit the previous pass's PDF.
        if expected_pdf.is_symlink():
            raise InputError(f"Symlink forbidden in build output: {expected_pdf}")
        if expected_pdf.exists():
            expected_pdf.unlink()
        log_path = build / f"{stem}.log"
        if log_path.is_symlink():
            raise InputError(f"Symlink forbidden in build output: {log_path}")
        if log_path.exists():
            log_path.unlink()
        argv = [executable, "-interaction=nonstopmode", "-halt-on-error", "-file-line-error", "-no-shell-escape", "-recorder", f"-output-directory={build}", root.name]
        outcome = _run(argv, root.parent, env, timeout, deadline)
        base["deadline_exhausted"] = base["deadline_exhausted"] or bool(outcome["timeout"] and _remaining(deadline) is not None and _remaining(deadline) <= 0)
        console = (outcome["stdout"] or "") + (("\n" + outcome["stderr"]) if outcome["stderr"] else "")
        (logs / f"pass-{number:02d}.console.log").write_text(console, encoding="utf-8")
        parsed = parse_log(log_path, Path(root_relative), source) if log_path.is_file() else {"diagnostics": [], "counts": {}, "root_causes": [], "unresolved_references": [], "unresolved_citations": [], "overfull_boxes": []}
        if log_path.is_file():
            shutil.copyfile(log_path, logs / f"pass-{number:02d}.tex.log")
        state = _aux_state(build, stem)
        unresolved = sorted((d["category"], d["message"], d["file"], d["line"]) for d in parsed.get("diagnostics", []) if d["category"] in {"undefined_reference", "undefined_citation"})
        rerun = any(d["category"] == "rerun_required" for d in parsed.get("diagnostics", []))
        round_record = {
            "pass": number, "argv": argv, "command": command_display(argv, {str(build): "${BUILD}", executable: engine}),
            "cwd": str(root.parent), "returncode": outcome["returncode"], "timed_out": outcome["timeout"],
            "timeout_seconds": outcome["timeout_seconds"], "duration_seconds": outcome["duration_seconds"],
            "console_log": f"pass-{number:02d}.console.log", "tex_log": f"pass-{number:02d}.tex.log" if log_path.is_file() else None,
            "diagnostic_counts": parsed.get("counts", {}), "aux_state_sha256": state,
            "unresolved_count": len(unresolved), "rerun_requested": rerun,
        }
        base["rounds"].append(round_record)
        final_report = parsed
        fatal = outcome["returncode"] != 0 or bool(parsed.get("root_causes"))
        if fatal:
            base["status"] = "failed"
            if outcome["timeout"]:
                base["tool_error"] = {"category": "timeout", "tool": engine, "file": root_relative, "pass": number, "timeout_seconds": outcome["timeout_seconds"]}
                base["limitations"].append(f"{engine} pass {number} timed out after {outcome['timeout_seconds']:.3f} seconds; partial console/log evidence is retained.")
            base["limitations"].append("The engine failed or emitted a primary fatal diagnostic; later errors are cascade candidates, not independent repair orders.")
            break

        needs_bibliography = (build / f"{stem}.bcf").is_file() or (build / f"{stem}.aux").is_file() and "\\bibdata" in read_source(build / f"{stem}.aux")
        if needs_bibliography and not bibliography_done:
            is_biber = (build / f"{stem}.bcf").is_file()
            tool = "biber" if is_biber else "bibtex"
            tool_path = shutil.which(tool)
            if tool_path:
                bib_argv = [tool_path, stem]
                bib_env = env.copy()
                search = str(root.parent) + os.pathsep + str(source) + os.pathsep + bib_env.get("BIBINPUTS", "")
                bib_env["BIBINPUTS"] = search
                bib_env["BSTINPUTS"] = str(root.parent) + os.pathsep + str(source) + os.pathsep + bib_env.get("BSTINPUTS", "")
                bib_outcome = _run(bib_argv, build, bib_env, timeout, deadline)
                bib_console = (bib_outcome["stdout"] or "") + (("\n" + bib_outcome["stderr"]) if bib_outcome["stderr"] else "")
                (logs / f"{tool}.console.log").write_text(bib_console, encoding="utf-8")
                blg = build / f"{stem}.blg"
                blg_text = ""
                if blg.is_file():
                    blg_text = read_source(blg)
                    shutil.copyfile(blg, logs / f"{tool}.blg")
                bib_diagnostics = parse_bibliography_log(bib_console + "\n" + blg_text, tool)
                base["bibliography_diagnostics"].extend(bib_diagnostics)
                base["bibliography_runs"].append({"tool": tool, "argv": bib_argv, "cwd": str(build), "returncode": bib_outcome["returncode"], "timed_out": bib_outcome["timeout"], "timeout_seconds": bib_outcome["timeout_seconds"], "duration_seconds": bib_outcome["duration_seconds"], "log": f"{tool}.console.log", "diagnostics": bib_diagnostics})
                if bib_outcome["returncode"] != 0 or any(d["severity"] == "error" for d in bib_diagnostics):
                    bibliography_ok = False
                    base["status"] = "partial"
                    if bib_outcome["timeout"]:
                        base["tool_error"] = {"category": "timeout", "tool": tool, "file": root_relative, "timeout_seconds": bib_outcome["timeout_seconds"]}
                    base["limitations"].append(f"{tool} returned {bib_outcome['returncode']} or reported an error; inspect its real log before changing citations.")
            else:
                bibliography_ok = False
                base["status"] = "partial"
                base["limitations"].append(f"{tool} is required by the project but unavailable; bibliography cannot be claimed resolved.")
            bibliography_done = True
            # Always run TeX again after a bibliography attempt.
            previous_state = None
            continue

        stable = previous_state == state
        if stable and not unresolved and not rerun:
            base["converged"] = bibliography_ok
            base["status"] = "success" if bibliography_ok else "partial"
            break
        if stable and unresolved and unresolved == previous_unresolved and number >= 2:
            base["status"] = "partial"
            base["limitations"].append("Auxiliary state and unresolved references are stable; additional identical TeX passes cannot repair them.")
            break
        previous_state, previous_unresolved = state, unresolved
    else:
        base["status"] = "partial"
        base["limitations"].append(f"Build reached the {max_runs}-pass safety limit without convergence.")

    if base["status"] == "failed" and base["rounds"] and base["rounds"][-1]["returncode"] != 0 and not final_report.get("root_causes"):
        base["limitations"].append("The engine exited nonzero without a parsed primary error; inspect the complete console log.")
    base["diagnostics"] = final_report.get("diagnostics", [])
    base["root_causes"] = final_report.get("root_causes", [])
    base["unresolved_references"] = final_report.get("unresolved_references", [])
    base["unresolved_citations"] = final_report.get("unresolved_citations", [])
    base["overfull_boxes"] = final_report.get("overfull_boxes", [])
    base["parser_limits"] = final_report.get("parser_limits")
    if base["status"] == "failed":
        base["limitations"].append("The final build failed; no PDF from this or an earlier pass was published.")
    elif _valid_pdf(expected_pdf):
        base["pdf"] = str(expected_pdf)
        base["pdf_engine_sha256"] = sha256_file(expected_pdf)
        if source_date_epoch is not None:
            normalization = _normalize_pdf_id(expected_pdf)
            base["pdf_normalization"] = normalization
            if not normalization["applied"]:
                base["limitations"].append("Fixed-epoch PDF trailer ID normalization was not applicable; byte identity across paths is not claimed.")
        base["pdf_sha256"] = sha256_file(expected_pdf)
        shutil.copyfile(expected_pdf, logs / f"{stem}.pdf")
        if base["status"] == "success" and not base["converged"]:
            base["status"] = "partial"
    else:
        base["limitations"].append("No valid fresh PDF exists for this run; any older preview must not be used.")
        if base["status"] == "success":
            base["status"] = "failed"
    fls = build / f"{stem}.fls"
    if fls.is_file():
        shutil.copyfile(fls, logs / f"{stem}.fls")
    base["dependencies"] = _dependencies(build, stem, source)
    base["rebuild"] = {
        "working_directory": "project root directory",
        "engine_command_template": f"{engine} -interaction=nonstopmode -halt-on-error -file-line-error -no-shell-escape -recorder -output-directory=<BUILD> {root.name}",
        "bibliography": "bibtex or biber is run once when .aux/.bcf requires it; TeX repeats until auxiliary state is stable or a bounded stop is reported",
    }
    write_json(logs / "build-report.json", base)
    return base


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--root", required=True, help="Project-relative .tex root")
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--logs", type=Path, required=True)
    parser.add_argument("--engine", choices=sorted(ENGINES), default="pdflatex")
    parser.add_argument("--max-runs", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--source-date-epoch")
    args = parser.parse_args()
    try:
        report = build_document(args.source, args.root, args.work, args.logs, args.engine, args.max_runs, args.timeout, args.source_date_epoch)
    except (InputError, OSError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"], "converged": report["converged"], "rounds": len(report["rounds"]), "pdf_sha256": report["pdf_sha256"], "limitations": report["limitations"]}, ensure_ascii=False))
    return 0 if report["status"] == "success" else 3 if report["status"] == "partial" else 1


if __name__ == "__main__":
    raise SystemExit(main())
