# Architecture: what and why (no tool names)

Test: could someone rebuild this project in another language or toolchain from
this file and the decision records?

## Goal and requirements
Evaluate weather forecasts (NWP and AI models) against ERA5 truth, compare the
scores against Google WeatherBench 2 benchmark files, and teach how the
metrics work. Requirements: reproducible pipeline, English artifacts,
read-only use of external data holdings, and grid safety (no silent data loss
through coordinate mismatches — learning L-001).

## Data flows
1. Sources: WB2 GCS bucket (anonymous) and local sibling-project holdings
   (ERA5, climatologies, IFS ENS / Extended Range) — read-only.
2. Acquisition stages fetch/extract subsets into `data/downloads/`.
3. Evaluation stages align forecast and truth in time (valid_time = init +
   lead) and space (grid assertions first), compute metrics, write results to
   `data/processed/` and figures to `output/images/`.
4. Analysis notebooks (executed by the pipeline) render results into the book;
   `learnings/` is synced into the book separately.

## Components and why they exist
- Shared package (`wfe/`): centralized paths incl. external reference data;
  later metric wrappers and grid checks — so every stage uses the same
  conventions.
- Pipeline stages (`pipeline/`, declared in `dvc.yaml`): reproducible,
  incremental computation; downloads never re-fetched.
- Book (`book/`): pedagogical metric chapters + executed analyses + synced
  learnings — the teaching surface.
- PM records (`pm/`): milestones, tickets, decision records — so any agent can
  continue from files alone.
- Learnings (`learnings/`): transferable "what we know now" records.

## How to rebuild
`uv sync` → `make run` (pipeline) → `make book` (book incl. learnings).
Data sources and their locations: `book/markdown/data-inventory.md`.
Tool choices and rationales: `pm/decisions/` (ADR-000, ADR-001).
