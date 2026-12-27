"""azure_button.py: the release guard for the site's Deploy to Azure links (Shamik, 27 Dec; proposed for checks/).
The site's current console release is the one features.html's release line names (its "Latest:" line, the link
reading onetrace-console X.Y.Z), the line features.py writes from the same release table as the page. Every Azure portal link on every page must name exactly that release's tag, as BUTTON.md line 1
does: the tag twice (the template and its form), URL-encoded, and no other tag. Exit 1 on any link naming another
version, on a link naming no tag, or when features.html names no console release; prints each link's page and tag,
never the link itself. A site with no such link passes."""
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
RELEASES = re.compile(r'<p class="releases">(.*?)</p>', re.S)
CONSOLE = re.compile(r'<a href="[^"]*">onetrace-console (\d+\.\d+\.\d+)</a>')
PORTAL = re.compile(r'href="(https://portal\.azure\.com/[^"]*)"')
TAG = re.compile(r"%2Fv(\d+\.\d+\.\d+)%2F")


def current(site: Path):
    p = site / "features.html"
    lines = RELEASES.findall(p.read_text(encoding="utf-8")) if p.exists() else []
    if len(lines) != 1:  # the one release line, read alone: a link elsewhere on the page never counts
        print(f"azure_button: features.html holds {len(lines)} release lines, not one")
        return None
    m = CONSOLE.search(lines[0])
    return m.group(1) if m else None


def main(site: Path = SITE) -> int:
    now = current(site)
    if not now:
        print("azure_button: features.html names no onetrace-console release")
        return 1
    bad = links = 0
    for p in sorted(site.rglob("*.html")):
        if ".git" in p.parts:
            continue
        rel = p.relative_to(site).as_posix()
        for href in PORTAL.findall(p.read_text(encoding="utf-8")):
            links += 1
            tags = TAG.findall(href)
            ok = len(tags) == 2 and set(tags) == {now}
            print(f"{rel}: Deploy to Azure link names {sorted(set(tags)) or 'no tag'}: {'ok' if ok else 'NOT ' + now}")
            bad += not ok
    print(f"azure_button: current release {now}; {links} links; {bad} naming another release or none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else SITE))
