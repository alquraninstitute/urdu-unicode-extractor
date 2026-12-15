"""Urdu Unicode Extractor — MEEM ONLINE ACADEMY. Extract. Preserve. Export."""
import os, sys, threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, QObject
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox, QPlainTextEdit,
    QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

import core

NAVY, NAVY2, GOLD, CREAM, TEXT = "#092B4D", "#123E69", "#E8B84E", "#FBFAF6", "#172B43"
STYLE = f"""
QMainWindow, QWidget {{ background:{CREAM}; color:{TEXT}; font-family:'Segoe UI',sans-serif; }}
QPushButton {{ background:{NAVY}; color:white; border:none; border-radius:8px; padding:9px 16px; }}
QPushButton:hover {{ background:{NAVY2}; }}
QPushButton#gold {{ background:{GOLD}; color:{NAVY}; font-weight:bold; }}
QLineEdit, QPlainTextEdit, QListWidget, QSpinBox {{ background:white; border:1px solid #d8d2c4;
  border-radius:8px; padding:7px; }}
QLabel#h {{ font-size:20px; font-weight:bold; color:{NAVY}; }}
"""

class Signals(QObject):
    log = Signal(str)
    page = Signal(object)
    done = Signal(str)
    checkpoint = Signal(object, str)

