"""Scan project text files for emoji, variation selectors and emoji ZWJ sequences.

Usage: python tools/check_emoji.py [root]      exit code 1 if anything is found.

Indic scripts are left alone: ZWJ/ZWNJ (U+200D/U+200C) are only flagged when they join
pictographic characters, because Hindi, Marathi, Kannada etc. use them legitimately.
"""
import pathlib
import sys

ROOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
SKIP_DIRS = {".venv", "venv", "node_modules", ".git", "__pycache__", "uploads", "cache", ".pytest_cache", "vendor"}
EXTS = {".py", ".js", ".html", ".css", ".md", ".json", ".txt", ".ini", ".example", ".yml", ".yaml", ".toml"}

PICTO_RANGES = [
    (0x1F000, 0x1FAFF),  # mahjong .. symbols & pictographs extended-A (emoticons, transport, flags...)
    (0x2600, 0x27BF),    # misc symbols, dingbats
    (0x2B00, 0x2BFF),    # arrows/stars like U+2B50
    (0x2190, 0x21FF),    # arrows (often emoji-presented)
    (0x2300, 0x23FF),    # misc technical (watch, hourglass)
    (0x25A0, 0x25FF),    # geometric shapes
    (0x3030, 0x3030), (0x303D, 0x303D), (0x3297, 0x3299),
    (0x00A9, 0x00A9), (0x00AE, 0x00AE), (0x203C, 0x203C), (0x2049, 0x2049), (0x2122, 0x2122), (0x2139, 0x2139),
]
VARIATION = {0xFE0F, 0xFE0E, 0x20E3}
ZWJ = 0x200D


def is_picto(cp: int) -> bool:
    return any(a <= cp <= b for a, b in PICTO_RANGES)


def scan(text: str):
    for i, ch in enumerate(text):
        cp = ord(ch)
        if is_picto(cp) or cp in VARIATION:
            yield i, ch
        elif cp == ZWJ:
            prev = ord(text[i - 1]) if i else 0
            nxt = ord(text[i + 1]) if i + 1 < len(text) else 0
            if is_picto(prev) or is_picto(nxt) or prev in VARIATION:
                yield i, ch


def main() -> int:
    hits = 0
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in EXTS or any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name == "check_emoji.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for i, ch in scan(text):
            line = text.count("\n", 0, i) + 1
            print(f"{path}:{line}: U+{ord(ch):04X}")
            hits += 1
    print(f"{hits} emoji / pictograph / variation-selector characters found")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
