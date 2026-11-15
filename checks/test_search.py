"""The site's search hygiene, read from the site's own files (no network calls).

Run it as `python3 checks/test_search.py`, from anywhere.

- Every page has exactly one `<link rel="canonical">`, its own absolute https://oneproof.dev/ address, in the form
  the site serves: `/` for the home page, a folder's `index.html` as the folder with its trailing slash, any other
  page by its `.html` name.
- The sitemap lists only canonical addresses: each answers 200 from the site served on loopback, none redirects, and
  every page without `noindex` is listed, once.
- No internal link points to a missing page: every `href` and `src` on every page, relative or absolute on
  oneproof.dev, resolves to a file in the site as GitHub Pages serves it (a folder's `index.html`; `/name` for
  `name.html`). Fragments are not checked, only the page they are on.
- The pages kept out of search carry `noindex`, and only they: NOT_INDEXED names each with its reason. Every
  documentation page (`onetrace/`) stays indexable.
- `robots.txt` lets every page be crawled, the noindex pages included (a crawler sees noindex only on a page it may
  fetch), and names the sitemap by its absolute address.
- No old address is lost: every `.html` path in the repository's history, on every ref, is a page today or a
  redirect stub to its new page. GitHub Pages, which serves the site, has no server redirects: a stub is an HTML page
  with `<meta http-equiv="refresh" content="0; url=...">`, a canonical link to the new page, and noindex. Skipped,
  saying so, where the tree is not a git checkout.
"""
import functools
import subprocess
import http.client
import http.server
import re
import socketserver
import threading
import unittest
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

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


LINK = re.compile(r"""\s(?:href|src)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
SKIP = ("mailto:", "tel:", "javascript:", "data:", "#")


def served(path: str) -> bool:
    """Whether GitHub Pages serves `path` (a URL path) from the site's files."""
    rel = unquote(path).lstrip("/")
    f = SITE / rel
    if rel == "" or path.endswith("/"):
        return (f / "index.html").is_file()
    return f.is_file() or (f / "index.html").is_file() or (SITE / (rel + ".html")).is_file()


class TheInternalLinks(unittest.TestCase):
    def test_no_internal_link_points_to_a_missing_page(self):
        missing = []
        for p in pages():
            body = re.sub(r"<script\b[^>]*>.*?</script>|<!--.*?-->", "", text(p), flags=re.S | re.I)
            for m in LINK.finditer(body):
                href = (m.group(1) if m.group(1) is not None else m.group(2)).strip()
                if not href or href.startswith(SKIP):
                    continue
                url = urljoin(address(p), href)
                parts = urlsplit(url)
                if parts.scheme not in ("http", "https") or parts.netloc != "oneproof.dev":
                    continue
                if not served(parts.path):
                    missing.append(f"{p}: {href}")
        self.assertEqual(missing, [], f"{len(missing)} links:\n" + "\n".join(missing))


#: The pages kept out of search, each with its reason: drafts, test pages, generated pages and old redirect stubs.
NOT_INDEXED = {
    "oneground/lab/index.html": "a stub while the lab is updated, as the page says",
    "building/oneground-interface.html": "a draft: a design study, marked on the page as not a shipped product",
    "building/oneground-workspace.html": "a draft: a design study, marked on the page as not a shipped product",
}


class TheNoindexPages(unittest.TestCase):
    def test_the_pages_kept_out_carry_noindex_and_only_they(self):
        carrying = sorted(p for p in pages() if not indexed(p))
        self.assertEqual(carrying, sorted(NOT_INDEXED))

    def test_every_documentation_page_stays_indexable(self):
        docs = [p for p in pages() if p.startswith("onetrace/")]
        self.assertGreater(len(docs), 20)
        self.assertEqual([p for p in docs if not indexed(p)], [])


class TheRobotsFile(unittest.TestCase):
    def test_it_lets_every_page_be_crawled_and_names_the_sitemap(self):
        lines = (SITE / "robots.txt").read_text(encoding="utf-8").splitlines()
        rp = RobotFileParser()
        rp.parse(lines)
        for agent in ("*", "Googlebot", "Bingbot"):
            with self.subTest(agent):
                self.assertEqual([p for p in pages() if not rp.can_fetch(agent, address(p))], [])
        self.assertEqual(rp.site_maps(), [ORIGIN + "sitemap.xml"])


REFRESH = re.compile(r'<meta\s+http-equiv="refresh"\s+content="0;\s*url=([^"]+)"', re.I)


class TheOldAddresses(unittest.TestCase):
    def test_every_page_the_history_held_is_a_page_or_a_redirect_stub(self):
        try:
            out = subprocess.run(["git", "-C", str(SITE), "log", "--all", "--name-only", "--format=", "--", "*.html"],
                                 capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout: the history is read with git log")
        ever = sorted({line.strip() for line in out.splitlines() if line.strip()})
        self.assertGreater(len(ever), 50)
        lost = []
        for p in ever:
            f = SITE / p
            if not f.is_file():
                lost.append(f"{p}: gone, no stub")
                continue
            s = f.read_text(encoding="utf-8")
            target = REFRESH.search(s)
            if target and not (indexed(p) is False and CANONICAL.findall(s) == [urljoin(address(p), target.group(1))]):
                lost.append(f"{p}: a refresh without noindex or a canonical link to its target")
        self.assertEqual(lost, [])


if __name__ == "__main__":
    unittest.main()
