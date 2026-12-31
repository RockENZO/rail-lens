.PHONY: setup build dev demo test browser benchmark lint
setup:
	uv sync --locked
	npm ci --prefix ui

build:
	npm run --prefix ui build

demo: setup dev

dev: build
	./scripts/with-db.sh dev .venv/bin/python -m uvicorn backend.workbench.api:app --host 127.0.0.1 --port 8000

lint:
	.venv/bin/ruff check --isolated backend/workbench/live tests/test_live.py evaluation/live scripts/live-browser-server.py
	.venv/bin/ruff format --isolated --line-length 108 --check backend/workbench/live tests/test_live.py evaluation/live scripts/live-browser-server.py

test: lint build
	npm test
	./scripts/with-db.sh test .venv/bin/python -m pytest -q

browser: build
	@test -f "$$TMP116_PDF" || (echo "Set TMP116_PDF to the public datasheet path" && exit 1)
	./scripts/with-db.sh test .venv/bin/python scripts/test-workbench-browser.py "$$TMP116_PDF"

benchmark:
	./scripts/with-db.sh test .venv/bin/python -m evaluation.live.benchmark