class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Urdu Unicode Extractor — MEEM ONLINE ACADEMY")
        self.setMinimumSize(900, 560)
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            self.resize(min(1180, avail.width()-40), min(760, avail.height()-40))
            self.move(avail.center().x()-self.width()//2, avail.center().y()-self.height()//2)
        else:
            self.resize(1100, 700)
        self.setStyleSheet(STYLE)
        data_dir = Path(os.environ.get("APPDATA", Path.home())) / "UrduUnicodeExtractor"
        data_dir.mkdir(parents=True, exist_ok=True)
        self.store = core.Store(data_dir / "data.db")
        self.pages = self.store.all_pages()
        self.crawler = None
        self.sig = Signals()
        self.sig.log.connect(lambda m: self.log.appendPlainText(m))
        self.sig.page.connect(self._on_page)
        self.sig.done.connect(self._on_done)
        self.sig.checkpoint.connect(lambda e,u: self.store.save_frontier(e,u))
        self._refresh_timer = QTimer(self); self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self._refresh)
        self._running = False

        root = QWidget(); layout = QHBoxLayout(root); layout.setContentsMargins(0, 0, 0, 0)
        side = QWidget(); side.setFixedWidth(230)
        side.setStyleSheet(f"background:{NAVY};")
        sl = QVBoxLayout(side)
        logo = QLabel("MEEM\nONLINE ACADEMY")
        logo.setStyleSheet(f"color:{GOLD};font-size:19px;font-weight:bold;padding:14px;")
        sl.addWidget(logo)
        sub = QLabel("Urdu Unicode Extractor\nExtract. Preserve. Export.")
        sub.setStyleSheet("color:white;padding:0 14px 14px 14px;")
        sl.addWidget(sub)
        self.stack = QStackedWidget()
        self.nav = QListWidget()
        self.nav.setStyleSheet(f"background:{NAVY};color:white;border:none;font-size:15px;")
        for name in ["Dashboard", "Website Scanner", "OCR Studio", "Extracted Data",
                     "Export Center", "History", "About"]:
            self.nav.addItem(name)
        self.nav.currentRowChanged.connect(self._nav)
        sl.addWidget(self.nav, 1)
        foot = QLabel("A Product by\nMEEM ONLINE ACADEMY")
        foot.setStyleSheet(f"color:{GOLD};padding:14px;font-size:12px;")
        sl.addWidget(foot)
        layout.addWidget(side); layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.stack.addWidget(self._dashboard())
        self.stack.addWidget(self._scanner())
        self.stack.addWidget(self._ocr())
        self.stack.addWidget(self._data())
        self.stack.addWidget(self._export())
        self.stack.addWidget(self._history())
        self.stack.addWidget(self._about())
        self.nav.setCurrentRow(0)
        self._refresh()

    # ---------- pages ----------
    def _page(self, title):
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(26, 22, 26, 22)
        h = QLabel(title); h.setObjectName("h"); v.addWidget(h)
        return w, v

    def _dashboard(self):
        w, v = self._page("Dashboard")
        self.stats_label = QLabel(); self.stats_label.setStyleSheet("font-size:16px;line-height:1.6;")
        v.addWidget(self.stats_label)
        note = QLabel("Only extract content you are authorized to access and reuse. "
                      "robots.txt is respected; private addresses are blocked.")
        note.setWordWrap(True); v.addWidget(note); v.addStretch(1)
        return w

    def _scanner(self):
        w, v = self._page("Website Scanner")
        self.url = QLineEdit(); self.url.setPlaceholderText("https://example.com")
        v.addWidget(self.url)
        row = QHBoxLayout()
        self.max_pages = QSpinBox(); self.max_pages.setRange(1, 100000); self.max_pages.setValue(500)
        self.max_depth = QSpinBox(); self.max_depth.setRange(0, 20); self.max_depth.setValue(5)
        self.same_domain = QCheckBox("Same domain only"); self.same_domain.setChecked(True)
        self.urdu_only = QCheckBox("Urdu only"); self.urdu_only.setChecked(True)
        row.addWidget(QLabel("Max pages")); row.addWidget(self.max_pages)
        row.addWidget(QLabel("Depth")); row.addWidget(self.max_depth)
        row.addWidget(self.same_domain); row.addWidget(self.urdu_only); row.addStretch(1)
        v.addLayout(row)
        btns = QHBoxLayout()
        for label, fn, gold in [("Start", self._start, True), ("Pause", self._pause, False),
                                ("Resume", self._resume, False), ("Cancel", self._cancel, False)]:
            b = QPushButton(label)
            if label == "Start": self.start_btn = b
            if gold: b.setObjectName("gold")
            b.clicked.connect(fn); btns.addWidget(b)
        btns.addStretch(1); v.addLayout(btns)
        self.url_filter = QLineEdit()
        self.url_filter.setPlaceholderText(
            "Only save pages whose URL contains (optional), e.g. /fatwa/")
        v.addWidget(self.url_filter)
        tip = QLabel("Tip: first test with Max pages 5. Keep 'Same domain only' "
                     "ticked. You may paste a single inner page link too — "
                     "its Urdu text will be extracted. Only extract content "
                     "you are authorized to reuse.")
        tip.setWordWrap(True); v.addWidget(tip)
        # Resume (v1.0.4): continue where the last run stopped; pages
        # already extracted are skipped and never exported again.
        # Sirf ek check ka nishan: ON = jahan chhora tha wahin se
        # (purane skip, sirf naye pages); OFF = nayi series se shuru.
        self.resume = QCheckBox(
            "Resume — jahan chhora tha wahin se shuru karein "
            "(check hata dein to nayi series se shuru hoga)")
        self.resume.setChecked(True)
        self.resume.setStyleSheet(f"font-weight:bold;color:{NAVY};")
        v.addWidget(self.resume)
        self.resume_status = QLabel()
        self.resume_status.setWordWrap(True)
        self.resume_status.setStyleSheet(
            f"background:white;border:1px solid {GOLD};border-radius:8px;"
            "padding:8px;")
        v.addWidget(self.resume_status)
        imp = QPushButton("Purani export file se resume seekhein (Import)")
        imp.clicked.connect(self._import_export)
        v.addWidget(imp)
        imp_tip = QLabel(
            "Agar computer badla hai ya purani export (INFO) file hai, to "
            "pehle woh JSON file yahan Import karein — us ke pages 'pehle "
            "se maujood + export shuda' samjhe jayenge aur dobara nahi "
            "aayenge. (Import an old JSON export so its pages are known "
            "and already-exported.)")
        imp_tip.setWordWrap(True); v.addWidget(imp_tip)
        self.log = QPlainTextEdit(); self.log.setReadOnly(True); self.log.setMaximumBlockCount(2000)
        v.addWidget(self.log, 1)
        return w

    def _ocr(self):
        w, v = self._page("OCR Studio")
        v.addWidget(QLabel("PDF with embedded Urdu text works directly. Scanned images/PDFs "
                           "need Tesseract OCR with Urdu data (urd) — see README. "
                           "OCR text is marked separately and is not verified original text."))
        b = QPushButton("Select PDF / Image"); b.setObjectName("gold")
        b.clicked.connect(self._ocr_file); v.addWidget(b)
        self.ocr_out = QPlainTextEdit(); self.ocr_out.setReadOnly(True)
        self.ocr_out.setLayoutDirection(Qt.RightToLeft)
        v.addWidget(self.ocr_out, 1)
        return w

    def _data(self):
        w, v = self._page("Extracted Data")
        self.search = QLineEdit(); self.search.setPlaceholderText("Search extracted Urdu text…")
        self.search.textChanged.connect(self._refresh_data)
        v.addWidget(self.search)
        self.data_list = QListWidget(); self.data_list.setLayoutDirection(Qt.RightToLeft)
        v.addWidget(self.data_list, 1)
        return w

    def _export(self):
        w, v = self._page("Export Center")
        # Default: ONLY new pages that were never exported, so an
        # export never repeats the old data. "Sab data" is opt-in.
        self.export_status = QLabel()
        self.export_status.setWordWrap(True)
        self.export_status.setStyleSheet(
            f"background:white;border:1px solid {GOLD};border-radius:8px;"
            "padding:10px;font-size:16px;font-weight:bold;"
            f"color:{NAVY};")
        v.addWidget(self.export_status)
        self.export_all = QCheckBox(
            "Sab data export karein (purane + naye sab) — Export ALL data")
        self.export_all.setChecked(False)
        self.export_all.toggled.connect(lambda _checked: self._refresh())
        v.addWidget(self.export_all)
        hint = QLabel(
            "Default mein SIRF naye pages export hote hain jo pehle kabhi "
            "export nahi hue — purana data dobara nahi aata. Export ke "
            "baad woh pages 'export shuda' mark ho jate hain. Agar purani "
            "export (INFO) file ke pages bhi naye ginay ja rahe hon, to "
            "pehle Website Scanner par 'Purani export file se resume "
            "seekhein (Import)' se woh file import karein.")
        hint.setWordWrap(True); v.addWidget(hint)
        v.addWidget(QLabel("Choose a format:"))
        for fmt in ["TXT", "DOCX", "JSON", "CSV", "HTML", "XML"]:
            b = QPushButton(f"Export {fmt}")
            b.clicked.connect(lambda _=False, f=fmt: self._do_export(f))
            v.addWidget(b)
        v.addStretch(1)
        return w

    def _history(self):
        w, v = self._page("Extraction History")
        self.history_list = QListWidget(); v.addWidget(self.history_list, 1)
        return w

    def _about(self):
        w, v = self._page("About")
        t = QLabel("MEEM ONLINE ACADEMY\n\nUrdu Unicode Extractor\n"
                   "Extract. Preserve. Export.\nLearn • Create • Innovate\n\n"
                   "A professional utility for collecting, organizing and exporting "
                   f"authorized Urdu Unicode content.\n\nVersion {core.VERSION}\n"
                   "A Product by MEEM ONLINE ACADEMY")
        t.setStyleSheet("font-size:16px;"); v.addWidget(t); v.addStretch(1)
        return w

    # ---------- actions ----------
    def _nav(self, row):
        self.stack.setCurrentIndex(row)
        self._refresh()

    def _refresh(self):
        s = self.store.stats()
        self.stats_label.setText(
            f"Pages scanned: {s['pages']}\nUrdu paragraphs: {s['paragraphs']}\n"
            f"Urdu words: {s['words']}\nOCR/PDF documents: {s['ocr']}\nJobs: {s['jobs']}\n"
            f"Known pages (pehle se maujood): {s['known']}\n"
            f"Export baqi naye pages: {s['unexported']}\n"
            f"Frontier baqi (resume queue): {s['frontier']}")
        if hasattr(self, "resume_status"):
            self.resume_status.setText(
                f"Resume status — Known pages (pehle se maujood): {s['known']}  •  "
                f"Export baqi naye pages: {s['unexported']}  •  "
                f"Frontier baqi (queue mein waiting): {s['frontier']}")
        if hasattr(self, "export_status"):
            if getattr(self, "export_all", None) is not None \
                    and self.export_all.isChecked():
                self.export_status.setText(
                    f"Sab data export hoga: kul {s['pages']} pages "
                    f"(purane + naye). Naye pages: {s['unexported']}")
            else:
                self.export_status.setText(
                    f"Naye pages (abhi export nahi hue): {s['unexported']}  •  "
                    f"Kul pages: {s['pages']}")
        self._refresh_data()
        self.history_list.clear()
        for row in self.store.conn.execute(
                "SELECT kind,target,pages,failed,finished_at FROM jobs ORDER BY id DESC"):
            self.history_list.addItem(f"{row[4]}  {row[0]}  {row[1]}  pages={row[2]} failed={row[3]}")

    def _refresh_data(self):
        if not hasattr(self, "data_list"):
            return
        # Rebuilding a list of tens of thousands of paragraphs on
        # every extracted page froze the window (v1.0.5 bug). Only
        # fill it when its page is visible, and cap the rows.
        if hasattr(self, "stack") and self.stack.currentIndex() != 3:
            return
        q = self.search.text().strip() if hasattr(self, "search") else ""
        self.data_list.setUpdatesEnabled(False)
        self.data_list.clear()
        shown = 0
        for p in self.pages:
            for para in p.paragraphs:
                if q and q not in para and q not in p.url:
                    continue
                self.data_list.addItem(para); shown += 1
                if shown >= 1000:
                    break
            if shown >= 1000:
                break
        if shown >= 1000:
            self.data_list.addItem("… (pehle 1000 paragraphs dikhaye gaye hain; Search se talaash karein)")
        self.data_list.setUpdatesEnabled(True)

    def _start(self):
        if self._running:
            self.log.appendPlainText("Pehle wala kaam abhi chal raha hai — Pause/Cancel karein ya khatam hone dein.")
            return
        url = self.url.text().strip()
        if not url:
            QMessageBox.warning(self, "URL", "Enter a website URL first."); return
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
            self.url.setText(url)
        resume = self.resume.isChecked()
        known = self.store.known_pages() if resume else {}
        frontier = self.store.load_frontier(url) if resume else []
        try:
            self.crawler = core.Crawler(
                url, max_pages=self.max_pages.value(), max_depth=self.max_depth.value(),
                same_domain=self.same_domain.isChecked(), urdu_only=self.urdu_only.isChecked(),
                known=known, url_filter=self.url_filter.text(),
                initial_queue=frontier,
                on_checkpoint=lambda entries, u=url:
                    self.sig.checkpoint.emit(entries, u),
                on_page=lambda p: self.sig.page.emit(p),
                on_log=lambda m: self.sig.log.emit(m))
        except ValueError as e:
            QMessageBox.warning(self, "Invalid URL", str(e)); return
        self.log.appendPlainText(f"Starting: {url}")
        if resume:
            self.log.appendPlainText(
                f"Resume ON: {len(known)} known pages skip honge, "
                f"saved queue se {len(frontier)} pages waiting hain — "
                "jahan chhora wahin se aage.")
        else:
            self.log.appendPlainText(
                "Resume OFF: nayi series se shuru hoga, sab pages dobara aayenge.")
        self._running = True
        self.start_btn.setEnabled(False); self.start_btn.setText("Chal raha hai…")
        def work():
            try:
                pages = self.crawler.run()
                # DB sirf main thread se chhooein (worker se sqlite
                # istemal window hang/corrupt kar sakta tha).
                self._pending_job = (url, len(pages), self.crawler.failed)
                msg = (f"Finished: {len(pages)} new pages, "
                       f"{self.crawler.skipped} already done (skipped), "
                       f"{self.crawler.failed} failed.")
            except Exception as e:
                msg = f"Error: kaam ruk gaya — {e}"
            self.sig.done.emit(msg)
        threading.Thread(target=work, daemon=True).start()

    def _pause(self):
        if self.crawler: self.crawler.paused = True; self.log.appendPlainText("Paused.")

    def _resume(self):
        if self.crawler: self.crawler.paused = False; self.log.appendPlainText("Resumed.")

    def _cancel(self):
        if self.crawler: self.crawler.cancelled = True; self.log.appendPlainText("Cancelling…")

    def _on_page(self, page):
        if page.url not in {p.url for p in self.pages}:
            self.pages.append(page)
        self.store.save_page(page)
        if not self._refresh_timer.isActive():
            self._refresh_timer.start(1500)

    def _on_done(self, msg):
        self._running = False
        job = getattr(self, "_pending_job", None); self._pending_job = None
        if job:
            self.store.log_job("website", job[0], job[1], job[2])
        self.start_btn.setEnabled(True); self.start_btn.setText("Start")
        self.log.appendPlainText(msg)
        self._refresh()

    def _ocr_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select document", "", "Documents (*.pdf *.jpg *.jpeg *.png *.tif *.tiff)")
        if not path:
            return
        try:
            page = core.extract_document(path)
        except Exception as e:
            QMessageBox.warning(self, "OCR Studio", str(e)); return
        self.pages.append(page); self.store.save_page(page)
        self.store.log_job(page.source_type, path, 1, 0)
        self.ocr_out.setPlainText("\n\n".join(page.paragraphs))
        self._refresh()

    def _import_export(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Purani export file chunein (JSON)", "",
            "JSON export (*.json)")
        if not path:
            return
        try:
            result = self.store.import_export_json(path)
        except Exception as e:
            QMessageBox.warning(
                self, "Import",
                f"Yeh file import nahi ho saki:\n{e}\n\n"
                "Sirf is tool ki purani JSON export file chunein.")
            return
        self.pages = self.store.all_pages()
        self._refresh()
        msg = (f"Import mukammal: file mein kul {result['total']} pages thay.\n"
               f"Naye seed hue (known + exported): {result['imported']}\n"
               f"Pehle se maujood, exported mark hue: "
               f"{result['marked_exported']}\n"
               f"Skip hue: {result['skipped']}\n\n"
               "Ab ye pages dobara extract/export nahi honge — "
               "jahan chhora wahin se aage.")
        self.log.appendPlainText(msg.replace("\n", " "))
        QMessageBox.information(self, "Import — Resume seekh liya", msg)

    def _do_export(self, fmt):
        export_all = self.export_all.isChecked()
        pages = self.store.all_pages() if export_all \
            else self.store.unexported_pages()
        if not pages:
            if export_all:
                QMessageBox.information(
                    self, "Export", "Abhi koi extracted data nahi hai.")
            else:
                QMessageBox.information(
                    self, "Export — koi naya page nahi",
                    "Koi naya page nahi hai — sab pages pehle hi export "
                    "ho chuke hain, is liye purana data dobara export "
                    "nahi kiya gaya.\n\nAgar sab data dobara chahiye to "
                    "'Sab data export karein' tick karein.")
            return
        kind = "sab" if export_all else "naye"
        dest, _ = QFileDialog.getSaveFileName(
            self, f"Export {fmt} — {len(pages)} {kind} pages",
            f"urdu-extract-{kind}-{len(pages)}-pages.{fmt.lower()}",
            f"{fmt} (*.{fmt.lower()})")
        if not dest:
            return
        try:
            core.export_pages(pages, fmt, dest)
            # Only after a successful export: these pages will not
            # appear in the next 'new pages only' export.
            self.store.mark_exported([p.url for p in pages])
            self.store.log_export(fmt, dest)
            self.pages = self.store.all_pages()
            self._refresh()
            QMessageBox.information(
                self, "Export",
                f"Saved: {len(pages)} {kind} pages\n{dest}\n\n"
                "Ye pages ab 'export shuda' mark ho gaye hain — agli "
                "export mein sirf is ke baad ke naye pages aayenge.")
        except Exception as e:
            QMessageBox.warning(self, "Export failed", str(e))

    def closeEvent(self, event):
        if self.crawler:
            self.crawler.cancelled = True
            self.crawler.paused = False
        event.accept()

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Urdu Unicode Extractor")
    app.setOrganizationName("MEEM ONLINE ACADEMY")
    win = Main(); win.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
