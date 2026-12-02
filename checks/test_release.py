"""The site for onetrace 0.10.0 and onetrace-console 1.0.1: run it as `python3 checks/test_release.py`.

- Every {{key}} mark on a page names a value in assets/release-091.json, the one place that sets them
  (checks/set_release.py writes them), and none is left on a page: they are written.
- set_release.py --check refuses while any value in the file is unset, whether a page uses it yet or not.
- No page links to the onetrace repository on GitHub, or to anything under it: it is private. Public links go to PyPI
  and to onetrace-issues. (onetrace-issues, onetrace-console and the other repositories are other addresses.)
- No page links to a PyPI version that is not on PyPI: RELEASED lists each project's versions as PyPI's JSON gave them
  when this pack was made. A link to a project's page, with no version, always passes.
"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SITE / "checks"))
import set_release  # noqa: E402

MARK = re.compile(r"\{\{([a-z0-9-]+)\}\}")
#: Each project's releases on PyPI, from https://pypi.org/pypi/<project>/json on 2026-11-28 at 02:10Z, with onedoor 0.13.0 and
#: onetrace-console 1.0.1 as PyPI gave them on their release days; yanked ones left out. A link to any other version of these, or to a version of another project, fails.
RELEASED = {
    "onetrace": ("0.1.1", "0.1.2", "0.2.0", "0.2.1", "0.2.2", "0.3.0", "0.3.1", "0.4.0", "0.5.0", "0.6.0", "0.6.1",
                "0.7.0", "0.7.1", "0.8.0", "0.8.1", "0.9.0", "0.9.1", "0.10.0"),
    "onetrace-verify": ("0.1.1", "0.1.2", "0.2.0", "0.2.1", "0.3.0", "0.4.0", "0.5.0", "0.6.0", "0.6.1", "0.7.0",
                       "0.7.1", "0.8.0", "0.8.1", "0.9.0", "0.9.1", "0.10.0"),
    "onetrace-auto": ("0.7.0", "0.7.1", "0.8.0", "0.8.1", "0.9.0", "0.9.1", "0.10.0"),
    "onetrace-console": ("0.1.0", "0.1.1", "0.2.0", "0.2.1", "0.3.0", "0.3.1", "0.3.2", "0.4.0", "0.5.0", "0.5.1",
                        "0.6.0", "0.6.1", "0.7.0", "0.8.0", "0.9.0", "0.9.1", "1.0.0", "1.0.1"),
    "onetrace-explain": ("0.1.0", "0.1.1", "0.2.0", "0.3.0", "0.3.1", "0.3.2", "0.3.3"),
    "onedoor": ("0.3.1", "0.3.2", "0.3.3", "0.3.4", "0.3.5", "0.3.6", "0.4.0", "0.4.1", "0.5.0", "0.6.0", "0.6.1",
               "0.6.2", "0.7.0", "0.8.0", "0.8.1", "0.9.0", "0.10.0", "0.10.1", "0.10.2", "0.10.3", "0.11.0",
               "0.11.1", "0.11.2", "0.12.0", "0.12.1", "0.13.0"),
    "oneground": ("0.1.0rc1",),
}
#: A link to the onetrace repository, or anything under it: github.com/<owner>/onetrace, then the end, /, #, ? or a quote.
PRIVATE = re.compile(r'https?://(?:www\.)?github\.com/shamiksaharcciit-oss/onetrace(?=$|[/#?"\'\s<>])', re.I)
PYPI = re.compile(r'href="https?://pypi\.org/project/([A-Za-z0-9_.-]+)/([0-9][^/"]*)/?"', re.I)


def pages():
    return sorted(p for p in SITE.rglob("*.html") if ".git" not in p.parts)


def not_released(name, version):
    return version not in RELEASED.get(name.lower(), ())


class TheReleaseMarks(unittest.TestCase):
    def test_every_mark_names_a_value_set_in_one_place(self):
        keys = set(set_release.load())
        unknown = sorted({f"{p.relative_to(SITE)}: {k}" for p in pages() for k in MARK.findall(p.read_text(encoding="utf-8"))
                          if k not in keys})
        self.assertEqual(unknown, [])

    def test_no_mark_is_left_on_a_page(self):
        left = sorted(f"{p.relative_to(SITE)}: {k}" for p in pages() for k in MARK.findall(p.read_text(encoding="utf-8")))
        self.assertEqual(left, [], "checks/set_release.py writes every mark from assets/release-091.json")

    def test_the_check_refuses_while_any_value_is_unset(self):
        with tempfile.TemporaryDirectory() as tmp:
            site, values = Path(tmp), Path(tmp) / "values.json"
            (site / "page.html").write_text("<p>{{a}}</p>", encoding="utf-8")
            for given, code in (({"a": "1", "b": ""}, 1), ({"a": "", "b": "2"}, 1), ({"b": "2"}, 1),
                                ({"a": "1", "b": "2"}, 0)):
                with self.subTest(given=given):
                    values.write_text(json.dumps(given), encoding="utf-8")
                    self.assertEqual(set_release.main(["--check"], site=site, path=values), code)
            self.assertEqual((site / "page.html").read_text(encoding="utf-8"), "<p>{{a}}</p>", "--check writes nothing")


class TheLinks(unittest.TestCase):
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

    def test_the_pypi_rule_passes_released_versions_and_refuses_others(self):
        for name, version in (("onetrace", "0.10.0"), ("onetrace-auto", "0.10.0"), ("onetrace-console", "0.9.1"),
                              ("onetrace-console", "1.0.0"), ("onetrace-console", "1.0.1"), ("onetrace-explain", "0.3.3")):
            self.assertEqual(PYPI.findall(f'href="https://pypi.org/project/{name}/{version}/"'), [(name, version)])
            self.assertFalse(not_released(name, version), (name, version))
        for name, version in (("onetrace", "0.11.0"), ("onetrace-console", "1.0.2"), ("onetrace-console", "1.0"),
                              ("onetrace-explain", "0.3.4"), ("another-project", "1.0.0")):
            self.assertTrue(not_released(name, version), (name, version))
        self.assertEqual(PYPI.findall('href="https://pypi.org/project/onetrace-console/"'), [])

    def test_no_link_to_a_version_not_on_pypi(self):
        bad = [f"{p.relative_to(SITE)}: {name} {version}" for p in pages()
               for name, version in PYPI.findall(p.read_text(encoding="utf-8")) if not_released(name, version)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
