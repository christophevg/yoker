.DEFAULT_GOAL := help

# Standalone fallback: only when the shared utility include below is absent
# (its sectioned help owns the `help` target then; on machines where it is
# present, its help section is augmented by this file's targets).
ifeq ($(wildcard $(HOME)/.yoker/Makefile),)
help: ## Show available targets
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  %-18s %s\n", $$1, $$2}' $(firstword $(MAKEFILE_LIST))
endif

-include ~/.yoker/Makefile

.PHONY: help env-dev env-run install-pythons check lint format-check test test-all test-py313 build verify-wheel pre-publish publish publish-test upload docs docs-view clean clean-all

## Environment

env-dev: ## Install dependencies (runtime + extras; aggregator has no dev group)
	uv sync --all-extras

env-run: ## Install runtime dependencies only
	uv sync --no-dev

install-pythons: ## Install Python 3.11, 3.12, 3.13
	uv python install 3.11 3.12 3.13

## Code Quality

lint: ## Check code for linting issues (uvx — ruff over the dispatcher)
	uvx ruff check src tests

format-check: lint  ## Verify code quality (no fixes applied)

test: ## Run dispatcher tests
	uv run pytest tests

test-all: ## Run tests on all Python versions (tox)
	uv run tox

test-py313: ## Run tests on Python 3.13
	uv run tox -e py313

check: format-check test ## Run all quality checks

check-all: format-check test-all ## Run all quality checks and test all

## Documentation

docs: ## Build the documentation site (DEC-19 program front door)
	cd docs && uv run sphinx-build -M html . _build

docs-view: docs ## Build and open the documentation site
	open docs/_build/html/index.html

## Build & Publish

build: ## Build distribution packages
	uv build

verify-wheel: ## List contents of built wheels (umbrella: exact file-set audit)
	@for f in dist/*.whl; do \
		echo "=== $$f ==="; \
		unzip -l "$$f"; \
	done
	@echo "Verifying exact wheel file set (dist-info + yoker_dispatch/{__init__,__main__}.py)..."; \
	declare -a violations=(); \
	number_of_wheels=$$(ls dist/*.whl 2>/dev/null | wc -l | tr -d ' '); \
	if [ "$$number_of_wheels" -eq 0 ]; then echo "ERROR: no wheel in dist/"; exit 1; fi; \
	for f in dist/*.whl; do \
		for entry in $$(unzip -Z1 "$$f"); do \
			case "$$entry" in \
				*.dist-info/*) ;; \
				yoker_dispatch/__init__.py) ;; \
				yoker_dispatch/__main__.py) ;; \
				*) violations+=("$$entry");; \
			esac; \
		done; \
	done; \
	if [ "$${#violations[@]}" -ne 0 ]; then \
		echo "ERROR: unexpected files in wheel:"; \
		for v in "$${violations[@]}"; do echo "  $$v"; done; \
		exit 1; \
	fi; \
	echo "OK: wheel carries exactly dist-info + yoker_dispatch/{__init__,__main__}.py"

pre-publish: check-all ## Pre-publication checks (run before publishing, all Python versions)
	@echo "Checking for relative image paths in README..."
	@grep -n '!\[.*](media/' README.md && (echo "ERROR: Relative image paths found - use raw GitHub URLs for PyPI"; exit 1) || echo "OK: No relative image paths"
	@echo "Checking the umbrella ships exactly its dispatcher package..."
	@if [ -d src ]; then \
		files=$$(find src/yoker_dispatch -name '*.py' -not -path '*/__pycache__/*'); \
		expected=$$'src/yoker_dispatch/__init__.py\nsrc/yoker_dispatch/__main__.py'; \
		if [ "$$files" != "$$expected" ]; then \
			echo "ERROR: umbrella must ship exactly src/yoker_dispatch/{__init__,__main__}.py (DEC-22)"; \
			echo "Found:"; echo "$$files"; \
			exit 1; \
		fi; \
	fi
	@echo "OK: dispatcher package file set"
	@echo "Checking satellite extras are publish-ready (no [tool.uv.sources])..."
	@if grep -q '^\[tool.uv.sources\]' pyproject.toml; then \
		echo "ERROR: [tool.uv.sources] present — remove the local-dev satellite source mapping before publish"; \
		exit 1; \
	fi
	@echo "OK: satellite extras publish-ready"
	@echo "Pre-publication checks passed"

upload: ## Upload to PyPI (DON'T USE UNLESS NEEDED - USE: publish target)
	uvx twine upload dist/*

publish: clean build pre-publish upload ## Publish to PyPI (runs pre-publish checks)

publish-test: build ## Publish to TestPyPI
	uvx twine upload --repository testpypi dist/*

## Cleanup

clean: ## Remove build artifacts
	rm -rf dist/ build/ *.egg-info

clean-all: clean ## Remove virtualenv and lock file
	rm -rf .venv uv.lock
