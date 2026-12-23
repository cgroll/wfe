"""Copy learnings/L-*.md into the book. learnings/ stays the only source."""

import re
import shutil
from pathlib import Path

root = Path(__file__).resolve().parents[1]
target = root / "book" / "markdown" / "learnings"
shutil.rmtree(target, ignore_errors=True)  # generated folder, git-ignored
target.mkdir(parents=True)

files = sorted((root / "learnings").glob("L-*.md"))
for f in files:
    # the copy sits two levels deeper than the source
    text = f.read_text(encoding="utf-8").replace("](../output/", "](../../../output/")
    # MyST warns on the agent frontmatter; show it as a collapsed block instead
    text = re.sub(
        r"\A---\n(.*?)\n---\n(.*?^# [^\n]*\n)",
        lambda m: f"{m[2]}\n:::{{dropdown}} Record data\n```yaml\n{m[1]}\n```\n:::\n",
        text,
        flags=re.S | re.M,
    )
    (target / f.name).write_text(text, encoding="utf-8")
if not files:
    (target / "none-yet.md").write_text("# No learnings yet\n", encoding="utf-8")
print(f"{len(files)} learning(s) copied to {target.relative_to(root)}")
