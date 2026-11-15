"""onetrace 0.9's held pages: run it as `python3 checks/test_release.py`.

- Every {{key}} mark on a page names a value in assets/release-09.json, the one place that sets them at release
  (checks/set_release.py writes them).
- No page says onetrace 0.9 is released: the status is a mark until release.
- No page links to a PyPI version that is not released: a link to pypi.org/project/<name>/<version>/ for any of
  UNRELEASED's versions fails.
"""
import json
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
MARK = re.compile(r"\{\{([a-z0-9-]+)\}\}")
#: The versions not on PyPI when these pages were drafted: onetrace 0.9 and its packages, and console 0.8.0.
UNRELEASED = {"onetrace": ("0.9",), "onetrace-auto": ("0.9",), "onetrace-verify": ("0.9",),
              "onetrace-console": ("0.8.0", "0.9")}
PYPI = re.compile(r'href="https?://pypi\.org/project/([A-Za-z0-9_.-]+)/([0-9][^/"]*)/?"', re.I)


def pages():
    return sorted(p for p in SITE.rglob("*.html") if ".git" not in p.parts)


class TheReleaseMarks(unittest.TestCase):
    def test_every_mark_names_a_value_set_in_one_place(self):
        keys = set(json.loads((SITE / "assets" / "release-09.json").read_text(encoding="utf-8")))
        unknown = sorted({f"{p.relative_to(SITE)}: {k}" for p in pages() for k in MARK.findall(p.read_text(encoding="utf-8"))
                          if k not in keys})
        self.assertEqual(unknown, [])

    def test_no_page_says_0_9_is_released(self):
        said = []
        for p in pages():
            text = re.sub(r"<[^>]+>", " ", p.read_text(encoding="utf-8"))
            for m in re.finditer(r"0\.9\S*\s+(?:is|was|has been)\s+released", text, re.I):
                said.append(f"{p.relative_to(SITE)}: {m.group(0)}")
        self.assertEqual(said, [])

    def test_no_link_to_an_unreleased_pypi_version(self):
        bad = []
        for p in pages():
            for name, version in PYPI.findall(p.read_text(encoding="utf-8")):
                if any(version == v or version.startswith(v + ".") for v in UNRELEASED.get(name.lower(), ())):
                    bad.append(f"{p.relative_to(SITE)}: {name} {version}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
