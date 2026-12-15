"""Urdu Unicode Extractor - core engine (MEEM ONLINE ACADEMY).
Extract. Preserve. Export. Only process content you are authorized to reuse."""
import csv, hashlib, threading, html, io, ipaddress, json, re, socket, sqlite3, time
import unicodedata, urllib.robotparser
from dataclasses import dataclass, field, replace as dc_replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import (parse_qsl, quote, unquote, urlencode, urljoin,
                          urlparse, urlunparse)
from xml.sax.saxutils import escape as xml_escape

APP_NAME = "Urdu Unicode Extractor"
ORG = "MEEM ONLINE ACADEMY"
VERSION = "1.0.6"

# Many Urdu websites sit behind a firewall that rejects unknown/minimal
# clients with 403 or a dropped connection. Send the same ordinary headers
# a desktop browser sends, while still identifying this tool honestly in
# the User-Agent. This does not bypass logins, paywalls or CAPTCHAs.
BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/131.0.0.0 Safari/537.36 "
                   f"UrduUnicodeExtractor/{VERSION} (MEEM ONLINE ACADEMY)"),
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

# ---------- Canonical URLs (resume / de-duplication) ----------
# Tracking parameters that never change which page is shown. Dropping them
# (plus www/https/trailing-slash differences) means the same page reached
# through different-looking links is recognised as ONE page everywhere:
# known/seen checks, the frontier queue and exports.
TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "mc_cid",
    "mc_eid", "igshid", "yclid", "_ga", "_gl", "vero_id", "oly_enc_id",
    "oly_anon_id", "__s", "rb_clickid", "s_cid", "mkt_tok",
}

def canonical_url(url: str) -> str:
    """One stable spelling per page: https, lower-case host without www,
    no default port, no trailing slash (except root), no fragment, no
    tracking parameters, remaining query parameters sorted.
    Non-http values (file paths for OCR/PDF pages) pass through unchanged."""
    raw = (url or "").strip()
    if not raw:
        return raw
    if "://" not in raw:
        # Bare host/path typed by the user; a local file path has no dot
        # in its first segment and is left alone.
        first = raw.split("/")[0]
        if "." not in first or " " in raw or "\\" in raw:
            return raw
        raw = "https://" + raw
    p = urlparse(raw)
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        return raw
    host = p.hostname.lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    try:
        port = p.port
    except ValueError:
        port = None
    netloc = host
    if port and port not in (80, 443):
        netloc = f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", unquote(p.path or "/"))
    # Resolve "." / ".." segments without touching the rest of the path.
    parts = []
    for seg in path.split("/"):
        if seg == "..":
            if parts:
                parts.pop()
        elif seg not in ("", "."):
            parts.append(seg)
    path = "/" + "/".join(parts)
    path = quote(path, safe="/:@!$&'()*+,;=-._~%")
    query_items = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                   if not k.lower().startswith("utm_")
                   and k.lower() not in TRACKING_PARAMS]
    query = urlencode(sorted(query_items))
    return urlunparse(("https", netloc, path, "", query, ""))

