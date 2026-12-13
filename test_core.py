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
    print("ALL TESTS PASS")

if __name__ == "__main__":
    main()
