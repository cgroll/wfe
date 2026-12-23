"""Run once at onboarding: name the project and its shared package.

    python3 tools/init_project.py <project-name> <abbreviation> [github-user]

Renames pkg/, updates imports, pyproject.toml, uv.lock and book/myst.yml.
Does not commit.
"""

import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def edit(path: str, old: str, new: str) -> None:
    f = root / path
    if f.exists():
        f.write_text(f.read_text().replace(old, new))


args = sys.argv[1:]
if len(args) not in (2, 3):
    sys.exit(__doc__)
name, abbrev, user = args[0], args[1], args[2] if len(args) == 3 else ""
if not abbrev.isidentifier() or abbrev == "pkg" or (root / abbrev).exists():
    sys.exit("abbreviation must be a new, valid Python identifier other than 'pkg'")
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
    sys.exit("project name may only contain letters, digits, '.', '_' and '-'")

(root / "pkg").rename(root / abbrev)
for folder in ("pipeline", "experiments", "tools"):
    for f in (root / folder).rglob("*.py"):
        if f != Path(__file__).resolve():
            f.write_text(re.sub(r"\bfrom pkg\b", f"from {abbrev}", f.read_text()))
edit("pyproject.toml", 'name = "my-project"', f'name = "{name}"')
edit("pyproject.toml", 'packages = ["pkg"]', f'packages = ["{abbrev}"]')
edit("uv.lock", 'name = "my-project"', f'name = "{name}"')
edit("book/myst.yml", "My Research Project", name.replace("-", " ").title())
if user:
    edit("book/myst.yml", "project:\n", f"project:\n  github: {user}/{name}\n")
print(f"initialised {name} (package {abbrev}/); run `uv sync`")