def _canonical_links(links):
    out, seen = [], set()
    for link in links or []:
        c = canonical_url(link)
        if c.startswith("http") and c not in seen:
            seen.add(c)
            out.append(c)
    return out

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
    return Page(url=canonical_url(url), title=title, paragraphs=paras,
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
                 known=None, url_filter="", initial_queue=None,
                 on_checkpoint=None):
        self.start = canonical_url(validate_url(start_url))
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
        # canonical url -> outgoing links, from earlier runs (resume).
        # A non-empty list: walk those links without fetching again.
        # None OR [] means "extracted but links unknown" (old versions
        # stored [] for every page, and old INFO exports have no links
        # at all): fetch it once only to harvest links, never
        # count/export it again. Treating [] as "no links, skip" was
        # the v1.0.4 dead end: the homepage skipped, the frontier was
        # empty, and the run finished with 0 new pages.
        self.known = {}
        for url, links in (known or {}).items():
            key = canonical_url(url)
            if not key.startswith("http"):
                continue
            if links is None:
                self.known.setdefault(key, None)
            else:
                merged = _canonical_links(
                    list(self.known.get(key) or []) + list(links))
                self.known[key] = merged
        self.url_filter = (url_filter or "").strip()
        # Saved frontier from an earlier run: [(url, depth), ...] or
        # [{"url":…, "depth":…}, …]. Crawling continues from there.
        self.initial_queue = []
        for entry in initial_queue or []:
            if isinstance(entry, dict):
                q_url, q_depth = entry.get("url", ""), entry.get("depth", 0)
            else:
                q_url, q_depth = entry[0], (entry[1] if len(entry) > 1 else 0)
            q_url = canonical_url(q_url)
            if q_url.startswith("http"):
                self.initial_queue.append((q_url, max(0, int(q_depth or 0))))
        # Called with the remaining queue [(url, depth), ...] when the
        # run ends, hits max_pages or is cancelled (and periodically),
        # so the frontier can be saved and resumed later. An empty list
        # means nothing is left.
        self.on_checkpoint = on_checkpoint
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

    def _enqueue_items(self, items):
        """Queue (url, depth) items for this run.

        Known pages with saved links are walked for free (no fetch):
        their links are queued instead, depth unchanged. Known pages
        whose links are unknown go to the harvest queue (fetched once
        for links only). Unknown pages go to the new queue, which is
        always drained first so new pages are reached quickly instead
        of after harvesting thousands of old pages."""
        stack = [(canonical_url(u), d) for u, d in reversed(list(items))]
        while stack:
            url, depth = stack.pop()
            if url in self._seen or not url.startswith("http"):
                continue
            if self.same_domain and \
                    (urlparse(url).hostname or "") != self._domain:
                continue
            self._seen.add(url)
            known_links = self.known.get(url)
            if url in self.known and known_links:
                self.skipped += 1
                if self.skipped % 100 == 0:
                    self.on_log(f"Skipped {self.skipped} "
                                "already-extracted pages…")
                for nxt in reversed(known_links):
                    stack.append((canonical_url(nxt), depth))
            elif url in self.known:
                self._q_harvest.append((url, depth))
            else:
                self._q_new.append((url, depth))

    def _enqueue(self, links, depth):
        self._enqueue_items([(link, depth) for link in links])

    def _remaining_queue(self):
        return list(self._q_new) + list(self._q_harvest)

    @staticmethod
    def _page_links(html_text, url):
        from bs4 import BeautifulSoup
        links, seen = [], set()
        for a in BeautifulSoup(html_text, "html.parser").find_all("a", href=True):
            nxt = canonical_url(urljoin(url, a["href"]))
            if nxt.startswith("http") and nxt not in seen:
                seen.add(nxt)
                links.append(nxt)
        return links

    def _checkpoint(self, queue):
        if self.on_checkpoint is None:
            return
        try:
            self.on_checkpoint([(u, d) for u, d in queue])
        except Exception as e:  # saving the frontier must not kill a run
            self.on_log(f"Could not save resume queue: {e}")

    def run(self):
        import requests
        from collections import deque
        self._domain = urlparse(self.start).hostname or ""
        self._seen = set()
        self._q_new = deque()      # unknown pages: fetched + counted
        self._q_harvest = deque()  # known pages: fetched for links only
        # Frontier rebuild seed: every known page on this domain, most
        # recently extracted first, filter-matching pages first. Used
        # only when both queues run dry before max_pages, so an empty
        # saved frontier can never strand the run at 0 new pages:
        # old pages' links rebuild the road to new pages.
        known_urls = [u for u in self.known
                      if (urlparse(u).hostname or "") == self._domain]
        if self.url_filter:
            matching = [u for u in known_urls if self.url_filter in u]
            rest = [u for u in known_urls if self.url_filter not in u]
            self._seed_known = list(reversed(matching)) + list(reversed(rest))
        else:
            self._seed_known = list(reversed(known_urls))
        self._seed_logged = False
        # Start page first (discovers newly linked pages), then the
        # saved frontier queue from where the last run stopped.
        self._enqueue_items([(self.start, 0)] + list(self.initial_queue))
        session = requests.Session()
        session.headers.update(BROWSER_HEADERS)
        if self.known:
            self.on_log(f"Resume: {len(self.known)} pages already extracted "
                        "will be skipped; only new pages count.")
        if self.initial_queue:
            self.on_log(f"Resume: continuing from saved queue "
                        f"({len(self.initial_queue)} pages waiting).")
        try:
            self._run_queue(session)
        finally:
            # End / max_pages / cancel / error: save whatever is left so
            # the next run continues exactly from here. Empty = finished.
            self._checkpoint(self._remaining_queue())
        if self.skipped:
            self.on_log(f"Skipped {self.skipped} already-extracted pages in total.")
        remaining = self._remaining_queue()
        if remaining:
            self.on_log(f"{len(remaining)} pages still in queue — saved for "
                        "resume; run again to continue from there.")
        return self.pages

    def _run_queue(self, session):
        while len(self.pages) < self.max_pages and not self.cancelled:
            while self.paused and not self.cancelled:
                time.sleep(0.2)
            if self.cancelled:
                break
            if self._q_new:
                url, depth = self._q_new.popleft()
            elif self._q_harvest:
                url, depth = self._q_harvest.popleft()
            elif self._seed_known:
                # Both queues dry but max not reached: rebuild the
                # frontier from old pages (their saved links, or one
                # links-only fetch each) until new pages appear.
                if not self._seed_logged:
                    self._seed_logged = True
                    self.on_log(
                        "Frontier khali thi — purane pages ke links se "
                        "rasta dobara bana raha hai taake naye pages milen…")
                self._enqueue_items([(self._seed_known.pop(0), 0)])
                continue
            else:
                break
            url = canonical_url(url)
            if not self._robots_ok(url, session):
                self.on_log(f"robots.txt blocks: {url}")
                continue
            try:
                validate_url(url)
                try:
                    r = self._fetch(session, url)
                except Exception as fetch_error:
                    if self.cancelled:
                        raise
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
                page.links_checked = True
                # Walking a known page (links were unknown, e.g. seeded
                # from an old export) does not increase depth.
                child_depth = depth if url in self.known else depth + 1
                if self.url_filter and self.url_filter not in url:
                    # Index/list page: follow its links, do not save/count it.
                    if depth < self.max_depth or url in self.known:
                        self._enqueue(page.links, child_depth)
                        if url in self.known:
                            self.skipped += 1
                            self.known[url] = page.links
                            self.on_page(page)  # save harvested links
                elif url in self.known:
                    # Already extracted, links were unknown: keep the
                    # links for next time, do not count/export it again.
                    self.skipped += 1
                    self.known[url] = page.links
                    self.on_page(page)
                    self._enqueue(page.links, child_depth)
                elif not page.paragraphs:
                    if depth < self.max_depth:
                        self._enqueue(page.links, child_depth)
                else:
                    self.pages.append(page)
                    self.known[url] = page.links
                    self.on_page(page)
                    self.on_log(f"OK {url} — {len(page.paragraphs)} paragraphs")
                    if depth < self.max_depth:
                        self._enqueue(page.links, child_depth)
                    if len(self.pages) % 50 == 0:
                        self._checkpoint(self._remaining_queue())
            except Exception as e:
                if self.cancelled:
                    # Put the interrupted page back so resume retries it.
                    if url in self.known:
                        self._q_harvest.appendleft((url, depth))
                    else:
                        self._q_new.appendleft((url, depth))
                    break
                self.failed += 1
                self.on_log(self.friendly_error(url, e))
            if self.delay:
                time.sleep(self.delay)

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
    # De-duplicate by canonical URL: www/non-www, http/https, tracking
    # parameters or a trailing slash must never export a page twice.
    deduped, seen_urls = [], set()
    for pg in pages:
        key = canonical_url(pg.url)
        if key.startswith("http"):
            if key in seen_urls:
                continue
            seen_urls.add(key)
            pg = dc_replace(pg, url=key)
        deduped.append(pg)
    pages = deduped
    if fmt == "txt":
        lines = [f"{APP_NAME} — {ORG}", "Extract. Preserve. Export.", ""]
        for pg in pages:
            lines += [pg.title, pg.url, ""] + pg.paragraphs + ["", "-" * 40, ""]
        Path(dest).write_text("\n".join(lines), encoding="utf-8")
    elif fmt == "json":
        data = {"app": APP_NAME, "org": ORG, "version": VERSION,
                "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "pages": [{"title": p.title, "url": p.url, "source_type": p.source_type,
                           "extracted_at": p.extracted_at, "paragraphs": p.paragraphs,
                           # Links let a later Import seed resume fully
                           # (known pages can be walked without refetching).
                           "links": _canonical_links(getattr(p, "links", []))}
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
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=30)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=30000")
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
        CREATE TABLE IF NOT EXISTS frontier(
          url TEXT PRIMARY KEY, depth INTEGER, start_url TEXT, saved_at TEXT);
        """)
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(pages)")]
        if "links" not in cols:
            self.conn.execute("ALTER TABLE pages ADD COLUMN links TEXT DEFAULT '[]'")
        if "links_checked" not in cols:
            # 1 = links column came from a real fetch (an empty list
            # then truly means "no outgoing links"). Pre-1.0.5 rows
            # default to 0: their '[]' only means "links unknown", so
            # resume fetches them once for links instead of skipping
            # them into a dead end.
            self.conn.execute(
                "ALTER TABLE pages ADD COLUMN links_checked INTEGER DEFAULT 0")
        if "exported_at" not in cols:
            # NULL = not exported yet. Export Center exports only these
            # by default, so old pages never repeat in a new export.
            # Pre-1.0.4 pages start as NULL on purpose: importing the
            # last old export file marks exactly those pages exported.
            self.conn.execute("ALTER TABLE pages ADD COLUMN exported_at TEXT")
        self.conn.commit()
        self._canonicalize_stored_urls()

    def _canonicalize_stored_urls(self):
        """Rewrite stored website URLs to canonical spelling where that
        does not collide with another row (collisions are merged on
        read instead, so no data is ever deleted here)."""
        rows = list(self.conn.execute(
            "SELECT id,url FROM pages WHERE source_type='website'"))
        existing = {r[1] for r in rows}
        for pid, url in rows:
            canon = canonical_url(url or "")
            if canon != url and canon not in existing:
                self.conn.execute("UPDATE pages SET url=? WHERE id=?",
                                  (canon, pid))
                existing.discard(url)
                existing.add(canon)
        self.conn.commit()

    def known_pages(self):
        """canonical url -> outgoing links, for resume.

        [links] = walk these without fetching again.
        []      = fetched before and genuinely has no outgoing links.
        None    = extracted but links unknown (old '[]' rows, imported
                  old exports): fetch once to harvest links only."""
        known = {}
        for url, links, checked in self.conn.execute(
                "SELECT url, links, links_checked FROM pages "
                "WHERE source_type='website' ORDER BY id"):
            key = canonical_url(url or "")
            if not key.startswith("http"):
                continue
            try:
                parsed = _canonical_links(json.loads(links or "[]"))
            except Exception:
                parsed = []
            if parsed:
                known[key] = _canonical_links(
                    list(known.get(key) or []) + parsed)
            elif checked:
                known.setdefault(key, [])
            else:
                known.setdefault(key, None)
        return known

    def save_page(self, page: Page):
        if (page.url or "").startswith("http"):
            page.url = canonical_url(page.url)
        links = _canonical_links(getattr(page, "links", []) or [])
        links_checked = 1 if (links or getattr(page, "links_checked", False)) else 0
        fp = hashlib.sha256((page.url + "\n".join(page.paragraphs)).encode()).hexdigest()
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO pages(url,title,source_type,status,extracted_at,fingerprint,links,links_checked)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (page.url, page.title, page.source_type, page.status, page.extracted_at, fp,
             json.dumps(links), links_checked))
        if not cur.rowcount:
            # Duplicate page (same fingerprint, or same canonical URL
            # saved by an older version): refresh its saved links for
            # resume, but never wipe known links with an empty list
            # unless they were unknown (NULL, imported seed).
            row = self.conn.execute(
                "SELECT id,links FROM pages WHERE fingerprint=? OR url=? "
                "ORDER BY id LIMIT 1", (fp, page.url)).fetchone()
            if row and (links or links_checked):
                self.conn.execute(
                    "UPDATE pages SET links=?, links_checked=1 WHERE id=?",
                    (json.dumps(links), row[0]))
        if cur.lastrowid and cur.rowcount:
            pid = cur.lastrowid
            self.conn.executemany("INSERT INTO paragraphs(page_id,text) VALUES(?,?)",
                                  [(pid, t) for t in page.paragraphs])
        self.conn.commit()

    # ----- export tracking: only NEW pages by default -----
    def _pages_where(self, where="", params=()):
        pages, seen_urls = [], set()
        for row in self.conn.execute(
                "SELECT id,url,title,source_type,status,extracted_at,links "
                f"FROM pages {where} ORDER BY id", params):
            url = canonical_url(row[1] or "")
            if url.startswith("http"):
                if url in seen_urls:
                    continue  # www/non-www duplicate row: export once
                seen_urls.add(url)
            paras = [r[0] for r in self.conn.execute(
                "SELECT COALESCE(edited_text,text) FROM paragraphs WHERE page_id=? ORDER BY id",
                (row[0],))]
            try:
                links = _canonical_links(json.loads(row[6] or "[]"))
            except Exception:
                links = []
            pages.append(Page(url=url, title=row[2], paragraphs=paras,
                              source_type=row[3], status=row[4],
                              extracted_at=row[5], links=links))
        return pages

    def all_pages(self):
        return self._pages_where()

    def unexported_pages(self):
        """Pages never exported yet — the Export Center default."""
        return self._pages_where(
            "WHERE exported_at IS NULL OR exported_at=''")

    def unexported_count(self):
        # URL-only scan (no paragraphs) so the UI can refresh it often.
        seen = set()
        for (url,) in self.conn.execute(
                "SELECT url FROM pages WHERE exported_at IS NULL "
                "OR exported_at=''"):
            seen.add(canonical_url(url or ""))
        return len(seen)

    def known_count(self):
        seen = set()
        for (url,) in self.conn.execute(
                "SELECT url FROM pages WHERE source_type='website'"):
            key = canonical_url(url or "")
            if key.startswith("http"):
                seen.add(key)
        return len(seen)

    def mark_exported(self, urls, when=None):
        """Mark pages exported (accepts URLs or Page objects, matched
        by canonical URL). Returns how many rows were updated."""
        wanted = {canonical_url(getattr(u, "url", u) or "") for u in urls}
        wanted.discard("")
        if not wanted:
            return 0
        stamp = when or datetime.now(timezone.utc).isoformat(timespec="seconds")
        updated = 0
        for pid, url in list(self.conn.execute("SELECT id,url FROM pages")):
            if canonical_url(url or "") in wanted:
                cur = self.conn.execute(
                    "UPDATE pages SET exported_at=? WHERE id=?", (stamp, pid))
                updated += cur.rowcount
        self.conn.commit()
        return updated

    # ----- frontier: saved crawl queue, resume where it stopped -----
    def save_frontier(self, entries, start_url=""):
        """Replace the saved queue for this start URL with `entries`
        ([(url, depth), ...]). Empty entries = crawl finished, clear it."""
        start_key = canonical_url(start_url) if start_url else ""
        self.conn.execute("DELETE FROM frontier WHERE start_url=?", (start_key,))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        best = {}
        for entry in entries or []:
            if isinstance(entry, dict):
                q_url, q_depth = entry.get("url", ""), entry.get("depth", 0)
            else:
                q_url, q_depth = entry[0], (entry[1] if len(entry) > 1 else 0)
            q_url = canonical_url(q_url)
            if not q_url.startswith("http"):
                continue
            q_depth = max(0, int(q_depth or 0))
            if q_url not in best or q_depth < best[q_url]:
                best[q_url] = q_depth
        self.conn.executemany(
            "INSERT OR REPLACE INTO frontier(url,depth,start_url,saved_at) "
            "VALUES(?,?,?,?)",
            [(u, d, start_key, now) for u, d in best.items()])
        self.conn.commit()
        return len(best)

    def load_frontier(self, start_url=None):
        if start_url:
            rows = self.conn.execute(
                "SELECT url,depth FROM frontier WHERE start_url=? "
                "ORDER BY depth,rowid", (canonical_url(start_url),))
        else:
            rows = self.conn.execute(
                "SELECT url,depth FROM frontier ORDER BY depth,rowid")
        return [(canonical_url(u), int(d or 0)) for u, d in rows]

    def clear_frontier(self, start_url=None):
        if start_url:
            self.conn.execute("DELETE FROM frontier WHERE start_url=?",
                              (canonical_url(start_url),))
        else:
            self.conn.execute("DELETE FROM frontier")
        self.conn.commit()

    def frontier_count(self, start_url=None):
        if start_url:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM frontier WHERE start_url=?",
                (canonical_url(start_url),)).fetchone()
        else:
            row = self.conn.execute("SELECT COUNT(*) FROM frontier").fetchone()
        return row[0] or 0

    # ----- import an old export: seed known + exported -----
    def import_export_json(self, path):
        """Seed resume from a previous JSON export (e.g. an old INFO
        file, or after changing computers). Every page in the file
        becomes known (never extracted again) and exported (never in a
        'new pages only' export again). Pages already in the database
        are only marked exported; missing pages are inserted with
        their paragraphs. Returns counts dict."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            entries = data.get("pages") or []
            exported_at = data.get("exported_at") or ""
        elif isinstance(data, list):
            entries, exported_at = data, ""
        else:
            raise ValueError("This file is not an Urdu Unicode Extractor "
                             "JSON export.")
        stamp = exported_at or datetime.now(timezone.utc).isoformat(
            timespec="seconds")
        existing = {}
        for pid, url in self.conn.execute("SELECT id,url FROM pages"):
            existing.setdefault(canonical_url(url or ""), pid)
        imported = marked = skipped = 0
        seen_in_file = set()
        for entry in entries:
            if not isinstance(entry, dict):
                skipped += 1
                continue
            url = canonical_url(entry.get("url") or "")
            if not url.startswith("http") or url in seen_in_file:
                skipped += 1
                continue
            seen_in_file.add(url)
            paragraphs = [str(p) for p in entry.get("paragraphs") or []]
            links = entry.get("links")
            links_json = (json.dumps(_canonical_links(links))
                          if isinstance(links, list) else None)
            if url in existing:
                pid = existing[url]
                self.conn.execute(
                    "UPDATE pages SET exported_at=? WHERE id=?", (stamp, pid))
                if links_json is not None:
                    self.conn.execute(
                        "UPDATE pages SET links=?, links_checked=1 "
                        "WHERE id=? AND (links IS NULL OR links='[]' "
                        "OR COALESCE(links_checked,0)=0)",
                        (links_json, pid))
                marked += 1
                continue
            fp = hashlib.sha256(
                (url + "\n".join(paragraphs)).encode()).hexdigest()
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO pages(url,title,source_type,status,"
                "extracted_at,fingerprint,links,exported_at,links_checked) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (url, entry.get("title") or "", "website", "ok",
                 entry.get("extracted_at") or stamp, fp, links_json, stamp,
                 1 if links_json is not None else 0))
            if cur.rowcount and cur.lastrowid:
                self.conn.executemany(
                    "INSERT INTO paragraphs(page_id,text) VALUES(?,?)",
                    [(cur.lastrowid, t) for t in paragraphs])
                existing[url] = cur.lastrowid
                imported += 1
            else:
                skipped += 1
        self.conn.commit()
        return {"total": len(entries), "imported": imported,
                "marked_exported": marked, "skipped": skipped}

    def stats(self):
        q = lambda s: self.conn.execute(s).fetchone()[0] or 0
        return {
            "pages": q("SELECT COUNT(*) FROM pages"),
            "paragraphs": q("SELECT COUNT(*) FROM paragraphs"),
            "words": sum(len(r[0].split()) for r in
                         self.conn.execute("SELECT text FROM paragraphs")),
            "ocr": q("SELECT COUNT(*) FROM pages WHERE source_type IN ('ocr','pdf')"),
            "jobs": q("SELECT COUNT(*) FROM jobs"),
            "known": self.known_count(),
            "unexported": self.unexported_count(),
            "frontier": self.frontier_count(),
        }

    def log_job(self, kind, target, pages, failed):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.conn.execute("INSERT INTO jobs(kind,target,started_at,finished_at,pages,failed)"
                          " VALUES(?,?,?,?,?,?)", (kind, target, now, now, pages, failed))
        self.conn.commit()

    def log_export(self, fmt, dest):
        self.conn.execute("INSERT INTO exports(fmt,dest,created_at) VALUES(?,?,?)",
                          (fmt, dest, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        self.conn.commit()
