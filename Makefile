.DEFAULT_GOAL := help

# Standalone fallback: only when the shared utility include below is absent
# (its sectioned help owns the `help` target then; on machines where it is
# present, its help section is augmented by this file's targets).
ifeq ($(wildcard $(HOME)/.yoker/Makefile),)
help: ## Show available targets
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  %-18s %s\n", $$1, $$2}' $(firstword $(MAKEFILE_LIST))
endif

-include ~/.yoker/Makefile

.PHONY: help env-dev env-run check lint format-check build verify-wheel pre-publish publish publish-test upload clean clean-all

## Environment

env-dev: ## Install dependencies (runtime + extras; aggregator has no dev group)
	uv sync --all-extras

env-run: ## Install runtime dependencies only
	uv sync --no-dev

## Code Quality

lint: ## Check code for linting issues (uvx — the aggregator ships no dev tooling)
	uvx ruff check .

format-check: lint  ## Verify code quality (no fixes applied)

check: format-check ## Run all quality checks (aggregator: packaging-only)

## Build & Publish

build: ## Build distribution packages
	uv build

verify-wheel: ## List contents of built wheels (aggregator: metadata-only audit)
	@for f in dist/*.whl; do \
		echo "=== $$f ==="; \
		unzip -l "$$f"; \
	done

pre-publish: check ## Pre-publication checks
	@echo "Checking for relative image paths in README..."
	@grep -n '!\[.*](media/' README.md && (echo "ERROR: Relative image paths found - use raw GitHub URLs for PyPI"; exit 1) || echo "OK: No relative image paths"
	@echo "Checking no import package ships..."
	@if [ -d src ]; then echo "ERROR: aggregator must not ship src/ (DEC-08)"; exit 1; fi
	@echo "OK: no src/ tree"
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
