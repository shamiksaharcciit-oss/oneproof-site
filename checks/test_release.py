"""onetrace 0.9.0's pages: run it as `python3 checks/test_release.py`.

- Every {{key}} mark on a page names a value in assets/release-09.json, the one place that sets them
  (checks/set_release.py writes them), and none is left on a page: they are written.
- No page links to the onetrace repository on GitHub, or to anything under it: it is private. Public links go to PyPI
  and to onetrace-issues. (onetrace-issues, onetrace-console and the other repositories are other addresses.)
- No page links to a PyPI version that is not released: onetrace-console 0.9. onetrace, onetrace-verify and
  onetrace-auto 0.9.0 are released, and links to them pass.
"""
import json
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
MARK = re.compile(r"\{\{([a-z0-9-]+)\}\}")
#: The versions not on PyPI: onetrace-console 0.9. onetrace, onetrace-verify and onetrace-auto 0.9.0 are released.
UNRELEASED = {"onetrace-console": ("0.9",)}
RELEASED_090 = ("onetrace", "onetrace-verify", "onetrace-auto")
#: A link to the onetrace repository, or anything under it: github.com/<owner>/onetrace, then the end, /, #, ? or a quote.
PRIVATE = re.compile(r'https?://(?:www\.)?github\.com/shamiksaharcciit-oss/onetrace(?=$|[/#?"\'\s<>])', re.I)
PYPI = re.compile(r'href="https?://pypi\.org/project/([A-Za-z0-9_.-]+)/([0-9][^/"]*)/?"', re.I)


def pages():
    return sorted(p for p in SITE.rglob("*.html") if ".git" not in p.parts)


class TheReleaseMarks(unittest.TestCase):
    def test_every_mark_names_a_value_set_in_one_place(self):
        keys = set(json.loads((SITE / "assets" / "release-09.json").read_text(encoding="utf-8")))
        unknown = sorted({f"{p.relative_to(SITE)}: {k}" for p in pages() for k in MARK.findall(p.read_text(encoding="utf-8"))
                          if k not in keys})
        self.assertEqual(unknown, [])

    def test_no_mark_is_left_on_a_page(self):
        left = sorted(f"{p.relative_to(SITE)}: {k}" for p in pages() for k in MARK.findall(p.read_text(encoding="utf-8")))
        self.assertEqual(left, [], "checks/set_release.py writes every mark from assets/release-09.json")

    def test_no_link_to_the_private_repository(self):
        bad = [f"{p.relative_to(SITE)}: {m.group(0)}" for p in pages()
               for m in PRIVATE.finditer(p.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])

    def test_the_rule_reads_the_addresses_it_should(self):
        for url in ("https://github.com/shamiksaharcciit-oss/onetrace", "https://github.com/shamiksaharcciit-oss/onetrace/",
                    "https://github.com/shamiksaharcciit-oss/onetrace/blob/main/README.md",
                    "https://github.com/shamiksaharcciit-oss/onetrace#readme", "http://www.github.com/shamiksaharcciit-oss/onetrace"):
            self.assertTrue(PRIVATE.search(f'href="{url}"'), url)
        for url in ("https://github.com/shamiksaharcciit-oss/onetrace-issues",
                    "https://github.com/shamiksaharcciit-oss/onetrace-issues/issues/new",
                    "https://github.com/shamiksaharcciit-oss/onetrace-console"):
            self.assertFalse(PRIVATE.search(f'href="{url}"'), url)

    def test_links_to_the_0_9_0_packages_are_allowed(self):
        for name in RELEASED_090:
            link = f'href="https://pypi.org/project/{name}/0.9.0/"'
            self.assertEqual(PYPI.findall(link), [(name, "0.9.0")])
            self.assertFalse(any(name == n and v.startswith(u) for n, v in PYPI.findall(link)
                                 for u in UNRELEASED.get(name, ())))
        link = 'href="https://pypi.org/project/onetrace-console/0.9.0/"'
        self.assertTrue(any(v == u or v.startswith(u + ".") for n, v in PYPI.findall(link)
                            for u in UNRELEASED.get(n.lower(), ())), "console 0.9 is still refused")

    def test_no_link_to_an_unreleased_pypi_version(self):
        bad = []
        for p in pages():
            for name, version in PYPI.findall(p.read_text(encoding="utf-8")):
                if any(version == v or version.startswith(v + ".") for v in UNRELEASED.get(name.lower(), ())):
                    bad.append(f"{p.relative_to(SITE)}: {name} {version}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
