"""external_hosts.py [SITE]: fails (exit 1) if any page, stylesheet or script makes the browser load anything from a
host other than this site, except GoatCounter's counter script (https://gc.zgo.at/count.js).

What counts as a load is what the browser fetches by itself: src= on script, img, iframe, source, video, audio,
embed and input; link rel stylesheet, preconnect, dns-prefetch, preload, prefetch, modulepreload, icon and manifest;
url(...) and @import in CSS; fetch(...) and new URL(...) with an absolute address in scripts. A link a reader
follows (a href) is not a load and is not counted. Prints each load to another host with its file and line.
Uses only the standard library; reads files, sends nothing."""
import re
import sys
from pathlib import Path

SITE = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
ALLOWED = {"https://gc.zgo.at/count.js"}
ABS = r"(?:https?:)?//[^\s\"'<>)]+"
LINK_RELS = {"stylesheet", "preconnect", "dns-prefetch", "preload", "prefetch", "modulepreload", "icon", "manifest",
             "apple-touch-icon", "shortcut"}
SRC = re.compile(r"<(script|img|iframe|source|video|audio|embed|input|track)\b[^>]*?\s(?:src|srcset|poster)\s*=\s*[\"']?(" + ABS + ")", re.I)
LINK = re.compile(r"<link\b[^>]*>", re.I)
CSSURL = re.compile(r"(?:url\(\s*[\"']?|@import\s+[\"'])(" + ABS + ")", re.I)
JS = re.compile(r"(?:fetch|new\s+URL|importScripts|import)\s*\(\s*[\"'`](" + ABS + ")", re.I)
STYLE = re.compile(r"<style\b[^>]*>(.*?)</style>", re.I | re.S)
SCRIPT = re.compile(r"<script\b[^>]*>(.*?)</script>", re.I | re.S)


def line(text, pos):
    return text.count("\n", 0, pos) + 1


def check(path, text):
    bad = []
    suffix = path.suffix.lower()
    if suffix in (".html", ".htm"):
        for m in SRC.finditer(text):
            bad.append((line(text, m.start()), m.group(2)))
        for m in LINK.finditer(text):
            tag = m.group(0)
            rel = re.search(r"\srel\s*=\s*[\"']?([^\"'>]+)", tag, re.I)
            href = re.search(r"\shref\s*=\s*[\"']?(" + ABS + ")", tag, re.I)
            if rel and href and set(rel.group(1).lower().split()) & LINK_RELS:
                bad.append((line(text, m.start()), href.group(1)))
        for m in STYLE.finditer(text):
            for u in CSSURL.finditer(m.group(1)):
                bad.append((line(text, m.start(1) + u.start()), u.group(1)))
        for m in SCRIPT.finditer(text):
            for u in JS.finditer(m.group(1)):
                bad.append((line(text, m.start(1) + u.start()), u.group(1)))
    elif suffix == ".css":
        bad += [(line(text, u.start()), u.group(1)) for u in CSSURL.finditer(text)]
    elif suffix in (".js", ".mjs"):
        bad += [(line(text, u.start()), u.group(1)) for u in JS.finditer(text)]
    return [(n, u) for n, u in bad if u not in ALLOWED]


def main():
    found = []
    for p in sorted(SITE.rglob("*")):
        if not p.is_file() or ".git" in p.parts or p.suffix.lower() not in (".html", ".htm", ".css", ".js", ".mjs"):
            continue
        for n, u in check(p, p.read_text(encoding="utf-8", errors="replace")):
            found.append(f"{p.relative_to(SITE)}:{n}: {u}")
    for f in found:
        print(f)
    print(f"loads from another host (GoatCounter's https://gc.zgo.at/count.js allowed): {len(found)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
