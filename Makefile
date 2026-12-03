PYTHON ?= $(shell command -v python3 >/dev/null 2>&1 && echo python3 || echo python)

.PHONY: lock generate generate-types generate-http test format format-check typecheck install clean help changeset changeset-status changeset-version changeset-changelog build prepare-release

help:
	@echo "Available commands:"
	@echo "  make generate            - Generate all code (types + HTTP client)"
	@echo "  make generate-types      - Generate type definitions"
	@echo "  make generate-http       - Generate HTTP client"
	@echo "  make test               - Run tests"
	@echo "  make format             - Format all Python files with ruff"
	@echo "  make typecheck          - Run mypy type checking"
	@echo "  make install            - Install all packages in dev mode"
	@echo "  make build              - Build all packages for distribution"
	@echo "  make clean              - Remove generated files and caches"
	@echo ""
	@echo "Changeset commands:"
	@echo "  make changeset          - Create a new changeset file"
	@echo "  make changeset-status   - Show pending changesets"
	@echo "  make changeset-version  - Apply version bumps from changesets"
	@echo "  make changeset-changelog - Generate changelogs from applied changesets"
	@echo "  make prepare-release     - Run version bump, changelog generation, and build for release preparation"

generate: generate-types generate-http

generate-types:
	@echo "🔧 Generating types..."
	@$(PYTHON) codegen/types/generate_types.py

generate-http:
	@echo "🔧 Generating HTTP client..."
	@$(PYTHON) codegen/http/generate_http.py

test:
	@echo "🧪 Running tests..."
	@pytest packages/*/tests/ -v

format:
	@echo "🎨 Formatting code..."
	@ruff format .

format-check:
	@echo "🔍 Checking code format..."
	@ruff format --check .
	@echo "✅ Code format is correct"

typecheck:
	@echo "🔍 Running type checks..."
	@mypy packages/
	@echo "✅ Type checking complete"

install:
	@echo "📦 Installing packages in dev mode..."
	@pip install --require-hashes -r requirements-lock.txt
	@pip install --no-deps -e . -e ./packages/sdk-types -e ./packages/api-key-stamper -e ./packages/http
	@echo "✅ All packages installed"

lock:
	@echo "🔒 Regenerating requirements-lock.txt..."
	@uv pip compile pyproject.toml packages/sdk-types/pyproject.toml packages/api-key-stamper/pyproject.toml packages/http/pyproject.toml --extra dev --universal --python-version 3.10 --generate-hashes --no-emit-package turnkey-sdk-types --no-emit-package turnkey-api-key-stamper --no-emit-package turnkey-http --no-emit-package turnkey-oss -o requirements-lock.txt

build:
	@echo "📦 Building packages for distribution..."
	@pip install build
	@for pkg in packages/*/; do \
		if [ -f "$$pkg/pyproject.toml" ]; then \
			echo "Building $$pkg..."; \
			$(PYTHON) -m build "$$pkg"; \
		fi \
	done
	@echo "✅ All packages built"

clean:
	@echo "🧹 Cleaning up..."
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	@echo "✅ Cleanup complete"

# Changeset management
changeset:
	@$(PYTHON) changesets/manage.py new

changeset-status:
	@$(PYTHON) changesets/manage.py status

changeset-version:
	@$(PYTHON) changesets/manage.py version

changeset-changelog:
	@$(PYTHON) changesets/manage.py changelog

prepare-release: changeset-version changeset-changelog build
	@echo "✅ Release preparation complete"

