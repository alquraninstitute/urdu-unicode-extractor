"""Urdu Unicode Extractor - core engine (MEEM ONLINE ACADEMY).
Extract. Preserve. Export. Only process content you are authorized to reuse."""
import csv, hashlib, html, io, ipaddress, json, re, socket, sqlite3, time
import unicodedata, urllib.robotparser
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
from xml.sax.saxutils import escape as xml_escape

APP_NAME = "Urdu Unicode Extractor"
ORG = "MEEM ONLINE ACADEMY"
VERSION = "1.0.3"

# Many Urdu websites sit behind a firewall that rejects unknown/minimal
# clients with 403 or a dropped connection. Send the same ordinary headers
# a desktop browser sends, while still identifying this tool honestly in
# the User-Agent. This does not bypass logins, paywalls or CAPTCHAs.
BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/131.0.0.0 Safari/537.36 "
                   "UrduUnicodeExtractor/1.0.3 (MEEM ONLINE ACADEMY)"),
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "ur-PK,ur;q=0.9,en;q=0.8",
    # No "br": requests cannot decode Brotli without an extra package,
    # and advertising it makes some sites return unreadable binary.
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}

ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
URDU_SPECIFIC = set("ٹڈڑےھۃؤئیں")  # letters typical of Urdu
DIACRITICS = re.compile(r"[\u064B-\u0652\u0670]")

def normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").strip()

def urdu_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if ARABIC.match(c)) / len(letters)

def is_urdu(text: str, threshold: float = 0.5) -> bool:
    return urdu_ratio(text) >= threshold and len(text.strip()) >= 2

def looks_urdu_not_arabic(text: str) -> bool:
    return any(c in URDU_SPECIFIC for c in text)

@dataclass
class Page:
    url: str
    title: str = ""
    paragraphs: list = field(default_factory=list)
    source_type: str = "website"
    status: str = "ok"
    extracted_at: str = ""
    links: list = field(default_factory=list)

    @property
    def word_count(self):
        return sum(len(p.split()) for p in self.paragraphs)

def extract_from_html(html_text: str, url: str = "", urdu_only: bool = True) -> Page:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html_text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside",
                     "form", "noscript", "iframe", "svg"]):
        tag.decompose()
    title = normalize(soup.title.get_text()) if soup.title else ""
    paras, seen = [], set()
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote", "td"]):
        text = normalize(re.sub(r"\s+", " ", el.get_text(" ")))
        if len(text) < 2:
            continue
        if urdu_only and not is_urdu(text):
            continue
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        paras.append(text)
    return Page(url=url, title=title, paragraphs=paras,
                extracted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))

# ---------- URL safety ----------
def validate_url(url: str) -> str:
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("Only http/https URLs are allowed.")
    host = p.hostname.lower()
    if host in ("localhost",) or host.endswith(".local"):
        raise ValueError("Local addresses are blocked.")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise ValueError(f"Cannot resolve host: {host}") from e
    blocked = [ipaddress.ip_network(n) for n in (
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8",
        "169.254.0.0/16", "0.0.0.0/8", "::1/128", "fe80::/10", "fc00::/7")]
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        # Note: ip.is_private also flags CGNAT/benchmark ranges that some
        # ISPs and DNS proxies legitimately return for public sites, so
        # block the actual internal ranges explicitly instead.
        if any(ip in net for net in blocked):
            raise ValueError("Private/internal addresses are blocked.")
    return url.strip()

