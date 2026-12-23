.PHONY: run dry-run book-sync serve book diagrams experiment

# Run the pipeline (only rebuilds what is out of date)
run:
	uv run dvc repro

dry-run:
	uv run dvc repro --dry

# Copy learnings/ into the book
book-sync:
	uv run python tools/sync_learnings.py

# Live preview
serve: book-sync
	cd book && uv run myst start

# Static HTML in book/_build/html
book: book-sync
	cd book && uv run myst build --html

# diagrams/*.drawio -> output/images/diagrams/*.svg (needs the draw.io desktop app)
diagrams:
	@command -v drawio >/dev/null || { echo "drawio not found: install drawio-desktop" >&2; exit 1; }
	@mkdir -p output/images/diagrams
	for f in diagrams/*.drawio; do drawio -x -f svg --crop -o output/images/diagrams/$$(basename $$f .drawio).svg $$f || exit 1; done

# make experiment EXP=001 (runs outside the pipeline)
experiment:
	uv run python experiments/EXP-$(EXP)*/run.py
