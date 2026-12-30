---
id: T-011
title: "Public-ready: remove private paths/project names, rewrite history, prepare public push"
state: done
milestone: M3
change: ""
learning: ""
stream: main
---

# T-011: Public-ready bereinigung vor dem ersten GitHub-Push

> **One-liner:** when this is done, the repo contains no absolute home paths
> and no private sibling-project names, local runs still work via a
> gitignored local config, history is rewritten, and a final scan is clean —
> ready for a public push (user decision 2026-12-24: "bereinigt public").

## Context
User wants to push the repo public on GitHub. Pre-push scan
(2026-12-24) found NO secrets and NO data files, but two privacy issues:
1. Absolute home paths (`/home/<user>/...`) in 8 generated reports
   (`output/reports/*grid_check*`), revealing username + local structure.
2. Private sibling-project names throughout docs/code (9 projects) — revealing
   the existence/topic of private research.

Never pushed before → history can still be rewritten safely.

## Plan
1. **Externalize local data paths:** move all sibling/local absolute path
   knowledge out of tracked files into a gitignored local config
   (`wfe/external_paths.local.yaml`, pattern: `*.local.yaml` gitignored),
   with a tracked `wfe/external_paths.example.yaml` placeholder file.
   `wfe/paths.py` and `data/catalog.yaml` read from it; public files contain
   only generic placeholders. Local config is created locally with the real
   paths so local runs keep working unchanged.
2. **Reports:** change report generators to write repo-relative paths instead
   of absolute ones; regenerate affected reports.
3. **Neutralize sibling names** in all tracked files (docs, comments,
   tickets, learnings, catalog) — generic labels (e.g. "sibling project A")
   while keeping technical meaning intact.
4. **Verify locally:** full test suite still passes with the local config;
   `make run`/`make book` behavior unchanged.
5. **Rescan:** no `/home/`, no real sibling names, no secrets in tracked files.
6. **Rewrite history** (git filter-repo replace-text) so old commits are clean
   too; verify with `git grep` across history.
7. **Final scan + user approval, then** create public repo and push.

## Success criterion
Tracked files and full git history contain no absolute home paths and no
private project names; local test suite green; final scan report shown to
user before the public push.

## Acceptance criteria
- [ ] Local path config externalized + gitignored; example file tracked
- [ ] Reports use relative paths; regenerated
- [ ] No private sibling names in tracked files
- [ ] Local test suite green with local config in place
- [ ] History rewritten and verified clean
- [x] Final scan report presented to user before push

## Completion note (2026-12-24)
Implemented by implementer agent + CA; independently security-reviewed
(reviewer agent) before push. External paths externalized to gitignored
`wfe/external_paths.local.yaml` (tracked example file provided); reports use
repo-relative/`external://` paths; private sibling names neutralized
(sibling-project-a..i); notebook machine metadata stripped; cloud-path
username generalized; application-domain wording neutralized. History
rewritten with git filter-repo (replace-text + mailmap): author identity now
`cgroll <cgroll@users.noreply.github.com>` throughout. Final scans over the
complete history and working tree clean; 283/283 tests green; local runs
verified via the local config. Pushed to the public repo `cgroll/wfe` after
user approval; a pre-existing unrelated private repo of the same original
name was left untouched.

## Constraints
History rewrite is destructive to local commit hashes — only acceptable
because nothing was ever pushed. Public push happens only after the final
scan is approved by the user. No data files are added at any point.
