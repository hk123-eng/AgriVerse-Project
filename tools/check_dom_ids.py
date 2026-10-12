"""Audit helper: element IDs referenced by the app must exist.

Usage: python tools/check_dom_ids.py [frontend_dir]
Exit code 1 if any check fails.

Checks:
  1. IDs used by the JS ($('#id'), getElementById, querySelector, '#id ...' selector strings, render('#id')).
  2. IDs referenced inside the HTML: label for=, aria-labelledby / aria-controls / aria-describedby.
  3. No ID is defined twice in the HTML.
"""
import collections
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "frontend")
html = "".join(p.read_text(encoding="utf-8") for p in root.glob("*.html"))
js = "".join(p.read_text(encoding="utf-8") for p in sorted(root.rglob("*.js")))

html_id_list = re.findall(r'\bid=["\']([^"\']+)["\']', html)
html_ids = set(html_id_list)
# IDs created dynamically by JS templates also count as present
js_created = set(re.findall(r'\bid=["\']([A-Za-z][\w-]*)["\']', js)) | set(re.findall(r'\.id\s*=\s*["\']([\w-]+)["\']', js))
refs = set(re.findall(r'getElementById\(\s*["\']([\w-]+)["\']\s*\)', js))
refs |= set(re.findall(r'\$\(\s*["\']#([\w-]+)["\']\s*\)', js))
refs |= set(re.findall(r'querySelector(?:All)?\(\s*["\']#([\w-]+)["\']', js))
# any other '#some-id' string literal passed to a helper, e.g. render('#crop-results'), or the start of a
# compound selector such as $$('#page-disease [data-step]')
refs |= set(re.findall(r'["\'`]#([A-Za-z][\w-]*)(?=["\'`\s\[.:>])', js))

missing = sorted(refs - html_ids - js_created)
print(f"1. JS: referenced={len(refs)} in_html={len(html_ids)} missing={len(missing)}")
for m in missing:
    print("  ", m)

html_refs = set(re.findall(r'\bfor=["\']([\w-]+)["\']', html))
for attr in ("aria-labelledby", "aria-controls", "aria-describedby"):
    for value in re.findall(rf'\b{attr}=["\']([^"\']+)["\']', html):
        html_refs |= set(value.split())
missing_html = sorted(html_refs - html_ids - js_created)
print(f"2. HTML: referenced={len(html_refs)} missing={len(missing_html)}")
for m in missing_html:
    print("  ", m)

dupes = sorted(i for i, n in collections.Counter(html_id_list).items() if n > 1)
print(f"3. duplicate IDs in HTML: {len(dupes)}")
for d in dupes:
    print("  ", d)

sys.exit(1 if missing or missing_html or dupes else 0)
