# Dependencies and portable execution

## Required

- Python 3.10 or later; only the standard library is imported.
- Poppler `pdfinfo` and `pdftotext`, available on `PATH`. `-bbox-layout` support is required.

There is no mandatory PyPI package and no network/model download. Scripts resolve each other from `__file__`; input and output arguments are independent of the installation directory.

## Optional

- Poppler `pdftoppm`: page previews and image rendering for OCR.
- Tesseract OCR (`tesseract`) plus locally installed language data: empty-page OCR or explicit all-page OCR.

Execute these read-only environment checks before choosing OCR languages:

```bash
python3 --version
pdftotext -v
pdfinfo -v
pdftoppm -v
tesseract --version
tesseract --list-langs
```

Actual discovered first-line versions are recorded in `manifest.json`; absence is recorded as null. Do not assume the versions used in development exist in evaluation. On Debian-like user-managed systems, the relevant packages are conventionally named `poppler-utils`, `tesseract-ocr`, and language packages such as `tesseract-ocr-chi-sim`; installation privileges and network access are not assumed by this Skill.

## Degradation matrix

| Condition | Behavior |
|---|---|
| `pdftoppm`/`tesseract` missing, native text present | Native extraction continues; no OCR claim |
| OCR tools missing, empty pages present | Valid partial result; pages and `ocr_unavailable` uncertainty retained |
| One OCR page/render fails | Other pages continue; failed page warning is retained |
| Invalid or unreadable PDF | Nonzero standalone exit, `failure.json` when output is writable |
| Missing required Poppler executable | Nonzero standalone exit with explicit executable name |
| Unrecognized replacement/null characters | Original characters retained and affected line IDs warned |
| No PDF in runtime materials | Listed sources plus partial/no-PDF result; no invented document |

## Resource behavior

The default per-process timeout is 120 seconds and DPI is 200. DPI accepts 72–600; larger values increase time and memory. Auto OCR touches only pages without extracted lines. Page rendering defaults to the first page per PDF in `run_case.py`; disable it with an empty `--render-pages` or select explicit pages when inspection needs them. Start a result checkpoint early, then inspect and improve incrementally within the platform budget.

No credential, browser service, API key, external repository, cache, or model file is needed. Runtime OCR images are temporary working artifacts; selected page previews and editable documents are copied to the case output.
