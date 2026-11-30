#!/usr/bin/env python3
"""Copy only a verified fresh PDF and render a real first-page PNG when possible."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any

from common import InputError, sha256_file, write_json


def render_pdf(pdf: Path | None, output: Path, stem: str) -> dict[str, Any]:
    preview = output / "preview"
    if preview.exists():
        if preview.is_symlink() or preview.parent.resolve() != output.resolve():
            raise InputError("Refusing to replace an unexpected preview path")
        shutil.rmtree(preview)
    preview.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"pdf": None, "png": None, "pdf_sha256": None, "png_sha256": None, "status": "unavailable", "limitations": []}
    if pdf is None or not pdf.is_file() or pdf.read_bytes()[:5] != b"%PDF-":
        report["limitations"].append("No valid fresh PDF was supplied; no preview was fabricated.")
        write_json(output / "render-report.json", report)
        return report
    target_pdf = preview / f"{stem}.pdf"
    shutil.copyfile(pdf, target_pdf)
    if target_pdf.read_bytes()[:5] != b"%PDF-":
        target_pdf.unlink()
        raise InputError("Copied PDF failed signature verification")
    report.update({"pdf": target_pdf.relative_to(output).as_posix(), "pdf_sha256": sha256_file(target_pdf), "status": "pdf_only"})
    renderer = shutil.which("pdftoppm")
    if not renderer:
        report["limitations"].append("pdftoppm is unavailable; the real PDF is retained but no PNG was generated.")
    else:
        prefix = preview / "page-1"
        proc = subprocess.run([renderer, "-f", "1", "-singlefile", "-r", "120", "-png", str(target_pdf), str(prefix)], capture_output=True, text=True, timeout=90, check=False)
        (preview / "pdftoppm.console.log").write_text(proc.stdout + ("\n" + proc.stderr if proc.stderr else ""), encoding="utf-8")
        png = preview / "page-1.png"
        if proc.returncode == 0 and png.is_file() and png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n":
            report.update({"png": png.relative_to(output).as_posix(), "png_sha256": sha256_file(png), "status": "pdf_and_png"})
        else:
            report["limitations"].append(f"pdftoppm failed with return code {proc.returncode}; no PNG is claimed.")
    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo:
        proc = subprocess.run([pdfinfo, str(target_pdf)], capture_output=True, text=True, timeout=20, check=False)
        (preview / "pdfinfo.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
        for line in proc.stdout.splitlines():
            if line.startswith("Pages:"):
                report["pages"] = int(line.split(":", 1)[1].strip())
    write_json(output / "render-report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stem", default="main")
    args = parser.parse_args()
    try:
        report = render_pdf(args.pdf, args.output, args.stem)
    except (InputError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["pdf"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