# ---------- Crawler ----------
class Crawler:
    def __init__(self, start_url, max_pages=500, max_depth=5, same_domain=True,
                 delay=1.0, timeout=25, urdu_only=True, on_page=None, on_log=None,
                 known=None, url_filter=""):
        self.start = validate_url(start_url)
        self.max_pages, self.max_depth = max_pages, max_depth
        self.same_domain, self.delay, self.timeout = same_domain, delay, timeout
        self.urdu_only = urdu_only
        self.on_page = on_page or (lambda p: None)
        self.on_log = on_log or (lambda m: None)
        self.paused = False
        self.cancelled = False
        self.pages = []
        self.failed = 0
        self.skipped = 0
        # url -> outgoing links, from earlier runs (resume support)
        self.known = known or {}
        self.url_filter = (url_filter or "").strip()
        self._rp = None

    def _robots_ok(self, url, session=None):
        if self._rp is None:
            p = urlparse(self.start)
            robots_url = f"{p.scheme}://{p.netloc}/robots.txt"
            self._rp = urllib.robotparser.RobotFileParser()
            self._rp.set_url(robots_url)
            try:
                if session is not None:
                    r = session.get(robots_url, timeout=self.timeout)
                    if r.status_code == 200:
                        self._rp.parse(r.text.splitlines())
                    elif r.status_code in (401, 403):
                        self._rp = False  # no readable rules; do not block
                    else:
                        self._rp.parse([])
                else:
                    self._rp.read()
            except Exception:
                self._rp = False
        if not self._rp:
            return True
        return self._rp.can_fetch("UrduUnicodeExtractor", url)

    @staticmethod
    def _url_variants(url):
        """Original URL, then www/non-www twin (some hosts only answer one)."""
        variants = [url]
        p = urlparse(url)
        host = p.hostname or ""
        twin = host[4:] if host.startswith("www.") else "www." + host
        netloc = twin + (f":{p.port}" if p.port else "")
        variants.append(p._replace(netloc=netloc).geturl())
        return variants

    def _fetch(self, session, url):
        """GET with retries. Raises the last error if every attempt fails."""
        import requests
        last_error = None
        for attempt, candidate in enumerate(
                [u for v in self._url_variants(url) for u in (v, v)]):
            if self.cancelled:
                break
            try:
                p = urlparse(candidate)
                headers = {"Referer": f"{p.scheme}://{p.netloc}/"}
                r = session.get(candidate, timeout=self.timeout,
                                headers=headers, allow_redirects=True)
                if r.status_code == 429:
                    wait = int(r.headers.get("Retry-After", "10") or 10)
                    self.on_log(f"Site asked to slow down (429); waiting {wait}s…")
                    time.sleep(min(wait, 60))
                    last_error = requests.HTTPError(
                        f"429 Too Many Requests for url: {candidate}", response=r)
                    continue
                if r.status_code in (403, 406, 503) and attempt < 3:
                    self.on_log(f"Site replied {r.status_code}; retrying…")
                    time.sleep(2 + attempt * 2)
                    last_error = requests.HTTPError(
                        f"{r.status_code} Client Error for url: {candidate}",
                        response=r)
                    continue
                r.raise_for_status()
                return r
            except requests.RequestException as e:
                last_error = e
                if attempt < 3:
                    self.on_log(f"Connection problem; retrying ({attempt + 1}/3)…")
                    time.sleep(2 + attempt * 2)
        raise last_error or RuntimeError(f"Could not fetch {url}")

    def _browser_fetch(self, url):
        """Fallback: load the page in the user's own installed Edge/Chrome
        (headless) and return its HTML. Some sites (LiteSpeed/Imunify)
        only answer a real browser that runs JavaScript; a plain request
        gets 403/503 or a dropped connection. robots.txt is still checked
        before this is called, and no login/paywall is bypassed."""
        import os, shutil, subprocess, tempfile
        candidates = [shutil.which(n) for n in
                      ("msedge", "chrome", "chromium", "google-chrome")]
        for base in (os.environ.get("PROGRAMFILES", ""),
                     os.environ.get("PROGRAMFILES(X86)", ""),
                     os.environ.get("LOCALAPPDATA", "")):
            if base:
                candidates += [
                    os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                    os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                ]
        exe = next((c for c in candidates if c and os.path.exists(c)), None)
        if not exe:
            return None
        self.on_log("Trying your installed browser (Edge/Chrome)…")
        try:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
                out = subprocess.run(
                    [exe, "--headless=new", "--disable-gpu",
                     "--no-first-run", "--lang=ur-PK",
                     f"--user-data-dir={td}",
                     "--virtual-time-budget=20000", "--dump-dom", url],
                    capture_output=True, timeout=90)
            html_text = out.stdout.decode("utf-8", errors="ignore")
        except Exception:
            return None
        if len(html_text) < 500:
            return None
        if "503 Service Unavailable" in html_text and not ARABIC.search(html_text):
            return None
        return html_text

    @staticmethod
    def friendly_error(url, e):
        text = str(e)
        if "403" in text:
            return (f"FAILED {url}: the website blocked the request (403). "
                    "Open the page in your browser to confirm it loads, keep "
                    "'Same domain only' ticked, and try a single inner page "
                    "link instead of the homepage. If it still blocks, the "
                    "site does not allow automated access.")
        if "10054" in text or "Connection aborted" in text or "reset" in text.lower():
            return (f"FAILED {url}: the website closed the connection. "
                    "Check your internet, wait a minute and try again, or "
                    "try the same link without www.")
        if "503" in text:
            return (f"FAILED {url}: the website is busy or blocking "
                    "automated access (503), even through your browser. "
                    "Wait a few minutes and try again with Max pages 5, "
                    "or paste a single inner page link.")
        if "429" in text:
            return (f"FAILED {url}: too many requests (429). "
                    "Wait a few minutes and use fewer Max pages.")
        return f"FAILED {url}: {e}"

    def _enqueue(self, links, domain, seen, queue, depth):
        for nxt in links:
            if nxt in seen or not nxt.startswith("http"):
                continue
            if self.same_domain and urlparse(nxt).netloc != domain:
                continue
            seen.add(nxt)
            queue.append((nxt, depth))

    @staticmethod
    def _page_links(html_text, url):
        from bs4 import BeautifulSoup
        links, seen = [], set()
        for a in BeautifulSoup(html_text, "html.parser").find_all("a", href=True):
            nxt = urljoin(url, a["href"]).split("#")[0]
            if nxt.startswith("http") and nxt not in seen:
                seen.add(nxt)
                links.append(nxt)
        return links

    def run(self):
        import requests
        domain = urlparse(self.start).netloc
        queue = [(self.start, 0)]
        seen = {self.start}
        session = requests.Session()
        session.headers.update(BROWSER_HEADERS)
        if self.known:
            self.on_log(f"Resume: {len(self.known)} pages already extracted "
                        "will be skipped; only new pages count.")
        while queue and len(self.pages) < self.max_pages and not self.cancelled:
            while self.paused and not self.cancelled:
                time.sleep(0.2)
            url, depth = queue.pop(0)
            known_links = self.known.get(url)
            if known_links:
                # Already extracted in an earlier run: walk its saved
                # links to reach new pages without fetching it again.
                self.skipped += 1
                if self.skipped % 100 == 0:
                    self.on_log(f"Skipped {self.skipped} already-extracted pages…")
                self._enqueue(known_links, domain, seen, queue, depth + 1)
                continue
            if not self._robots_ok(url, session):
                self.on_log(f"robots.txt blocks: {url}")
                continue
            try:
                validate_url(url)
                try:
                    r = self._fetch(session, url)
                except Exception as fetch_error:
                    html_text = self._browser_fetch(url)
                    if not html_text:
                        raise fetch_error
                    r = None
                if r is not None:
                    final_host = (urlparse(r.url).hostname or "").removeprefix("www.")
                    start_host = (urlparse(self.start).hostname or "").removeprefix("www.")
                    if self.same_domain and final_host != start_host:
                        self.on_log(f"Skipped external redirect: {url} -> {r.url}")
                        continue
                    ctype = r.headers.get("Content-Type", "text/html").lower()
                    if ctype and "html" not in ctype and "text/plain" not in ctype:
                        continue
                    if len(r.content) > 10 * 1024 * 1024:
                        self.on_log(f"Too large, skipped: {url}")
                        continue
                    if not r.encoding or r.encoding.lower() in ("iso-8859-1",):
                        r.encoding = r.apparent_encoding or "utf-8"
                    html_text = r.text
                page = extract_from_html(html_text, url, self.urdu_only)
                page.links = self._page_links(html_text, url)
                if self.url_filter and self.url_filter not in url:
                    # Index/list page: follow its links, do not save/count it.
                    if depth < self.max_depth or url in self.known:
                        self._enqueue(page.links, domain, seen, queue, depth + 1)
                elif not page.paragraphs:
                    if depth < self.max_depth:
                        self._enqueue(page.links, domain, seen, queue, depth + 1)
                elif url in self.known:
                    # Extracted by an older version without saved links:
                    # keep the links for next time, do not count it again.
                    self.skipped += 1
                    self.on_page(page)
                    self._enqueue(page.links, domain, seen, queue, depth + 1)
                else:
                    self.pages.append(page)
                    self.on_page(page)
                    self.on_log(f"OK {url} — {len(page.paragraphs)} paragraphs")
                    if depth < self.max_depth:
                        self._enqueue(page.links, domain, seen, queue, depth + 1)
            except Exception as e:
                self.failed += 1
                self.on_log(self.friendly_error(url, e))
            if self.delay:
                time.sleep(self.delay)
        if self.skipped:
            self.on_log(f"Skipped {self.skipped} already-extracted pages in total.")
        return self.pages

