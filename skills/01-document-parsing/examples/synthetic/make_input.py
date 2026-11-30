#!/usr/bin/env python3
"""Create a new minimal SYNTHETIC input folder; never overwrite an existing folder."""
from pathlib import Path
import argparse
import shutil


def command(x, y, text, bold=False, size=9):
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    font = "F2" if bold else "F1"
    return f"BT /{font} {size} Tf 1 0 0 1 {x} {y} Tm ({escaped}) Tj ET\n"


def pdf_bytes():
    content = command(145, 738, "SYNTHETIC TWO-COLUMN NOTE", True, 14)
    for x, y, text, bold in [
        (54, 700, "1 Introduction", True),
        (54, 680, "The left column is read first.", False),
        (54, 660, "Every extracted line has a box.", False),
        (54, 640, "This is not benchmark material.", False),
        (326, 700, "2 Right column", True),
        (326, 680, "The right column follows next.", False),
        (326, 660, "No scientific claim is supplied.", False),
        (326, 640, "Synthetic example only.", False),
    ]:
        content += command(x, y, text, bold)
    objects = {
        1: "<< /Type /Catalog /Pages 2 0 R >>",
        2: "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 4 0 R >>",
        4: f"<< /Length {len(content.encode('ascii'))} >>\nstream\n{content}endstream",
        5: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        6: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    }
    data, offsets = bytearray(b"%PDF-1.4\n"), {}
    for number in sorted(objects):
        offsets[number] = len(data)
        data.extend(f"{number} 0 obj\n{objects[number]}\nendobj\n".encode("ascii"))
    xref = len(data)
    data.extend(b"xref\n0 7\n0000000000 65535 f \n")
    for number in range(1, 7):
        data.extend(f"{offsets[number]:010d} 00000 n \n".encode("ascii"))
    data.extend(f"trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    args.target.mkdir(parents=True, exist_ok=False)
    here = Path(__file__).resolve().parent
    shutil.copyfile(here / "case.json", args.target / "case.json")
    shutil.copyfile(here / "task.md", args.target / "task.md")
    (args.target / "paper.pdf").write_bytes(pdf_bytes())
    print(f"SYNTHETIC input created at {args.target}")


if __name__ == "__main__":
    main()
