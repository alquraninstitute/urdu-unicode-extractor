# Urdu Unicode Extractor
### MEEM ONLINE ACADEMY — Extract. Preserve. Export. — Learn • Create • Innovate

A professional utility for collecting, organizing and exporting **authorized**
Urdu Unicode content. Only process content you are authorized to access and
reuse. The crawler respects robots.txt, stays on the same domain by default,
blocks private/internal addresses, and never bypasses logins or paywalls.

## Features
- Website Scanner: URL crawl with max pages/depth, same-domain, Urdu-only,
  start / pause / resume / cancel, live log. Sends ordinary
  browser headers, retries dropped connections, tries the www/non-www
  twin, and falls back to your installed Edge/Chrome for sites that only
  answer a real browser (403/503/connection reset fixes).
- **Resume — jahan chhora tha wahin se (v1.0.5):** sirf ek check ka
  nishan hai, ON by default. Check ON = purane pages skip, sirf naye
  pages aayenge; check hata dein = nayi series se shuru hoga. Baqi sab
  pehle jaisa hai. Pages already extracted in earlier runs are
  skipped (their saved links are walked to reach new pages, without using
  up the depth limit), and the remaining crawl queue (frontier) is saved
  when a run ends, hits Max pages, or is cancelled — the next run
  continues from that queue. URLs are canonicalised (https, no www,
  no trailing slash, tracking parameters removed), so the same page
  reached through different-looking links is never extracted twice.
  The Scanner shows a live status line: known pages, new pages waiting
  for export, and pages waiting in the resume queue.
- **Import old export (v1.0.4):** "Purani export file se resume seekhein
  (Import)" on the Scanner reads a previous JSON export (e.g. an old
  INFO file, or after changing computers) and seeds those pages as
  known + already-exported, so they never extract or export again.
  Do this once after upgrading if old pages still show as "new".
- Urdu extraction preserving diacritics (zabar, zer, pesh, shadda), NFC,
  headings and paragraphs, duplicates removed, nav/ads stripped.
- OCR Studio: PDF embedded Urdu text directly; scanned images/PDFs via
  Tesseract OCR with Urdu data (`urd.traineddata`) when installed.
- Extracted Data: RTL viewer with search.
- Export Center: TXT, DOCX (RTL), JSON, CSV, HTML, XML. **By default
  only NEW pages are exported** — pages never exported before — so an
  export never repeats old data (v1.0.4). Exported pages are marked, and
  the next export contains only pages extracted after it. Tick
  "Sab data export karein" only when you deliberately want everything
  (old + new) in one file. The Export Center always shows how many new
  pages are waiting.
- SQLite history, dashboard statistics from the real database.

## Run from source (Windows)
```
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

## Version
1.0.6 — proper Windows installer (Inno Setup, per-user, Desktop +
Start Menu shortcut, uninstaller) instead of the single --onefile EXE
that opened slowly / sometimes did not open; window now fits the
screen; extracted-data list no longer freezes the window on large
data; Start cannot be pressed twice; worker errors are shown instead
of leaving the app stuck; database is only touched from the main
thread. See `DEPLOY-BUILD-v1.0.6.md`.

1.0.5 — resume dead-end fix: old pages whose links were stored empty
are fetched once for links only, and when the saved frontier is empty
the road to new pages is rebuilt from old pages' links (new pages
first), so a run can no longer finish with 0 new pages while old pages
remain. See `DEPLOY-BUILD-v1.0.5.md`.

## Build the Windows EXE
PyInstaller cannot cross-compile: the `.exe` must be built on Windows.
GitHub Actions: pushing tag `v1.0.6` runs `build-windows.yml` on a
Windows runner (tests first, then PyInstaller) and uploads
`UrduUnicodeExtractor-Setup-v1.0.6` artifact containing the installer EXE, and attaches it to the release.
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
