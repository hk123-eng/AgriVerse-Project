"""
Step 3 of the classical disease-model experiment: turn results.json into a single self-contained HTML report
(charts are drawn in the page from the embedded numbers, so they follow light / dark mode).

Run from backend/ after train_classical.py:   python ml_training/classical/build_report.py
Writes ml_training/results/classical/report.html
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "classical"


def main() -> int:
    data = json.loads((RESULTS / "results.json").read_text())
    html = (HERE / "report_template.html").read_text(encoding="utf-8")
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    (RESULTS / "report.html").write_text(html.replace("/*__DATA__*/null", payload), encoding="utf-8")
    print(f"wrote {RESULTS / 'report.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
