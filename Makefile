# Makefile for Release Manager project

# -------------------------------
# Variables
# -------------------------------
PYTHON=python3
PACKAGE_NAME=release_manager

# Python executables in venv
VENV_BIN := .venv/bin
PYTHON_BIN := $(VENV_BIN)/python
PIP_BIN := $(VENV_BIN)/pip
PYRIGHT_BIN := $(VENV_BIN)/pyright
RUFF_BIN := $(VENV_BIN)/ruff
BLACK_BIN := $(VENV_BIN)/black

DOCKER_IMAGE := release-manager:latest
# -------------------------------
# Targets
# -------------------------------

.PHONY: help
help:
	@echo "Available targets:"
	@echo "  build           Run quality checks and build the package"
	@echo "  test            Run unit tests with pytest"
	@echo "  lint            Run lint checks using ruff"
	@echo "  format          Format code using black"
	@echo "  typecheck       Run static type checks using Pyright"
	@echo "  quality         Run format, lint, and test-coverage-ci with threshold"
	@echo "  update          Update all dependencies (runtime + dev) from pyproject.toml"
	@echo "  clean           Remove build artifacts and coverage data"
	@echo "  publish         Publish package into JFrog Artifact"
	@echo "  docker-clean-devpi   Stop and remove any running DevPI containers (requires Docker)"
	@echo "  docker-test-workflow Run local DevPI workflow test script (requires Docker)"

# -------------------------------
# Developer commands
# -------------------------------

.PHONY: init
init:
	@echo "Setting up dev environment..."
	@if [ ! -d ".venv" ]; then \
		echo "Creating virtual environment..."; \
		$(PYTHON) -m venv .venv; \
	else \
		echo "Virtual environment already exists, skipping creation."; \
	fi
	$(PYTHON_BIN) -m pip install --upgrade pip
	

.PHONY: update
update: init
	@echo "Updating all dependencies (runtime + dev) based on pyproject.toml..."
	$(PYTHON_BIN) -m pip install --upgrade -e ".[dev]"

.PHONY: lint
lint: init
	@echo "Linting with Ruff (local)..."
	$(RUFF_BIN) check src/$(PACKAGE_NAME) tests/

.PHONY: format
format: init
	@echo "Checking formatting with Black (local)..."
	$(BLACK_BIN) --check src/$(PACKAGE_NAME) tests/

.PHONY: test
test: init
	@echo "Running tests (local)..."
	$(PYTHON_BIN) -m pytest -v tests/

.PHONY: typecheck
typecheck: init
	@echo "Running Pyright type validation..."
	bash -c "source .venv/bin/activate && $(PYRIGHT_BIN) --project ./pyrightconfig.json src/$(PACKAGE_NAME)"

.PHONY: coverage-threshold
coverage-threshold: test-coverage-ci
	@echo "Checking coverage threshold..."
	$(PYTHON_BIN) -m coverage report \
		--skip-covered \
		--fail-under=50

.PHONY: quality
# You can add typecheck to this for even more quality
quality: format lint test-coverage-ci coverage-threshold
	@echo "Quality checks completed."


.PHONY: lint-fix
lint-fix: init
	@echo "Fixing lint issues with Ruff..."
	$(RUFF_BIN) check src/$(PACKAGE_NAME) tests/ --fix

# -------------------------------
# Local Workflow Testing (Docker)
# -------------------------------

.PHONY: docker-build
docker-build:
	@command -v docker >/dev/null 2>&1 || { echo "Docker is required for this target"; exit 1; }
	@if ! docker image inspect $(DOCKER_IMAGE) >/dev/null 2>&1; then \
		echo "Docker image '$(DOCKER_IMAGE)' not found. Building..."; \
		docker build -t $(DOCKER_IMAGE) .; \
	else \
		echo "Docker image '$(DOCKER_IMAGE)' already exists. Skipping build."; \
	fi

.PHONY: docker-test-publish
docker-test-publish: docker-build
	@echo "Running local DevPI workflow test..."
	DOCKER_IMAGE=$(DOCKER_IMAGE) ./scripts/ci/local_devpi_test.sh

.PHONY: docker-test-sonar
docker-test-sonar: docker-build
	@echo "Running local DevPI workflow test..."
	DOCKER_IMAGE=$(DOCKER_IMAGE) ./scripts/ci/local_sonar_test.sh

# -------------------------------
# CI commands (generate reports for SonarQube)
# -------------------------------

.PHONY: lint-ci
lint-ci:
	@echo "Linting with Ruff (CI, report mode)..."
	$(RUFF_BIN) check src/$(PACKAGE_NAME) tests/ --output-format sarif --output-file reports/ruff.sarif || true

.PHONY: format-ci
format-ci:
	@echo "Checking formatting with Black (CI, report mode)..."
	$(BLACK_BIN) --check --diff src/$(PACKAGE_NAME) tests/ > reports/black.txt || true

.PHONY: test-coverage-ci
test-coverage-ci:
	@echo "Running tests with coverage (CI, report mode)..."
	$(PYTHON_BIN) -m pytest \
		--cov=$(PACKAGE_NAME) \
		--cov-report=term-missing \
		tests/

# -------------------------------
# Build & Clean
# -------------------------------


.PHONY: build
build: quality
	@echo "Building package..."
	$(PYTHON_BIN) -m build

.PHONY: clean
clean:
	@echo "Cleaning build artifacts..."
	rm -rf build/ dist/ *.egg-info coverage/ reports/

# -------------------------------
# Publish to JFrog Artifactory
# -------------------------------

.PHONY: publish
publish:
	@echo "Publishing package to JFrog Artifactory using twine..."
	twine upload \
	  --verbose \
	  --repository-url https://artifacts.i.mercedes-benz.com/artifactory/api/pypi/pypi-release-manager-local/ \
	  -u $$(grep '^JFROG_USERNAME=' .env | cut -d '=' -f2 | tr -d '"' | tr -d "'") \
	  -p $$(grep '^JFROG_AUTH_TOKEN=' .env | cut -d '=' -f2 | tr -d '"' | tr -d "'") \
	  dist/*
