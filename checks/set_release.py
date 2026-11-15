"""set_release.py [--check]: writes onetrace 0.9's release values from assets/release-09.json, the one place that sets
them, into every {{key}} mark of every page. With --check it writes nothing, lists every mark and every value still
unset, and exits 1 while any is unset: nothing goes out with an empty mark."""
import json, re, sys
from pathlib import Path
SITE = Path(__file__).resolve().parent.parent
MARK = re.compile(r"\{\{([a-z0-9-]+)\}\}")
values = {k: v for k, v in json.loads((SITE / "assets" / "release-09.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}
pages = sorted(p for p in SITE.rglob("*.html") if ".git" not in p.parts)
used = {}
for p in pages:
    for k in MARK.findall(p.read_text(encoding="utf-8")):
        used.setdefault(k, set()).add(str(p.relative_to(SITE)))
unknown = sorted(set(used) - set(values))
unset = sorted(k for k in used if values.get(k) in (None, ""))
for k in sorted(used):
    print(f"{k}: {values.get(k)!r} on {len(used[k])} pages: {', '.join(sorted(used[k]))}")
if unknown or unset:
    print(f"unknown marks: {unknown}; unset values: {unset}")
    sys.exit(1)
if "--check" in sys.argv:
    sys.exit(0)
for p in pages:
    s = p.read_text(encoding="utf-8")
    t = MARK.sub(lambda m: values[m.group(1)], s)
    if t != s:
        p.write_text(t, encoding="utf-8"); print(f"set: {p.relative_to(SITE)}")
