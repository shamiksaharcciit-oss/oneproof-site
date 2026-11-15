"""The site's search hygiene, read from the site's own files (no network calls).

Run it as `python3 checks/test_search.py`, from anywhere.

- Every page has exactly one `<link rel="canonical">`, its own absolute https://oneproof.dev/ address, in the form
  the site serves: `/` for the home page, a folder's `index.html` as the folder with its trailing slash, any other
  page by its `.html` name.
"""
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
ORIGIN = "https://oneproof.dev/"
CANONICAL = re.compile(r'<link\s+rel="canonical"\s+href="([^"]*)"\s*/?>', re.I)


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


if __name__ == "__main__":
    unittest.main()
