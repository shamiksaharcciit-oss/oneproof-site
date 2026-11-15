"""The site's search hygiene, read from the site's own files (no network calls).

Run it as `python3 checks/test_search.py`, from anywhere.

- Every page has exactly one `<link rel="canonical">`, its own absolute https://oneproof.dev/ address, in the form
  the site serves: `/` for the home page, a folder's `index.html` as the folder with its trailing slash, any other
  page by its `.html` name.
- The sitemap lists only canonical addresses: each answers 200 from the site served on loopback, none redirects, and
  every page without `noindex` is listed, once.
"""
import functools
import http.client
import http.server
import re
import socketserver
import threading
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
ORIGIN = "https://oneproof.dev/"
CANONICAL = re.compile(r'<link\s+rel="canonical"\s+href="([^"]*)"\s*/?>', re.I)
NOINDEX = re.compile(r'<meta\s+name="robots"\s+content="[^"]*\bnoindex\b[^"]*"', re.I)


def pages() -> list:
    return sorted(str(p.relative_to(SITE)) for p in SITE.rglob("*.html") if ".git" not in p.parts)


def address(page: str) -> str:
    """The address the site serves `page` at."""
    if page == "index.html":
        return ORIGIN
    if page.endswith("/index.html"):
        return ORIGIN + page[: -len("index.html")]
    return ORIGIN + page


def text(page: str) -> str:
    return (SITE / page).read_text(encoding="utf-8")


class TheCanonicalLinks(unittest.TestCase):
    def test_every_page_has_one_canonical_link_to_its_own_address(self):
        wrong = []
        for p in pages():
            found = CANONICAL.findall(text(p))
            if found != [address(p)]:
                wrong.append(f"{p}: {found or 'none'}, not [{address(p)}]")
        self.assertEqual(wrong, [], f"{len(wrong)} pages:\n" + "\n".join(wrong))


def indexed(page: str) -> bool:
    return not NOINDEX.search(text(page))


def sitemap() -> list:
    return re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", (SITE / "sitemap.xml").read_text(encoding="utf-8"))


class TheSitemap(unittest.TestCase):
    def test_it_lists_every_indexed_page_s_address_once_and_nothing_else(self):
        want = sorted(address(p) for p in pages() if indexed(p))
        listed = sitemap()
        self.assertEqual(sorted(set(listed)), sorted(listed), "an address listed twice")
        self.assertEqual(sorted(set(listed) - set(want)), [], "listed, and not an indexed page's address")
        self.assertEqual(sorted(set(want) - set(listed)), [], "an indexed page left out")

    def test_each_listed_address_answers_200_and_none_redirects(self):
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        srv = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SITE)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        bad = []
        try:
            for loc in sitemap():
                path = "/" + loc[len(ORIGIN):] if loc.startswith(ORIGIN) else None
                if path is None:
                    bad.append(f"{loc}: not on {ORIGIN}")
                    continue
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
                c.request("GET", path)
                r = c.getresponse()
                r.read()
                c.close()
                if r.status != 200:
                    bad.append(f"{loc}: {r.status} {r.getheader('Location') or ''}".strip())
        finally:
            srv.shutdown()
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
