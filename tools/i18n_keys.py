"""
Check the frontend translations.

    python tools/i18n_keys.py frontend            # exit 1 if a check fails
    python tools/i18n_keys.py frontend --dump     # prints "key<TAB>English text" for every used key

Checks (fail):
  1. every key the UI uses has English text;
  2. every string of the simplified app (js/translations-simple.js) exists in all 9 languages with the same
     {placeholders}.
Reported only (older strings from before the simplified app; not all were ever translated):
  3. used keys that some languages still lack.

Keys come from data-i18n / data-i18n-placeholder / data-i18n-label attributes in index.html and from
t('key', 'English') calls and the BASIS/SAFETY/HELP/GUIDE/WATER_NAMES tables in the JS. Translations are
read by evaluating the modules with Node (needs `node` on PATH).
"""
import json
import re
import subprocess
import sys
from pathlib import Path

LANGS = ["en", "hi", "mr", "te", "ta", "kn", "bn", "gu", "pa"]
# t('key', 'text' ...)  /  ['key', 'text' ...]  (lookup tables: BASIS, SAFETY, HELP, GUIDE, WATER_NAMES)
JS_CALL = re.compile(r"""\bt\(\s*'([A-Za-z0-9_]+)'\s*,\s*'((?:[^'\\]|\\.)*)'""")
JS_PAIR = re.compile(r"""'([a-z][A-Za-z0-9_]*)'\s*,\s*'((?:[^'\\]|\\.)*)'""")
HTML_ATTR = re.compile(r'data-i18n(?:-placeholder|-label)?="([A-Za-z0-9_]+)"[^>]*>([^<]*)')
TABLE_FILES = {"app.js": ("HELP", "GUIDE"), "ui.js": ("BASIS", "SAFETY"), "pages/crops.js": ("WATER_NAMES",)}
# Keys passed through variables (the "More" menu in app.js) - listed here so the check covers them too.
DYNAMIC = {"moreTools": "Other tools", "moreServices": "Farmer services", "moreAccount": "Account",
           "recentResults": "Recent results", "logInOrRegister": "Log in or register", "profitTool": "Yield and profit",
           "changeMode": "Change how I use AgriVerse", "myRecords": "My records", "myPlantChecks": "My plant checks",
           "weatherPlaceHint": "e.g. Nashik"}


def used_keys(front: Path) -> dict:
    keys = {}
    html = (front / "index.html").read_text(encoding="utf-8")
    for k, text in HTML_ATTR.findall(html):
        keys.setdefault(k, text.strip())
    for js in (front / "js").rglob("*.js"):
        if js.name == "translations.js":
            continue
        src = js.read_text(encoding="utf-8")
        for k, text in JS_CALL.findall(src):
            keys.setdefault(k, text.replace("\\'", "'"))
        rel = js.relative_to(front / "js").as_posix()
        for table in TABLE_FILES.get(rel, ()):
            m = re.search(rf"const {table} = [\[{{](.*?)[\]}}];", src, re.S)
            if m:
                for k, text in JS_PAIR.findall(m.group(1)):
                    keys.setdefault(k, text.replace("\\'", "'"))
    for k, v in DYNAMIC.items():
        if not keys.get(k):
            keys[k] = v
    return keys


def translations(front: Path) -> dict:
    url = (front / "js" / "translations.js").resolve().as_uri()
    code = f"import('{url}').then(m => process.stdout.write(JSON.stringify(m.TRANSLATIONS)))"
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def simple_strings(front: Path) -> dict:
    url = (front / "js" / "translations-simple.js").resolve().as_uri()
    code = f"import('{url}').then(m => process.stdout.write(JSON.stringify(m.SIMPLE)))"
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def main(argv) -> int:
    front = Path(argv[1])
    keys = used_keys(front)
    if "--dump" in argv:
        for k, v in sorted(keys.items()):
            print(f"{k}	{v}")
        return 0
    tr = translations(front)
    simple = simple_strings(front)
    failed = False
    no_en = sorted(k for k in keys if k not in tr["en"])
    print(f"1. used keys without English text: {len(no_en)}" + (f" - {', '.join(no_en)}" if no_en else ""))
    failed |= bool(no_en)
    ph = re.compile(r"\{\w+\}")
    for lang in LANGS:
        miss = sorted(k for k in simple["en"] if k not in simple.get(lang, {}))
        bad = sorted(k for k in simple["en"] if k in simple.get(lang, {}) and set(ph.findall(simple[lang][k])) != set(ph.findall(simple["en"][k])))
        print(f"2. {lang}: {len(simple['en']) - len(miss)}/{len(simple['en'])} simplified-app strings" +
              (f" - missing: {', '.join(miss)}" if miss else "") + (f" - placeholder mismatch: {', '.join(bad)}" if bad else ""))
        failed |= bool(miss or bad)
    for lang in LANGS:
        legacy = sorted(k for k in keys if k not in tr.get(lang, {}))
        if legacy:
            print(f"3. (info) {lang}: {len(legacy)} older keys fall back to English - {', '.join(legacy)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
