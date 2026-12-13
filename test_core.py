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
    print("ALL TESTS PASS")

if __name__ == "__main__":
    main()
