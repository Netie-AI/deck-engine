"""PDFium has one state for the whole process: documents made at the same moment must not break each other (24 Dec 2026: "Failed to load page")."""
import io
from concurrent.futures import ThreadPoolExecutor

import pypdfium2 as pdfium

from deck_engine import pdfread


def _pdf(n: int) -> bytes:
    d = pdfium.PdfDocument.new()
    for _ in range(n):
        d.new_page(595, 842)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def test_many_threads_read_pdfs():
    blob = _pdf(6)

    def work(_):
        with pdfread.open_pdf(blob) as d:
            return len(d), [len(pdfread.render_png(d[i], width=200)) > 0 for i in range(len(d))], pdfread.fonts(d)
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(work, range(60)))
    assert all(n == 6 and all(ok) for n, ok, _ in got)


def test_the_lock_is_given_back_after_an_error():
    try:
        with pdfread.open_pdf(_pdf(1)):
            raise ValueError
    except ValueError:
        pass

    def take() -> bool:                             # taken and given back by the same thread: a lock kept here would hang every later test
        got = pdfread.LOCK.acquire(timeout=2)
        if got:
            pdfread.LOCK.release()
        return got
    with ThreadPoolExecutor(1) as ex:
        assert ex.submit(take).result()