# ---------- OCR / documents ----------
def extract_document(path: str) -> Page:
    """PDF: embedded text via PyMuPDF. Images/PDF OCR needs Tesseract binary."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        import fitz
        paras = []
        with fitz.open(path) as doc:
            for page in doc:
                for block in page.get_text().split("\n\n"):
                    t = normalize(re.sub(r"\s+", " ", block))
                    if len(t) >= 2 and is_urdu(t):
                        paras.append(t)
        if paras:
            return Page(url=str(p), title=p.name, paragraphs=paras, source_type="pdf",
                        extracted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        raise RuntimeError("No embedded Urdu text in this PDF. OCR needs Tesseract "
                           "(urd) installed on Windows; see README.")
    if suffix in (".jpg", ".jpeg", ".png", ".tif", ".tiff"):
        import shutil, subprocess, tempfile, os
        exe = shutil.which("tesseract")
        if not exe:
            raise RuntimeError("Tesseract OCR is not installed. Install Tesseract with "
                               "Urdu language data (urd.traineddata); see README.")
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out")
            subprocess.run([exe, path, out, "-l", "urd"], check=True,
                           capture_output=True, timeout=300)
            text = Path(out + ".txt").read_text(encoding="utf-8", errors="ignore")
        paras = [normalize(x) for x in text.split("\n\n") if len(normalize(x)) >= 2]
        return Page(url=str(p), title=p.name, paragraphs=paras, source_type="ocr",
                    extracted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    raise ValueError("Supported: PDF, JPG, JPEG, PNG, TIFF.")

# ---------- Exports ----------
def export_pages(pages, fmt: str, dest: str) -> str:
    fmt = fmt.lower()
    dest = str(dest)
    if fmt == "txt":
        lines = [f"{APP_NAME} — {ORG}", "Extract. Preserve. Export.", ""]
        for pg in pages:
            lines += [pg.title, pg.url, ""] + pg.paragraphs + ["", "-" * 40, ""]
        Path(dest).write_text("\n".join(lines), encoding="utf-8")
    elif fmt == "json":
        data = {"app": APP_NAME, "org": ORG, "version": VERSION,
                "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "pages": [{"title": p.title, "url": p.url, "source_type": p.source_type,
                           "extracted_at": p.extracted_at, "paragraphs": p.paragraphs}
                          for p in pages]}
        Path(dest).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt == "csv":
        with open(dest, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["title", "url", "paragraph", "source_type", "date"])
            for p in pages:
                for para in p.paragraphs:
                    w.writerow([p.title, p.url, para, p.source_type, p.extracted_at])
    elif fmt == "html":
        body = [f"<h1>{APP_NAME}</h1><p>{ORG} — Extract. Preserve. Export.</p>"]
        for p in pages:
            body.append(f"<h2>{html.escape(p.title)}</h2>"
                        f"<p><a href='{html.escape(p.url)}'>{html.escape(p.url)}</a></p>")
            body += [f"<p dir='rtl' lang='ur'>{html.escape(x)}</p>" for x in p.paragraphs]
        Path(dest).write_text(
            "<!DOCTYPE html><html lang='ur'><head><meta charset='utf-8'>"
            f"<title>{APP_NAME}</title><style>body{{font-family:sans-serif;"
            "max-width:800px;margin:auto;line-height:2}</style></head><body>"
            + "\n".join(body) + "</body></html>", encoding="utf-8")
    elif fmt == "xml":
        parts = ["<?xml version='1.0' encoding='UTF-8'?>",
                 f"<extraction app='{APP_NAME}' org='{ORG}'>"]
        for p in pages:
            parts.append(f"<page><title>{xml_escape(p.title)}</title>"
                         f"<url>{xml_escape(p.url)}</url>"
                         f"<sourceType>{p.source_type}</sourceType>"
                         f"<date>{p.extracted_at}</date><paragraphs>")
            parts += [f"<paragraph>{xml_escape(x)}</paragraph>" for x in p.paragraphs]
            parts.append("</paragraphs></page>")
        parts.append("</extraction>")
        Path(dest).write_text("\n".join(parts), encoding="utf-8")
    elif fmt == "docx":
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        doc = Document()
        doc.add_heading(APP_NAME, 0)
        doc.add_paragraph(f"{ORG} — Extract. Preserve. Export.")
        for p in pages:
            doc.add_heading(p.title or p.url, 1)
            doc.add_paragraph(p.url)
            for para in p.paragraphs:
                par = doc.add_paragraph(para)
                par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        doc.save(dest)
    else:
        raise ValueError(f"Unknown format: {fmt}")
    return dest

# ---------- Database ----------
class Store:
    def __init__(self, db_path):
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS pages(
          id INTEGER PRIMARY KEY, url TEXT, title TEXT, source_type TEXT,
          status TEXT, extracted_at TEXT, fingerprint TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS paragraphs(
          id INTEGER PRIMARY KEY, page_id INTEGER, text TEXT, edited_text TEXT);
        CREATE TABLE IF NOT EXISTS jobs(
          id INTEGER PRIMARY KEY, kind TEXT, target TEXT, started_at TEXT,
          finished_at TEXT, pages INTEGER, failed INTEGER);
        CREATE TABLE IF NOT EXISTS exports(
          id INTEGER PRIMARY KEY, fmt TEXT, dest TEXT, created_at TEXT);
        """)
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(pages)")]
        if "links" not in cols:
            self.conn.execute("ALTER TABLE pages ADD COLUMN links TEXT DEFAULT '[]'")
        self.conn.commit()

    def known_pages(self):
        """url -> outgoing links, for resume (skip already-extracted)."""
        known = {}
        for url, links in self.conn.execute(
                "SELECT url, links FROM pages WHERE source_type='website'"):
            try:
                known[url] = json.loads(links or "[]")
            except Exception:
                known[url] = []
        return known

    def save_page(self, page: Page):
        fp = hashlib.sha256((page.url + "\n".join(page.paragraphs)).encode()).hexdigest()
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO pages(url,title,source_type,status,extracted_at,fingerprint,links)"
            " VALUES(?,?,?,?,?,?,?)",
            (page.url, page.title, page.source_type, page.status, page.extracted_at, fp,
             json.dumps(getattr(page, "links", []) or [])))
        if not cur.rowcount and getattr(page, "links", None):
            # Duplicate page: still refresh its saved links for resume.
            self.conn.execute("UPDATE pages SET links=? WHERE url=?",
                              (json.dumps(page.links), page.url))
        if cur.lastrowid and cur.rowcount:
            pid = cur.lastrowid
            self.conn.executemany("INSERT INTO paragraphs(page_id,text) VALUES(?,?)",
                                  [(pid, t) for t in page.paragraphs])
        self.conn.commit()

    def stats(self):
        q = lambda s: self.conn.execute(s).fetchone()[0] or 0
        return {
            "pages": q("SELECT COUNT(*) FROM pages"),
            "paragraphs": q("SELECT COUNT(*) FROM paragraphs"),
            "words": sum(len(r[0].split()) for r in
                         self.conn.execute("SELECT text FROM paragraphs")),
            "ocr": q("SELECT COUNT(*) FROM pages WHERE source_type IN ('ocr','pdf')"),
            "jobs": q("SELECT COUNT(*) FROM jobs"),
        }

    def all_pages(self):
        pages = []
        for row in self.conn.execute(
                "SELECT id,url,title,source_type,status,extracted_at FROM pages ORDER BY id"):
            paras = [r[0] for r in self.conn.execute(
                "SELECT COALESCE(edited_text,text) FROM paragraphs WHERE page_id=? ORDER BY id",
                (row[0],))]
            pages.append(Page(url=row[1], title=row[2], paragraphs=paras,
                              source_type=row[3], status=row[4], extracted_at=row[5]))
        return pages

    def log_job(self, kind, target, pages, failed):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.conn.execute("INSERT INTO jobs(kind,target,started_at,finished_at,pages,failed)"
                          " VALUES(?,?,?,?,?,?)", (kind, target, now, now, pages, failed))
        self.conn.commit()

    def log_export(self, fmt, dest):
        self.conn.execute("INSERT INTO exports(fmt,dest,created_at) VALUES(?,?,?)",
                          (fmt, dest, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        self.conn.commit()
