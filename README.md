# Urdu Unicode Extractor
### MEEM ONLINE ACADEMY — Extract. Preserve. Export. — Learn • Create • Innovate

A professional utility for collecting, organizing and exporting **authorized**
Urdu Unicode content. Only process content you are authorized to access and
reuse. The crawler respects robots.txt, stays on the same domain by default,
blocks private/internal addresses, and never bypasses logins or paywalls.

## Features
- Website Scanner: URL crawl with max pages/depth, same-domain, Urdu-only,
  start / pause / resume / cancel, live log. Version 1.0.3 sends ordinary
  browser headers, retries dropped connections, tries the www/non-www
  twin, and falls back to your installed Edge/Chrome for sites that only
  answer a real browser (403/503/connection reset fixes). Resume: pages already extracted in earlier runs are skipped (their saved links are walked to reach new pages), so a large site can be extracted in batches — run again with a bigger Max pages and only new pages count.
- Urdu extraction preserving diacritics (zabar, zer, pesh, shadda), NFC,
  headings and paragraphs, duplicates removed, nav/ads stripped.
- OCR Studio: PDF embedded Urdu text directly; scanned images/PDFs via
  Tesseract OCR with Urdu data (`urd.traineddata`) when installed.
- Extracted Data: RTL viewer with search.
- Export Center: TXT, DOCX (RTL), JSON, CSV, HTML, XML.
- SQLite history, dashboard statistics from the real database.

## Run from source (Windows)
```
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

## Build the Windows EXE
PyInstaller cannot cross-compile: the `.exe` must be built on Windows.
On a Windows 10/11 64-bit PC with Python 3.12:
```
build_windows.bat
```
This produces `dist\UrduUnicodeExtractor.exe`. For the installer, install
Inno Setup 6 and compile `installer.iss` to get
`UrduUnicodeExtractor_Setup.exe`.

## OCR setup (optional)
Install Tesseract OCR for Windows and add Urdu language data
(`urd.traineddata`) to its `tessdata` folder, then restart the app.
OCR output is marked separately and is not verified original text.

A Product by MEEM ONLINE ACADEMY
