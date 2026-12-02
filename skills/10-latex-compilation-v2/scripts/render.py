#!/usr/bin/env python3
"""Publish only a structurally checked fresh PDF and a really rendered PNG."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import time
from typing import Any

from common import InputError, assert_no_symlink_path, sha256_file, write_json


def _remaining(deadline: float | None) -> float | None:
    return None if deadline is None else max(0.0, deadline - time.monotonic())


def _text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)


def _invoke(argv: list[str], timeout: float, deadline: float | None) -> dict[str, Any]:
    remaining = _remaining(deadline)
    if remaining is not None:
        timeout = min(timeout, remaining)
    if timeout <= 0:
        return {"returncode": 124, "stdout": "", "stderr": "Render deadline exhausted", "timed_out": True}
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
        return {"returncode": proc.returncode, "stdout": _text(proc.stdout), "stderr": _text(proc.stderr), "timed_out": False}
    except subprocess.TimeoutExpired as exc:
        return {"returncode": 124, "stdout": _text(exc.stdout), "stderr": _text(exc.stderr), "timed_out": True}
    except OSError as exc:
        return {"returncode": 127, "stdout": "", "stderr": str(exc), "timed_out": False}


def render_pdf(pdf: Path | None, output: Path, stem: str, deadline: float | None = None) -> dict[str, Any]:
    if output.is_symlink():
        raise InputError("Output directory itself may not be a symlink")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    preview = output / "preview"
    assert_no_symlink_path(preview)
    if preview.is_symlink():
        raise InputError("Refusing to replace a symlinked preview path")
    if preview.exists():
        if not preview.is_dir():
            raise InputError("Refusing to replace a non-directory preview path")
        shutil.rmtree(preview)
    preview.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "pdf": None, "png": None, "pdf_sha256": None, "png_sha256": None,
        "status": "unavailable", "limitations": [], "pdfinfo_valid": None,
    }

    def finish() -> dict[str, Any]:
        write_json(output / "render-report.json", report)
        return report

    def invalidate(message: str) -> dict[str, Any]:
        target = preview / f"{stem}.pdf"
        if target.is_file() and not target.is_symlink():
            target.unlink()
        png = preview / "page-1.png"
        if png.is_file() and not png.is_symlink():
            png.unlink()
        report.update({"pdf": None, "png": None, "pdf_sha256": None, "png_sha256": None, "status": "invalid"})
        report["error"] = {"category": "invalid_pdf", "message": message}
        report["limitations"].append(message)
        return finish()

    if pdf is None or not pdf.is_file() or pdf.is_symlink():
        report["limitations"].append("No valid fresh PDF was supplied; no preview was fabricated.")
        return finish()
    try:
        if pdf.read_bytes()[:5] != b"%PDF-":
            return invalidate("The supplied file lacks a PDF signature; no PDF or PNG is claimed.")
    except OSError as exc:
        report["limitations"].append(f"PDF could not be read: {exc}")
        return finish()

    pdfinfo = shutil.which("pdfinfo")
    pdfinfo_valid = False
    if pdfinfo:
        proc = _invoke([pdfinfo, str(pdf)], 20, deadline)
        (preview / "pdfinfo.txt").write_text(proc["stdout"] + ("\n" + proc["stderr"] if proc["stderr"] else ""), encoding="utf-8")
        pages = None
        for line in proc["stdout"].splitlines():
            if line.startswith("Pages:"):
                try:
                    pages = int(line.split(":", 1)[1].strip())
                except ValueError:
                    pages = None
        if proc["returncode"] != 0 or pages is None or pages < 1:
            return invalidate("pdfinfo did not prove a valid PDF with at least one page; no PDF or PNG is claimed.")
        pdfinfo_valid = True
        report.update({"pdfinfo_valid": True, "pages": pages})
    else:
        report["limitations"].append("pdfinfo is unavailable; PDF structure cannot be independently checked by pdfinfo.")

    target_pdf = preview / f"{stem}.pdf"
    assert_no_symlink_path(target_pdf)
    shutil.copyfile(pdf, target_pdf)
    report.update({"pdf": target_pdf.relative_to(output).as_posix(), "pdf_sha256": sha256_file(target_pdf), "status": "pdf_only"})

    renderer = shutil.which("pdftoppm")
    if not renderer:
        report["limitations"].append("pdftoppm is unavailable; the checked PDF is retained but no PNG was generated.")
        if not pdfinfo_valid:
            report["limitations"].append("Only the PDF signature could be checked because both PDF validators are unavailable.")
        return finish()

    prefix = preview / "page-1"
    proc = _invoke([renderer, "-f", "1", "-singlefile", "-r", "120", "-png", str(target_pdf), str(prefix)], 90, deadline)
    (preview / "pdftoppm.console.log").write_text(proc["stdout"] + ("\n" + proc["stderr"] if proc["stderr"] else ""), encoding="utf-8")
    png = preview / "page-1.png"
    png_valid = proc["returncode"] == 0 and png.is_file() and not png.is_symlink() and png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    if png_valid:
        report.update({"png": png.relative_to(output).as_posix(), "png_sha256": sha256_file(png), "status": "pdf_and_png"})
        return finish()

    # A nonzero renderer exit is positive evidence that this PDF cannot be
    # rendered.  Do not retain a PDF claim based only on its magic bytes.
    if proc["returncode"] != 0:
        return invalidate(f"pdftoppm failed with return code {proc['returncode']}; the PDF is not claimed and no PNG was fabricated.")
    report["limitations"].append("pdftoppm returned success but no valid PNG was produced; no PNG is claimed.")
    if not pdfinfo_valid:
        return invalidate("Neither pdfinfo nor a successful PNG rendering proved PDF validity; no PDF is claimed.")
    return finish()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stem", default="main")
    args = parser.parse_args()
    try:
        report = render_pdf(args.pdf, args.output, args.stem)
    except (InputError, OSError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["pdf"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
