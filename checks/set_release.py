"""set_release.py [--check]: writes the release values from assets/release-091.json, the one place that sets them, into
every {{key}} mark of every page. With --check it writes nothing, lists every mark and every value, and exits 1 while
any value in the file is unset, or a page names a mark the file doesn't: nothing goes out with an empty mark."""
import json, re, sys
from pathlib import Path
SITE = Path(__file__).resolve().parent.parent
VALUES = SITE / "assets" / "release-091.json"
MARK = re.compile(r"\{\{([a-z0-9-]+)\}\}")


def load(path=VALUES):
    return {k: v for k, v in json.loads(Path(path).read_text(encoding="utf-8")).items() if not k.startswith("_")}


def pages(site=SITE):
    return sorted(p for p in Path(site).rglob("*.html") if ".git" not in p.parts)


def problems(values, used):
    """What refuses: marks no value names, and every value still unset, whether a page uses it yet or not."""
    return sorted(set(used) - set(values)), sorted(k for k, v in values.items() if v in (None, ""))


def main(argv, site=SITE, path=VALUES):
    values, used = load(path), {}
    for p in pages(site):
        for k in MARK.findall(p.read_text(encoding="utf-8")):
            used.setdefault(k, set()).add(str(p.relative_to(site)))
    for k in sorted(set(used) | set(values)):
        where = ", ".join(sorted(used.get(k, ()))) or "no page yet"
        print(f"{k}: {values.get(k)!r} on {len(used.get(k, ()))} pages: {where}")
    unknown, unset = problems(values, used)
    if unknown or unset:
        print(f"unknown marks: {unknown}; unset values: {unset}")
        return 1
    if "--check" in argv:
        return 0
    for p in pages(site):
        s = p.read_text(encoding="utf-8")
        t = MARK.sub(lambda m: values[m.group(1)], s)
        if t != s:
            p.write_text(t, encoding="utf-8"); print(f"set: {p.relative_to(site)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
