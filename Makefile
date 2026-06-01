# Sage - Root Makefile

.PHONY: build build-sagent run-local-container deploy-infra migrate-infra clean test help install-cli check package

# Directories
SAGENT_DIR = sagent
SERVER_DIR = sage_server
PACKAGES_DIR = $(SERVER_DIR)/packages
COVERAGE_FAIL_UNDER ?= 60

# OS Detection
UNAME_S := $(shell uname -s)
ifeq ($(UNAME_S),Darwin)
	DATA_HOME_DEFAULT = $(HOME)/Library/Application Support/Sage
else
	DATA_HOME_DEFAULT = $(HOME)/.local/share/Sage
endif

help:
	@echo "Sage - Root Makefile"
	@echo ""
	@echo "Usage:"
	@echo "  make build                         - Reconcile requirements and run tests"
	@echo "  make build-sagent [VERSION=x.y.z]  - Build versioned sagent package"
	@echo "                                       (auto-increments patch if VERSION not specified)"
	@echo "  make install-cli                   - Install Sage CLI globally (adds to PATH)"
	@echo "  make test                          - Run all tests with coverage check"
	@echo "  make check                         - Run quality checks (black, flake8, mypy, pytest)"
	@echo "  make clean                         - Clean build artifacts"
	@echo ""
	@echo "Infrastructure:"
	@echo "  make deploy-infra HOST=<host> USER=<u>  - Deploy server+store+postgres to a remote node"
	@echo "  make migrate-infra HOST=<host> USER=<u> - Migrate data and cut over to remote node"
	@echo "  make run-local-container                - Run Server/Store/Postgres locally via Podman Compose"
	@echo ""
	@echo "LLMs (sage_llm):"
	@echo "  make llm-deploy                        - Interactive: deploy a curated GGUF model"
	@echo "  make llm-list                          - Print the curated GGUF registry"
	@echo "  make llm-chat                          - Local browser chat on :8090"
	@echo ""

build-sagent:
	@echo "=========================================="
	@echo "Building Sagent Package"
	@echo "=========================================="
	@echo ""
	@if [ ! -f $(SAGENT_DIR)/VERSION ]; then \
		echo "Creating initial VERSION file..."; \
		echo "1.0.0" > $(SAGENT_DIR)/VERSION; \
	fi
	@if [ -z "$(VERSION)" ]; then \
		CURRENT_VERSION=$$(cat $(SAGENT_DIR)/VERSION) && \
		echo "Current version: $$CURRENT_VERSION" && \
		MAJOR=$$(echo $$CURRENT_VERSION | cut -d. -f1) && \
		MINOR=$$(echo $$CURRENT_VERSION | cut -d. -f2) && \
		PATCH=$$(echo $$CURRENT_VERSION | cut -d. -f3) && \
		NEW_PATCH=$$((PATCH + 1)) && \
		NEW_VERSION="$$MAJOR.$$MINOR.$$NEW_PATCH" && \
		echo "Auto-incrementing to: $$NEW_VERSION" && \
		echo "$$NEW_VERSION" > $(SAGENT_DIR)/VERSION; \
	else \
		echo "Setting version to: $(VERSION)" && \
		echo "$(VERSION)" > $(SAGENT_DIR)/VERSION; \
	fi
	@NEW_VERSION=$$(cat $(SAGENT_DIR)/VERSION) && \
	echo "" && \
	echo "Creating packages directory..." && \
	mkdir -p $(PACKAGES_DIR) && \
	echo "" && \
	echo "Preparing clean package staging directory..." && \
	TMPDIR=$$(mktemp -d) && \
	cp -R $(SAGENT_DIR)/sagent "$$TMPDIR/" && \
	cp -R sage_api "$$TMPDIR/" && \
	if [ -d sage_sidecar ]; then cp -R sage_sidecar "$$TMPDIR/"; fi && \
	mkdir -p "$$TMPDIR/scripts" && \
	cp scripts/install_sagent_mac.py "$$TMPDIR/scripts/" && \
	cp USING_SAGE_OVERVIEW.md "$$TMPDIR/" && \
	cp $(SAGENT_DIR)/Makefile "$$TMPDIR/" && \
	cp $(SAGENT_DIR)/sagent.service "$$TMPDIR/" && \
	cp $(SAGENT_DIR)/README.md "$$TMPDIR/" && \
	cp $(SAGENT_DIR)/requirements.txt "$$TMPDIR/" && \
	cp $(SAGENT_DIR)/VERSION "$$TMPDIR/" && \
	cp $(SAGENT_DIR)/Dockerfile.llm-base.rocm "$$TMPDIR/" && \
	cp $(SAGENT_DIR)/Dockerfile.llm-base.cuda "$$TMPDIR/" && \
	find "$$TMPDIR" -type d \( -name __pycache__ -o -name .pytest_cache -o -name "*.egg-info" -o -name tests \) -prune -exec rm -rf {} + && \
	echo "Creating tarball..." && \
	(cd "$$TMPDIR" && tar -czf "$(CURDIR)/$(PACKAGES_DIR)/sagent-v$$NEW_VERSION.tgz" \
		sagent/ sage_api/ sage_sidecar/ Makefile sagent.service README.md requirements.txt VERSION scripts/ USING_SAGE_OVERVIEW.md \
		Dockerfile.llm-base.rocm Dockerfile.llm-base.cuda 2>/dev/null || \
		tar -czf "$(CURDIR)/$(PACKAGES_DIR)/sagent-v$$NEW_VERSION.tgz" \
		sagent/ sage_api/ Makefile sagent.service README.md requirements.txt VERSION scripts/ USING_SAGE_OVERVIEW.md \
		Dockerfile.llm-base.rocm Dockerfile.llm-base.cuda) && \
	rm -rf "$$TMPDIR" && \
	echo "" && \
	echo "Package created: $(PACKAGES_DIR)/sagent-v$$NEW_VERSION.tgz" && \
	echo "Size: $$(du -h $(PACKAGES_DIR)/sagent-v$$NEW_VERSION.tgz | cut -f1)" && \
	echo "" && \
	echo "Creating 'latest' symlink..." && \
	(cd $(PACKAGES_DIR) && ln -sf sagent-v$$NEW_VERSION.tgz sagent-latest.tgz) && \
	echo "Symlink: $(PACKAGES_DIR)/sagent-latest.tgz -> sagent-v$$NEW_VERSION.tgz" && \
	echo "" && \
	echo "==========================================" && \
	echo "Build complete! Version $$NEW_VERSION" && \
	echo "==========================================" && \
	echo "" && \
	echo "Publishing to Sage Server..." && \
	SAGE_URL=$${SAGE_SERVER_URL:-$$(PYTHONPATH=.:sage_api python3 -c "from sage_cli.sage_cli.discovery import discover_server; print(discover_server() or '')" 2>/dev/null)} && \
	if [ -n "$$SAGE_URL" ]; then \
		curl -sf -X POST "$$SAGE_URL/upload-sagent" \
			-F "file=@$(PACKAGES_DIR)/sagent-v$$NEW_VERSION.tgz" \
			-o /dev/null -w "Published v$$NEW_VERSION to $$SAGE_URL\n" || \
			echo "Warning: Failed to publish to $$SAGE_URL (server may be down or missing /upload-sagent endpoint)"; \
	else \
		echo "No Sage Server discovered — package saved locally only"; \
		echo "Set SAGE_SERVER_URL=http://host:54321 to auto-publish"; \
	fi

