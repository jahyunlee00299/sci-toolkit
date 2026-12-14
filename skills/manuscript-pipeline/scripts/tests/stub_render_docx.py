"""Stand-in for the optional docx renderer used by dictate_run.py (env DICTATE_RENDERER).

Contract exercised by the tests: `stub_render_docx.py --prose RUN_DIR` writes the next
draft_vNNN.docx into RUN_DIR and prints a `holes: N` line. A real renderer would typeset the
section files; this stub only joins their paragraphs, which is enough to test the run lifecycle.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import docx_text  # noqa: E402
import draft_ground as dg  # noqa: E402
import dictate_judge as dj  # noqa: E402


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] != "--prose":
        print("usage: stub_render_docx.py --prose RUN_DIR")
        return 2
    run = Path(sys.argv[2])
    import json
    ledger = dg.Ledger(json.loads((run / "ledger.json").read_text(encoding="utf-8")))
    paras, holes = [], 0
    for f in sorted((run / "sections").rglob("*.md")):
        for line in dj.render_lines(f.read_text(encoding="utf-8").splitlines(), ledger):
            if line.strip():
                holes += len(re.findall(r"\[\[HOLE", line))
                paras.append([(line, "")])
    n = len(list(run.glob("draft_v*.docx"))) + 1
    docx_text._mk(str(run / f"draft_v{n:03d}.docx"), paras or [[("(empty)", "")]])
    print(f"holes: {holes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
