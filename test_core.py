"""Run: python test_core.py  (plain asserts, no pytest needed)"""
import json, tempfile
from pathlib import Path
import core

URDU = "بِسْمِ اللَّهِ الرَّحْمٰنِ الرَّحِيمِ۔ یہ اردو یونیکوڈ متن ہے، ٹ ڈ ڑ ے ھ شامل ہیں۔"
HTML = f"""<html><head><title>نمونہ صفحہ</title></head><body>
<nav>Home About Contact</nav><h1>اردو عنوان</h1><p>{URDU}</p>
<p>English paragraph should be filtered out.</p><p>{URDU}</p>
<footer>Copyright</footer></body></html>"""

def main():
    assert core.is_urdu(URDU)
    assert not core.is_urdu("This is English text only.")
    assert core.looks_urdu_not_arabic(URDU)
    page = core.extract_from_html(HTML, "https://example.com/")
    assert page.title == "نمونہ صفحہ", page.title
    assert URDU in page.paragraphs, page.paragraphs  # diacritics preserved, deduped
    assert page.paragraphs.count(URDU) == 1
    assert not any("English" in p for p in page.paragraphs)
    for bad in ["ftp://example.com", "http://localhost/x", "http://127.0.0.1/x"]:
        try:
            core.validate_url(bad); raise AssertionError(bad)
        except ValueError:
            pass
    assert core.Crawler._url_variants("https://www.example.com/x")[1] == \
        "https://example.com/x"
    assert core.Crawler._url_variants("https://example.com/x")[1] == \
        "https://www.example.com/x"
    assert "UrduUnicodeExtractor" in core.BROWSER_HEADERS["User-Agent"]
    assert "403" in core.Crawler.friendly_error(
        "https://example.com/", Exception("403 Client Error"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        td = Path(td)
        store = core.Store(td / "t.db")
        store.save_page(page); store.save_page(page)  # duplicate ignored
        assert store.stats()["paragraphs"] == len(page.paragraphs)
        for fmt in ["txt", "json", "csv", "html", "xml", "docx"]:
            out = td / f"out.{fmt}"
            core.export_pages([page], fmt, str(out))
            assert out.exists() and out.stat().st_size > 0, fmt
            if fmt in ("txt", "json", "html", "xml"):
                assert URDU in out.read_text(encoding="utf-8"), fmt
        data = json.loads((td / "out.json").read_text(encoding="utf-8"))
        assert data["pages"][0]["paragraphs"] == page.paragraphs
    # Resume: known page with saved links is skipped without fetching,
    # and only the new page counts.
    page.links = ["https://example.com/new"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        store = core.Store(Path(td) / "r.db")
        store.save_page(page)
        assert store.known_pages() == {"https://example.com/": ["https://example.com/new"]}
    class FakeResp:
        url = "https://example.com/new"
        headers = {"Content-Type": "text/html; charset=utf-8"}
        content = HTML.encode("utf-8")
        encoding = "utf-8"
        apparent_encoding = "utf-8"
        text = HTML
    crawler = core.Crawler("https://example.com/", max_pages=5, delay=0,
                           known={"https://example.com/": ["https://example.com/new"]})
    crawler._robots_ok = lambda url, session=None: True
    crawler._fetch = lambda session, url: FakeResp()
    got = crawler.run()
    assert [g.url for g in got] == ["https://example.com/new"], got
    assert crawler.skipped == 1 and crawler.failed == 0
    # URL filter: index page is traversed but not saved/counted.
    index_html = '<html><body><a href="/fatwa/1">x</a></body></html>'
    def fake_fetch(session, url):
        r = FakeResp()
        r.url = url
        r.text = index_html if url.endswith("/index") else HTML
        r.content = r.text.encode("utf-8")
        return r
    c2 = core.Crawler("https://example.com/index", max_pages=5, delay=0,
                      url_filter="/fatwa/")
    c2._robots_ok = lambda url, session=None: True
    c2._fetch = fake_fetch
    got2 = c2.run()
    assert [g.url for g in got2] == ["https://example.com/fatwa/1"], got2

    # ---- v1.0.4: canonical URLs ----
    canon = core.canonical_url
    assert canon("HTTP://WWW.Example.COM/fatwa/1/?utm_source=x&fbclid=y&b=2&a=1#top") \
        == "https://example.com/fatwa/1?a=1&b=2"
    assert canon("https://example.com") == canon("http://www.example.com/")
    assert canon("https://example.com:443/x/") == "https://example.com/x"
    assert canon("https://example.com/a/../b") == "https://example.com/b"
    assert canon("example.com/x?utm_medium=m") == "https://example.com/x"
    assert canon("C:\\docs\\file.pdf") == "C:\\docs\\file.pdf"  # OCR path untouched

    def fake_crawler(start, known=None, html=HTML, **kw):
        c = core.Crawler(start, delay=0, known=known or {}, **kw)
        c._robots_ok = lambda url, session=None: True
        def fetch(session, url):
            r = FakeResp(); r.url = url; r.text = html
            r.content = html.encode("utf-8"); return r
        c._fetch = fetch
        return c

    # Known page with EMPTY links is skipped without fetching.
    checkpoints = []
    c3 = fake_crawler("http://www.example.com/", max_pages=5,
                      known={"https://example.com/": []},
                      on_checkpoint=checkpoints.append)
    c3._fetch = lambda s, u: (_ for _ in ()).throw(AssertionError("fetched known"))
    assert c3.run() == [] and c3.skipped == 1
    assert checkpoints[-1] == []  # nothing left: frontier cleared

    # Depth does not grow while walking known pages: a long known chain
    # still reaches the new page even with max_depth=1.
    chain = {"https://example.com/a": ["https://example.com/b"],
             "https://example.com/b": ["https://example.com/c"],
             "https://example.com/c": ["https://example.com/new"]}
    c4 = fake_crawler("https://example.com/a", max_pages=5, max_depth=1,
                      known=chain)
    assert [g.url for g in c4.run()] == ["https://example.com/new"]
    assert c4.skipped == 3

    # Initial frontier queue is resumed; checkpoint saves the rest when
    # max_pages is hit.
    c5 = fake_crawler("https://example.com/", max_pages=5,
                      known={"https://example.com/": []},
                      initial_queue=[("http://www.example.com/queued/?utm_source=x", 3)])
    assert [g.url for g in c5.run()] == ["https://example.com/queued"]
    linked = ('<html><body><p>' + URDU + '</p>'
              '<a href="/1">1</a><a href="/2">2</a><a href="/3">3</a></body></html>')
    saved = []
    c6 = fake_crawler("https://example.com/", max_pages=1, html=linked,
                      on_checkpoint=saved.append)
    assert len(c6.run()) == 1
    assert sorted(saved[-1]) == [("https://example.com/1", 1),
                                  ("https://example.com/2", 1),
                                  ("https://example.com/3", 1)], saved

    # ---- v1.0.4: frontier + unexported/mark + import seed ----
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        td = Path(td)
        store = core.Store(td / "s.db")
        store.save_frontier(
            [("http://www.example.com/x/?utm_source=a", 2),
             ("https://example.com/y", 1), ("https://example.com/y/", 5)],
            "http://www.example.com/")
        assert store.load_frontier("https://example.com/") == [
            ("https://example.com/y", 1), ("https://example.com/x", 2)]
        assert store.frontier_count() == 2
        store.save_frontier([], "https://example.com/")  # finished: clear
        assert store.load_frontier("https://example.com/") == []

        p1 = core.Page(url="http://www.example.com/one/", title="t1",
                       paragraphs=[URDU], source_type="website")
        p2 = core.Page(url="https://example.com/two", title="t2",
                       paragraphs=[URDU], source_type="website",
                       links=["http://www.example.com/three/?utm_source=z"])
        store.save_page(p1); store.save_page(p2)
        assert [p.url for p in store.unexported_pages()] == [
            "https://example.com/one", "https://example.com/two"]
        # Marking via a www/http spelling still matches the canonical page.
        assert store.mark_exported(["http://www.example.com/one"]) == 1
        assert [p.url for p in store.unexported_pages()] == [
            "https://example.com/two"]
        assert store.unexported_count() == 1
        assert store.known_pages()["https://example.com/two"] == [
            "https://example.com/three"]
        # Export de-duplicates www/non-www spellings of the same page.
        dup = core.Page(url="http://www.example.com/two/", paragraphs=[URDU])
        core.export_pages([p2, dup], "json", str(td / "d.json"))
        exported = json.loads((td / "d.json").read_text(encoding="utf-8"))
        assert len(exported["pages"]) == 1
        assert exported["pages"][0]["links"] == ["https://example.com/three"]

        # Import an old-style export (no links field): seed known+exported.
        old = {"app": "Urdu Unicode Extractor", "version": "1.0.3",
               "exported_at": "2026-12-15T00:00:00+00:00",
               "pages": [
                   {"title": "a", "url": "http://www.example.com/old-a/",
                    "paragraphs": [URDU]},
                   {"title": "b", "url": "https://example.com/old-b",
                    "paragraphs": [URDU],
                    "links": ["https://example.com/old-c"]}]}
        (td / "INFO.json").write_text(json.dumps(old), encoding="utf-8")
        result = store.import_export_json(td / "INFO.json")
        assert result == {"total": 2, "imported": 2,
                          "marked_exported": 0, "skipped": 0}, result
        known = store.known_pages()
        assert known["https://example.com/old-a"] is None  # links unknown
        assert known["https://example.com/old-b"] == [
            "https://example.com/old-c"]
        # Imported pages are exported already: only p2 is still new.
        assert [p.url for p in store.unexported_pages()] == [
            "https://example.com/two"]
        result2 = store.import_export_json(td / "INFO.json")  # idempotent
        assert result2["imported"] == 0 and result2["marked_exported"] == 2
        store.mark_exported(store.unexported_pages())
        assert store.unexported_pages() == []

        # Known-with-unknown-links page: fetched once to harvest links,
        # never counted again; the new page beyond it is extracted.
        harvest_html = ('<html><body><p>' + URDU + '</p>'
                        '<a href="/fresh">f</a></body></html>')
        seen_pages = []
        c7 = fake_crawler("https://example.com/old-a", max_pages=5,
                          html=harvest_html,
                          known={"https://example.com/old-a": None},
                          on_page=seen_pages.append)
        assert [g.url for g in c7.run()] == ["https://example.com/fresh"]
        assert c7.skipped == 1
        assert seen_pages[0].url == "https://example.com/old-a"
        assert seen_pages[0].links == ["https://example.com/fresh"]

    # Migration: a pre-1.0.4 database gains exported_at + frontier, and
    # its pages count as not-yet-exported until an old export is imported.
    import sqlite3
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        db = Path(td) / "old.db"
        conn = sqlite3.connect(db)
        conn.executescript("""
        CREATE TABLE pages(id INTEGER PRIMARY KEY, url TEXT, title TEXT,
          source_type TEXT, status TEXT, extracted_at TEXT,
          fingerprint TEXT UNIQUE, links TEXT DEFAULT '[]');
        CREATE TABLE paragraphs(id INTEGER PRIMARY KEY, page_id INTEGER,
          text TEXT, edited_text TEXT);
        INSERT INTO pages(url,title,source_type,status,extracted_at,
          fingerprint,links) VALUES('http://www.example.com/legacy/','t',
          'website','ok','','fp1','[]');
        INSERT INTO paragraphs(page_id,text) VALUES(1,'x');
        """)
        conn.commit(); conn.close()
        store = core.Store(db)
        cols = [r[1] for r in store.conn.execute("PRAGMA table_info(pages)")]
        assert "exported_at" in cols
        assert [p.url for p in store.unexported_pages()] == [
            "https://example.com/legacy"]
        assert store.known_pages() == {"https://example.com/legacy": []}
        assert store.frontier_count() == 0
    print("ALL TESTS PASS")

if __name__ == "__main__":
    main()
