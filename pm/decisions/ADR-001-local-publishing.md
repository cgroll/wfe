# ADR-001: Publishing local only

- **Date:** 2026-12-23
- **Need (tool-independent):** make the book and results viewable by the user without publishing anything externally.
- **Options:** GitHub Pages (template default: `.github/workflows/` builds and deploys the book on push) | local only.
- **Choice:** local only. `.github/workflows/` was removed at onboarding; the book is built locally (`make book`, `make serve`).
- **Why:** user decision 2026-12-23 — the project lives locally in `~/research` for now; no GitHub repo exists.
- **What would make us switch:** when the book should be published — re-add the workflows from the template, create the GitHub repo, enable Pages, and update this ADR plus `project.yaml` (`publishing: github-pages`).