install-cli:
	@cd sage_cli && chmod +x install.sh && ./install.sh

build-cli:
	@echo "=========================================="
	@echo "Building Sage CLI Package"
	@echo "=========================================="
	@mkdir -p $(PACKAGES_DIR)
	@CLI_VERSION=$$(python3 -c "import re; print(re.search(r'version=\"([^\"]+)\"', open('sage_cli/setup.py').read()).group(1))" 2>/dev/null || echo "0.0.0") && \
	echo "Version: $$CLI_VERSION" && \
	echo "Creating tarball..." && \
	TMPDIR=$$(mktemp -d) && \
	cp -R sage_cli/sage_cli "$$TMPDIR/" && \
	cp -R sage_api "$$TMPDIR/" && \
	cp -R sage_script "$$TMPDIR/" && \
	cp sage_cli/setup.py "$$TMPDIR/" && \
	cp sage_cli/install.sh "$$TMPDIR/" && \
	cp requirements.txt "$$TMPDIR/requirements.txt" && \
	if [ -f sage_cli/MANIFEST.json ]; then cp sage_cli/MANIFEST.json "$$TMPDIR/"; fi && \
	find "$$TMPDIR" -type d \( -name __pycache__ -o -name .pytest_cache -o -name "*.egg-info" -o -name tests \) -prune -exec rm -rf {} + && \
	(cd "$$TMPDIR" && tar -czf "$(CURDIR)/$(PACKAGES_DIR)/sage-cli-v$$CLI_VERSION.tgz" \
		sage_cli/ sage_api/ sage_script/ setup.py requirements.txt install.sh MANIFEST.json 2>/dev/null || \
		tar -czf "$(CURDIR)/$(PACKAGES_DIR)/sage-cli-v$$CLI_VERSION.tgz" \
		sage_cli/ sage_api/ sage_script/ setup.py requirements.txt install.sh) && \
	rm -rf "$$TMPDIR" && \
	(cd $(PACKAGES_DIR) && ln -sf sage-cli-v$$CLI_VERSION.tgz sage-cli-latest.tgz) && \
	echo "Package: $(PACKAGES_DIR)/sage-cli-v$$CLI_VERSION.tgz" && \
	echo "Size: $$(du -h $(PACKAGES_DIR)/sage-cli-v$$CLI_VERSION.tgz | cut -f1)" && \
	echo "" && \
	echo "Publishing to Sage Server..." && \
	SAGE_URL=$${SAGE_SERVER_URL:-$$(PYTHONPATH=.:sage_api python3 -c "from sage_cli.sage_cli.discovery import discover_server; print(discover_server() or '')" 2>/dev/null)} && \
	if [ -n "$$SAGE_URL" ]; then \
		curl -sf -X POST "$$SAGE_URL/upload-cli" \
			-F "file=@$(PACKAGES_DIR)/sage-cli-v$$CLI_VERSION.tgz" \
			-o /dev/null -w "Published sage-cli v$$CLI_VERSION to $$SAGE_URL\n" || \
			echo "Warning: Failed to publish (server may not have /upload-cli endpoint yet)"; \
	else \
		echo "No Sage Server found — saved locally only"; \
	fi

package:
	@echo "Packaging Sage CLI..."
	@export PYTHONPATH=$PYTHONPATH:$(PWD) && python3 -m sage_packager.main build -s sage_cli -o dist/sage.pyz -e sage_cli.main:cli
	@echo "Packaging Sage Server..."
	@export PYTHONPATH=$PYTHONPATH:$(PWD) && python3 -m sage_packager.main build -s sage_server -o dist/sage-server.pyz -e sage_server.main:run_main
	@echo "Packaging Sage Store..."
	@export PYTHONPATH=$PYTHONPATH:$(PWD) && python3 -m sage_packager.main build -s sage_store -o dist/sage-store.pyz -e sage_store.main:run_main

test:
	@echo "=========================================="
	@echo "Running Sage Network Test Suite"
	@echo "=========================================="
	@export PYTHONPATH=.:sage_server:sage_store:sage_cli:sagent:sage_api:sage_script:sage_packager && \
	pytest --cov=sage_server --cov=sage_store --cov=sage_cli --cov=sagent --cov=sage_api --cov=sage_script \
	       --cov-report=term-missing --cov-fail-under=$(COVERAGE_FAIL_UNDER) \
	       sage_server/tests sage_store/tests sage_cli/tests sagent/tests sage_api/tests sage_script/tests

build:
	@echo "=========================================="
	@echo "Reconciling Requirements"
	@echo "=========================================="
	@python3 scripts/reconcile_requirements.py
	@echo "Installing dependencies..."
	@pip install -q -r requirements.txt
	@echo "Dependencies reconciled and installed."
	@$(MAKE) test

check:
	@chmod +x check.sh
	@./check.sh $(ARGS)

# =========================================================================
# Infrastructure Deployment
# =========================================================================

run-local-container:
	@echo "=========================================="
	@echo "Checking Podman status..."
	@echo "=========================================="
	@if ! command -v podman > /dev/null 2>&1; then \
		echo "Error: Podman is not running or not installed!"; \
		exit 1; \
	fi
	@echo "=========================================="
	@echo "Deploying Sage Hub (Server + Store + Postgres) locally via Podman Compose..."
	@echo "=========================================="
	@LAN_IP=$$(python3 -c 'import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("8.8.8.8", 80)); print(s.getsockname()[0]); s.close()') && \
	echo "Detected LAN IP: $$LAN_IP" && \
	ADVERTISE_IP=$$LAN_IP podman compose up -d --build && \
	echo "" && \
	echo "Starting host-side mDNS announcer..." && \
	mkdir -p "$(DATA_HOME_DEFAULT)/logs" && \
	pkill -f "announce_mdns.py" 2>/dev/null || true && \
	sleep 1 && \
	pkill -0 -f "announce_mdns.py" 2>/dev/null && pkill -9 -f "announce_mdns.py" 2>/dev/null; \
	nohup python3 scripts/announce_mdns.py --ip $$LAN_IP > "$(DATA_HOME_DEFAULT)/logs/mdns_announcer.log" 2>&1 &
	@echo ""
	@echo "Services started (Local Containerized)!"
	@echo "- Server:    http://localhost:54321"
	@echo "- Store:     http://localhost:54322"
	@echo "- mDNS:      Host-side announcer running"
	@echo "- Logs:      podman compose logs -f"

stop:
	@echo "Stopping local Sage services..."
	-@pkill -f "sage_server.main" || true
	-@pkill -f "sage_store.main" || true
	-@pkill -f "announce_mdns.py" || true
	@podman compose down 2>/dev/null || true
	@echo "Stopped."

deploy-infra:
	@if [ -z "$(HOST)" ] || [ -z "$(USER)" ]; then \
		echo "Usage: make deploy-infra HOST=<hostname|ip> USER=<ssh-user> [DEPLOYMENT=path/to.yaml]"; \
		exit 1; \
	fi
	@./scripts/deploy-infra.sh $(HOST) $(USER) $(DEPLOYMENT)

migrate-infra:
	@if [ -z "$(HOST)" ] || [ -z "$(USER)" ]; then \
		echo "Usage: make migrate-infra HOST=<hostname|ip> USER=<ssh-user>"; \
		exit 1; \
	fi
	@./scripts/migrate-infra.sh $(HOST) $(USER)

llm-deploy:
	@$(MAKE) -C sage_llm deploy

llm-list:
	@$(MAKE) -C sage_llm list

llm-chat:
	@$(MAKE) -C sage_llm chat

clean:
	@echo "Cleaning build artifacts..."
	@rm -rf $(PACKAGES_DIR)
	@echo "Clean complete"

backup:
	@chmod +x scripts/backup_sage.sh
	@./scripts/backup_sage.sh
