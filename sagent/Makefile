# Makefile for Sagent installation and management

.PHONY: install uninstall upgrade start stop restart status logs clean version help prepare-rootfs setup-gpu ensure-nvidia-gpu ensure-amd-gpu ensure-ssh ensure-system-deps ensure-llm-base

# Installation directories
INSTALL_DIR = /opt/sagent
VENV_DIR = $(INSTALL_DIR)/venv
SERVICE_FILE = /etc/systemd/system/sagent.service
LOG_DIR = /etc/sage/logs
WORKER_ID_FILE = /etc/sage/sagent_worker_id

# GPU base image defaults (override with environment variables)
CUDA_PYTORCH_IMAGE ?= pytorch/pytorch:2.8.0-cuda13.1-cudnn9-runtime
# ROCm 7.2 + newer RDNA GPUs may require a current Ubuntu HWE/OEM kernel.
# If ROCm workloads fault immediately, update the host kernel and rerun
# `sagent setup --amd --install-rocm`.
ROCM_PYTORCH_IMAGE ?= docker.io/rocm/pytorch:latest

# Python
PYTHON = python3
VENV_PYTHON = $(VENV_DIR)/bin/python3
VENV_PIP = $(VENV_DIR)/bin/pip3

# Sage Server (used at install/upgrade time). Leave unset to rely on mDNS
# discovery at runtime. Override per-host for non-mDNS networks:
#   sudo make install SAGE_SERVER_URL=http://sage.lan:54321 \
#                     SAGE_STORE_URL=http://sage.lan:54322
SAGE_SERVER_URL ?=
SAGE_STORE_URL ?=
UPGRADE_URL = $(SAGE_SERVER_URL)/get-sagent
TEMP_UPGRADE_DIR = /tmp/sagent-upgrade

# Containers
IMAGE_NAME = sagent:latest

help:
	@echo "Sagent - Makefile"
	@echo ""
	@echo "Usage:"
	@echo "  make install         - Install Sagent (includes GPU auto-configuration)"
	@echo "  make setup-gpu       - Detect and configure NVIDIA/CUDA and AMD/ROCm"
	@echo "  make ensure-system-deps - Install Python, pip, venv, and system tools"
	@echo "  make run             - Run Sagent in foreground (Native)"
	@echo "  make run-container   - Run Sagent in foreground (Container)"
	@echo "  make upgrade         - Upgrade Sagent to latest version from server"
	@echo "  make uninstall       - Stop and remove Sagent completely"
	@echo "  make start           - Start the Sagent service"
	@echo "  make stop            - Stop the Sagent service"
	@echo "  make restart         - Restart the Sagent service"
	@echo "  make status          - Check Sagent service status"
	@echo "  make logs            - View Sagent logs (follow mode)"
	@echo "  make version         - Show installed version"
	@echo "  make clean           - Clean Python cache files"
	@echo ""
	@echo "Note: Installation and upgrade require root privileges"

run:
	@echo "Starting Sagent in foreground..."
	@export PYTHONPATH=$(PWD):$(PWD)/.. && python3 -m sagent.main

run-container:
	@echo "Building Sagent container image..."
	@podman build -t $(IMAGE_NAME) .
	@echo "Running Sagent in foreground (Container)..."
	@podman run -it --rm --name sagent-dev \
		-v $(PWD)/logs:/etc/sage/logs \
		$(IMAGE_NAME)

install: check-root stop-if-exists ensure-system-deps ensure-podman setup-gpu ensure-ssh create-dirs clean-install install-files setup-venv install-service ensure-llm-base
	@echo ""
	@echo "=========================================="
	@echo "Sagent installation complete!"
	@echo "=========================================="
	@echo "Service: systemctl status sagent"
	@echo "Logs:    journalctl --namespace=sagent -u sagent -f"
	@echo "Config:  $(INSTALL_DIR)"
	@echo "Container Engine: Podman (Checked/Installed)"
	@echo "GPU: Configured (see above for details)"
	@echo "SSH: Enabled on boot"
	@echo "Python: python3 + pip + venv installed"
	@echo "=========================================="

ensure-system-deps:
	@echo ""
	@echo "--- System Dependencies ---"
	@apt-get update -qq
	@echo "Installing Python and core tools..."
	@PY_VER=$$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "3"); \
	apt-get install -y \
		python3 \
		python3-pip \
		python3-venv \
		python$${PY_VER}-venv \
		python3-dev \
		build-essential \
		curl \
		wget \
		ca-certificates \
		gnupg \
		lsb-release \
		pciutils \
		net-tools \
		iptables
	@python3 --version
	@pip3 --version
	@echo "--- System Dependencies Done ---"
	@echo ""

ensure-podman:
	@if ! command -v podman > /dev/null; then \
		echo "Podman not found. Attempting to install..."; \
		apt-get update && apt-get install -y podman; \
	else \
		echo "Podman already installed ($$(podman version --format '{{.Version}}' 2>/dev/null || podman --version))"; \
	fi
	@echo "Ensuring Sage Base Image (sage-base:latest)..."
	@if ! podman image exists sage-base:latest; then \
		echo "Building sage-base:latest (Ubuntu + Python)..."; \
		echo "FROM ubuntu:24.04\nRUN apt-get update && apt-get install -y python3 python3-pip python3-venv && apt-get clean" | podman build --network=host -t sage-base:latest - || \
		(echo "Build with --network=host failed, trying with slirp4netns..." && \
		 echo "FROM ubuntu:24.04\nRUN apt-get update && apt-get install -y python3 python3-pip python3-venv && apt-get clean" | podman build --network=slirp4netns -t sage-base:latest -); \
	else \
		echo "Sage Base Image already exists"; \
	fi
	@echo "Ensuring GPU base images..."
	@GPU_VENDOR=""; \
	if command -v lspci > /dev/null 2>&1; then \
		lspci 2>/dev/null | grep -iE "VGA|Display|3D" | grep -iq "nvidia" && GPU_VENDOR="nvidia" || true; \
		if [ -z "$$GPU_VENDOR" ]; then \
			lspci 2>/dev/null | grep -iE "VGA|Display|3D" | grep -iE "AMD|ATI|Radeon" > /dev/null 2>&1 && GPU_VENDOR="amd" || true; \
		fi; \
	fi; \
	if [ "$$GPU_VENDOR" = "nvidia" ]; then \
		CUDA_VER=$$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1 || echo ""); \
		echo "NVIDIA host detected (driver $$CUDA_VER). Pulling CUDA PyTorch base image..."; \
		podman pull docker.io/$(CUDA_PYTORCH_IMAGE) 2>/dev/null && \
		podman tag docker.io/$(CUDA_PYTORCH_IMAGE) sage-base-gpu:latest || \
		echo "WARNING: Failed to pull NVIDIA PyTorch image"; \
	elif [ "$$GPU_VENDOR" = "amd" ]; then \
		ROCM_VER=$$(cat /opt/rocm/.info/version 2>/dev/null || echo "unknown"); \
		echo "AMD host detected (ROCm $$ROCM_VER). Pulling ROCm PyTorch base image..."; \
		podman pull $(ROCM_PYTORCH_IMAGE) 2>/dev/null && \
		podman tag $(ROCM_PYTORCH_IMAGE) sage-base-gpu:latest && \
		echo "sage-base-gpu:latest tagged from $(ROCM_PYTORCH_IMAGE)" || \
		(echo "WARNING: Failed to pull ROCm PyTorch image — building fallback with ROCm 7.2 wheels..."; \
		printf 'FROM sage-base:latest\nENV GPU_BACKEND=rocm\nENV PYTHONUNBUFFERED=1\nRUN pip3 install --no-cache-dir --no-deps https://repo.radeon.com/rocm/manylinux/rocm-rel-7.2/triton-3.5.1%%2Brocm7.2.0.gita272dfa8-cp310-cp310-linux_x86_64.whl && pip3 install --no-cache-dir --no-deps https://repo.radeon.com/rocm/manylinux/rocm-rel-7.2/torch-2.9.1%%2Brocm7.2.0.lw.git7e1940d4-cp310-cp310-linux_x86_64.whl && pip3 install --no-cache-dir sympy filelock jinja2 networkx fsspec typing-extensions numpy\n' | \
		podman build --network=host -t sage-base-gpu:latest - || \
		echo "WARNING: Fallback build also failed"); \
	else \
		echo "No discrete GPU detected — skipping GPU base image"; \
	fi

setup-gpu:
	@echo ""
	@echo "--- GPU Setup ---"
	@HAS_NVIDIA=0; HAS_AMD=0; \
	if command -v lspci > /dev/null 2>&1; then \
		lspci 2>/dev/null | grep -iE "VGA|Display|3D" | grep -iq "nvidia" && HAS_NVIDIA=1 || true; \
		lspci 2>/dev/null | grep -iE "VGA|Display|3D" | grep -iE "AMD|ATI|Radeon" > /dev/null 2>&1 && HAS_AMD=1 || true; \
	fi; \
	if [ "$$HAS_NVIDIA" = "1" ] && [ "$$HAS_AMD" = "1" ]; then \
		echo "Detected: NVIDIA + AMD GPUs"; \
		$(MAKE) ensure-nvidia-gpu; \
		$(MAKE) ensure-amd-gpu; \
	elif [ "$$HAS_NVIDIA" = "1" ]; then \
		echo "Detected: NVIDIA GPU"; \
		$(MAKE) ensure-nvidia-gpu; \
	elif [ "$$HAS_AMD" = "1" ]; then \
		echo "Detected: AMD GPU"; \
		$(MAKE) ensure-amd-gpu; \
	else \
		echo "No discrete GPU detected via lspci — skipping GPU configuration"; \
		echo "If you have a GPU, ensure pciutils is installed: apt install pciutils"; \
	fi
	@echo "--- GPU Setup Complete ---"
	@echo ""

ensure-nvidia-gpu:
	@echo "Configuring NVIDIA/CUDA..."
	@if ! command -v nvidia-smi > /dev/null 2>&1; then \
		echo "WARNING: nvidia-smi not found — NVIDIA drivers may not be installed."; \
		echo "         Install drivers first: https://docs.nvidia.com/cuda/cuda-installation-guide-linux/"; \
		echo "         Skipping nvidia-container-toolkit setup."; \
	else \
		echo "NVIDIA driver detected: $$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1 || echo unknown)"; \
		if ! command -v nvidia-ctk > /dev/null 2>&1; then \
			echo "Installing nvidia-container-toolkit..."; \
			curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
				| gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg; \
			curl -sL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
				| sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
				| tee /etc/apt/sources.list.d/nvidia-container-toolkit.list; \
			apt-get update -qq && apt-get install -y nvidia-container-toolkit; \
		else \
			echo "nvidia-container-toolkit already installed ($$(nvidia-ctk --version 2>/dev/null | head -1))"; \
		fi; \
		echo "Generating CDI specification at /etc/cdi/nvidia.yaml..."; \
		mkdir -p /etc/cdi; \
		nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml 2>&1; \
		if [ -f /etc/cdi/nvidia.yaml ]; then \
			echo "CDI spec generated: /etc/cdi/nvidia.yaml"; \
		else \
			echo "WARNING: CDI generation failed — check nvidia-ctk output above"; \
		fi; \
	fi

ensure-amd-gpu:
	@echo "Configuring AMD/ROCm..."
	@echo "Loading amdgpu kernel module..."
	@if lsmod | grep -q "^amdgpu"; then \
		echo "amdgpu module already loaded"; \
	else \
		modprobe amdgpu 2>/dev/null && echo "amdgpu module loaded" || \
		echo "WARNING: modprobe amdgpu failed — ROCm kernel driver may not be installed"; \
	fi
	@echo "Checking /dev/kfd..."
	@if [ ! -e /dev/kfd ]; then \
		echo "WARNING: /dev/kfd not present — ROCm kernel driver not loaded."; \
		echo "         Install ROCm: https://rocm.docs.amd.com/projects/install-on-linux/"; \
	else \
		echo "/dev/kfd present"; \
		chmod 660 /dev/kfd 2>/dev/null || true; \
	fi
	@echo "Ensuring render group exists..."
	@if ! getent group render > /dev/null 2>&1; then \
		groupadd render; \
		echo "render group created"; \
	else \
		echo "render group already exists (GID=$$(getent group render | cut -d: -f3))"; \
	fi
	@echo "Setting /dev/dri/renderD* permissions..."
	@if [ -d /dev/dri ]; then \
		chown root:render /dev/dri/renderD* 2>/dev/null || true; \
		chmod 660 /dev/dri/renderD* 2>/dev/null || true; \
		echo "/dev/dri/renderD* owned by root:render (660)"; \
	else \
		echo "WARNING: /dev/dri not present — GPU access in containers will not work"; \
	fi
	@echo "Installing ROCm tools..."
	@if ! command -v rocm-smi > /dev/null 2>&1; then \
		apt-get install -y rocm-smi-lib 2>/dev/null || \
		echo "WARNING: rocm-smi-lib not in apt — install ROCm from: https://rocm.docs.amd.com/projects/install-on-linux/"; \
	else \
		echo "rocm-smi already installed"; \
	fi
	@if ! command -v rocminfo > /dev/null 2>&1; then \
		apt-get install -y rocminfo 2>/dev/null || true; \
	else \
		echo "rocminfo already installed"; \
	fi

ensure-llm-base:
	@echo ""
	@echo "--- LLM Base Image (llm-base:latest) ---"
	@if podman image exists llm-base:latest; then \
		echo "llm-base:latest already exists — skipping"; \
	elif ! podman image exists sage-base-gpu:latest; then \
		echo "sage-base-gpu:latest not found — skipping llm-base build"; \
		echo "(llm-base requires a GPU node; re-run 'make ensure-podman' first)"; \
	else \
		GPU_VENDOR=""; \
		if command -v lspci > /dev/null 2>&1; then \
			lspci 2>/dev/null | grep -iE "VGA|Display|3D" | grep -iq "nvidia" && GPU_VENDOR="nvidia" || true; \
			if [ -z "$$GPU_VENDOR" ]; then \
				lspci 2>/dev/null | grep -iE "VGA|Display|3D" | grep -iE "AMD|ATI|Radeon" > /dev/null 2>&1 && GPU_VENDOR="amd" || true; \
			fi; \
		fi; \
		if [ "$$GPU_VENDOR" = "amd" ]; then \
			echo "Building llm-base:latest for ROCm (this may take ~15 min)..."; \
			podman build --network=host -t llm-base:latest -f $(CURDIR)/Dockerfile.llm-base.rocm $(CURDIR) && \
			echo "llm-base:latest built (ROCm)" || \
			echo "WARNING: llm-base build failed — LLM tasks will need to build llama-cpp-python themselves"; \
		elif [ "$$GPU_VENDOR" = "nvidia" ]; then \
			echo "Building llm-base:latest for CUDA (this may take ~15 min)..."; \
			podman build --network=host -t llm-base:latest -f $(CURDIR)/Dockerfile.llm-base.cuda $(CURDIR) && \
			echo "llm-base:latest built (CUDA)" || \
			echo "WARNING: llm-base build failed — LLM tasks will need to build llama-cpp-python themselves"; \
		else \
			echo "No GPU detected — skipping llm-base build"; \
		fi; \
	fi
	@echo "--- LLM Base Image Done ---"
	@echo ""

ensure-ssh:
	@echo "Configuring OpenSSH server..."
	@if ! command -v sshd > /dev/null 2>&1; then \
		echo "Installing openssh-server..."; \
		apt-get install -y openssh-server; \
	else \
		echo "openssh-server already installed"; \
	fi
	@echo "Enabling and starting ssh service..."
	@systemctl enable ssh 2>/dev/null || systemctl enable sshd 2>/dev/null || true
	@systemctl start ssh 2>/dev/null || systemctl start sshd 2>/dev/null || true
	@echo "SSH status: $$(systemctl is-active ssh 2>/dev/null || systemctl is-active sshd 2>/dev/null || echo unknown)"

check-root:
	@if [ "$$(id -u)" -ne 0 ]; then \
		echo "Error: This target must be run as root"; \
		echo "Please run: sudo make install"; \
		exit 1; \
	fi

stop-if-exists:
	@if systemctl is-active --quiet sagent; then \
		echo "Stopping existing Sagent service..."; \
		systemctl stop sagent; \
	fi

setup-venv:
	@echo "Setting up Python virtual environment (clean)..."
	@$(PYTHON) -m venv $(VENV_DIR)
	@echo "Virtual environment created at $(VENV_DIR)"
	@echo "Installing Python dependencies into virtualenv..."
	$(VENV_PIP) install --upgrade pip
	$(VENV_PIP) install -r $(INSTALL_DIR)/requirements.txt
	@if [ -d $(INSTALL_DIR)/sage_sidecar ]; then \
		echo "Installing sage_sidecar into virtualenv..."; \
		$(VENV_PIP) install $(INSTALL_DIR)/sage_sidecar/; \
	fi
	@echo "Dependencies installed in virtualenv"

clean-install:
	@echo "Cleaning old installation..."
	@rm -rf $(INSTALL_DIR)/sagent $(INSTALL_DIR)/sage_api $(INSTALL_DIR)/sage_sidecar
	@rm -rf $(VENV_DIR)
	@rm -rf $(INSTALL_DIR)/sagent.backup.*
	@find $(INSTALL_DIR) -name "*.pyc" -delete 2>/dev/null || true
	@find $(INSTALL_DIR) -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
	@echo "Old code and venv removed"

create-dirs:
	@echo "Creating directories..."
	@mkdir -p $(INSTALL_DIR)
	@mkdir -p $(LOG_DIR)
	@mkdir -p $$(dirname $(WORKER_ID_FILE))
	@echo "Directories created:"
	@echo "  - $(INSTALL_DIR)"
	@echo "  - $(LOG_DIR)"
	@echo "  - $$(dirname $(WORKER_ID_FILE))"

install-files:
	@echo "Copying Sagent files..."
	@mkdir -p $(INSTALL_DIR)
	@CURRENT_DIR=$$(cd . && pwd) && \
	 TARGET_DIR=$$(cd $(INSTALL_DIR) && pwd) && \
	 if [ "$$CURRENT_DIR" != "$$TARGET_DIR" ]; then \
		if [ -d "sagent" ]; then cp -r sagent $(INSTALL_DIR)/; fi; \
		if [ -d "sage_api" ]; then cp -r sage_api $(INSTALL_DIR)/; fi; \
		if [ -d "../sage_sidecar" ]; then cp -r ../sage_sidecar $(INSTALL_DIR)/; fi; \
		if [ -f requirements.txt ]; then cp requirements.txt $(INSTALL_DIR)/; fi; \
		if [ -f VERSION ]; then cp VERSION $(INSTALL_DIR)/; fi; \
		if [ -f Makefile ]; then cp Makefile $(INSTALL_DIR)/; fi; \
		if [ -f Dockerfile.llm-base.rocm ]; then cp Dockerfile.llm-base.rocm $(INSTALL_DIR)/; fi; \
		if [ -f Dockerfile.llm-base.cuda ]; then cp Dockerfile.llm-base.cuda $(INSTALL_DIR)/; fi; \
	 else \
		echo "Already in $(INSTALL_DIR), skipping copy"; \
	 fi
	@chmod 755 $(INSTALL_DIR)
	@echo "Files copied to $(INSTALL_DIR)"

install-service:
	@echo "Installing systemd service..."
	@sed -e 's|/usr/bin/python3|$(VENV_PYTHON)|g' \
	     -e 's|{{SAGE_SERVER_URL}}|$(SAGE_SERVER_URL)|g' \
	     -e 's|{{SAGE_STORE_URL}}|$(SAGE_STORE_URL)|g' \
	     sagent.service > $(SERVICE_FILE)
	@echo "Configuring journald namespace (7-day retention)..."
	@printf '[Journal]\nMaxRetentionSec=7day\n' > /etc/systemd/journald@sagent.conf
	@systemctl daemon-reload
	@systemctl enable sagent
	@echo "Restarting Sagent service..."
	@systemctl restart sagent
	@sleep 5
	@systemctl is-active sagent --quiet && echo "Sagent is running" || echo "Sagent is starting (check: journalctl -u sagent -f)"

upgrade: check-root check-installed check-server-url
	@echo "=========================================="
	@echo "Upgrading Sagent from Sage Server"
	@echo "=========================================="
	@echo ""
	@echo "Step 1: Stopping Sagent service..."
	@systemctl stop sagent
	@echo "Service stopped"
	@echo ""
	@echo "Step 2: Downloading latest version from $(UPGRADE_URL)..."
	@rm -rf $(TEMP_UPGRADE_DIR)
	@mkdir -p $(TEMP_UPGRADE_DIR)
	@if command -v wget > /dev/null; then \
		wget -q $(UPGRADE_URL) -O $(TEMP_UPGRADE_DIR)/sagent.tar.gz || \
		(echo "Error: Failed to download sagent package"; exit 1); \
	elif command -v curl > /dev/null; then \
		curl -s $(UPGRADE_URL) -o $(TEMP_UPGRADE_DIR)/sagent.tar.gz || \
		(echo "Error: Failed to download sagent package"; exit 1); \
	else \
		echo "Error: Neither wget nor curl is available"; \
		exit 1; \
	fi
	@echo "Download complete"
	@echo ""
	@echo "Step 3: Extracting package..."
	@cd $(TEMP_UPGRADE_DIR) && tar -xzf sagent.tar.gz
	@echo "Extraction complete"
	@echo ""
	@echo "Step 4: Backing up current installation..."
	@if [ -d $(INSTALL_DIR)/sagent ]; then \
		cp -r $(INSTALL_DIR)/sagent $(INSTALL_DIR)/sagent.backup.$$(date +%Y%m%d_%H%M%S); \
		echo "Backup created"; \
	fi
	@echo ""
	@echo "Step 5: Installing new version..."
	@rm -rf $(INSTALL_DIR)/sagent $(INSTALL_DIR)/sage_api $(INSTALL_DIR)/sage_sidecar
	@cp -r $(TEMP_UPGRADE_DIR)/sagent $(INSTALL_DIR)/
	@if [ -d "$(TEMP_UPGRADE_DIR)/sage_api" ]; then \
		cp -r $(TEMP_UPGRADE_DIR)/sage_api $(INSTALL_DIR)/; \
	fi
	@if [ -d "$(TEMP_UPGRADE_DIR)/sage_sidecar" ]; then \
		cp -r $(TEMP_UPGRADE_DIR)/sage_sidecar $(INSTALL_DIR)/; \
	fi
	@cp $(TEMP_UPGRADE_DIR)/requirements.txt $(INSTALL_DIR)/
	@cp $(TEMP_UPGRADE_DIR)/VERSION $(INSTALL_DIR)/
	@if [ -f "$(TEMP_UPGRADE_DIR)/Makefile" ]; then \
		cp $(TEMP_UPGRADE_DIR)/Makefile $(INSTALL_DIR)/; \
	fi
	@if [ -f "$(TEMP_UPGRADE_DIR)/Dockerfile.llm-base.rocm" ]; then \
		cp $(TEMP_UPGRADE_DIR)/Dockerfile.llm-base.rocm $(INSTALL_DIR)/; \
	fi
	@if [ -f "$(TEMP_UPGRADE_DIR)/Dockerfile.llm-base.cuda" ]; then \
		cp $(TEMP_UPGRADE_DIR)/Dockerfile.llm-base.cuda $(INSTALL_DIR)/; \
	fi
	@echo "Files updated"
	@echo ""
	@echo "Step 6: Updating Python dependencies..."
	@$(VENV_PIP) install --upgrade pip > /dev/null
	@$(VENV_PIP) install -r $(INSTALL_DIR)/requirements.txt > /dev/null
	@if [ -d $(INSTALL_DIR)/sage_sidecar ]; then \
		$(VENV_PIP) install $(INSTALL_DIR)/sage_sidecar/ > /dev/null; \
	fi
	@echo "Dependencies updated"
	@echo ""
	@echo "Step 7: Updating systemd service..."
	@sed -e 's|/usr/bin/python3|$(VENV_PYTHON)|g' \
	     -e 's|{{SAGE_SERVER_URL}}|$(SAGE_SERVER_URL)|g' \
	     -e 's|{{SAGE_STORE_URL}}|$(SAGE_STORE_URL)|g' \
	     $(TEMP_UPGRADE_DIR)/sagent.service > $(SERVICE_FILE)
	@systemctl daemon-reload
	@echo "Service file updated"
	@echo ""
	@echo "Step 8: Cleaning up..."
	@rm -rf $(TEMP_UPGRADE_DIR)
	@echo "Cleanup complete"
	@echo ""
	@echo "Step 9: Starting Sagent service..."
	@systemctl start sagent
	@sleep 5
	@systemctl is-active sagent --quiet && echo "Sagent is running" || echo "Sagent is starting (check: journalctl -u sagent -f)"
	@echo ""
	@echo "Step 10: Ensuring llm-base:latest image..."
	@if podman image exists llm-base:latest; then \
		echo "llm-base:latest already present — skipping"; \
	elif [ -f "$(INSTALL_DIR)/Dockerfile.llm-base.rocm" ] || [ -f "$(INSTALL_DIR)/Dockerfile.llm-base.cuda" ]; then \
		echo "Building llm-base:latest in background (see /tmp/llm-base-build.log)"; \
		nohup $(MAKE) -C $(INSTALL_DIR) ensure-llm-base > /tmp/llm-base-build.log 2>&1 & \
	else \
		echo "No Dockerfile.llm-base.* found — skipping"; \
	fi
	@echo ""
	@echo "=========================================="
	@echo "Sagent upgrade complete!"
	@echo "=========================================="
	@echo "Check logs: tail -f $(LOG_DIR)/sagent.log"
	@echo "Service status: systemctl status sagent"
	@echo "llm-base build log: tail -f /tmp/llm-base-build.log"
	@echo "Rollback: If issues occur, backups are in $(INSTALL_DIR)/sagent.backup.*"
	@echo "=========================================="

check-installed:
	@if [ ! -d $(INSTALL_DIR) ]; then \
		echo "Error: Sagent is not installed at $(INSTALL_DIR)"; \
		echo "Please run 'sudo make install' first"; \
		exit 1; \
	fi

check-server-url:
	@if [ -z "$(SAGE_SERVER_URL)" ]; then \
		echo "Error: SAGE_SERVER_URL is not set."; \
		echo "Pass it explicitly, e.g.:"; \
		echo "  sudo make upgrade SAGE_SERVER_URL=http://sage.lan:54321"; \
		exit 1; \
	fi

uninstall: check-root
	@echo "Stopping and disabling Sagent service..."
	@systemctl stop sagent 2>/dev/null || true
	@systemctl disable sagent 2>/dev/null || true
	@echo "Removing service file..."
	@rm -f $(SERVICE_FILE)
	@systemctl daemon-reload
	@echo "Removing installation files..."
	@rm -rf $(INSTALL_DIR)
	@echo ""
	@echo "Sagent has been uninstalled."
	@echo ""
	@echo "Note: Logs and worker ID are preserved in /etc/sage"
	@echo "To remove them completely, run:"
	@echo "  sudo rm -rf /etc/sage"

start: check-root
	@echo "Starting Sagent service..."
	@systemctl start sagent
	@systemctl status sagent --no-pager

stop: check-root
	@echo "Stopping Sagent service..."
	@systemctl stop sagent
	@echo "Sagent stopped"

restart: check-root
	@echo "Restarting Sagent service..."
	@systemctl restart sagent
	@systemctl status sagent --no-pager

status:
	@systemctl status sagent --no-pager

logs:
	@echo "Following Sagent logs (Ctrl+C to exit)..."
	@if [ -f $(LOG_DIR)/sagent.log ]; then \
		tail -f $(LOG_DIR)/sagent.log; \
	else \
		echo "Log file not found. Showing systemd journal:"; \
		journalctl --namespace=sagent -u sagent -f; \
	fi

version:
	@if [ -f $(INSTALL_DIR)/VERSION ]; then \
		echo "Installed Sagent version: $$(cat $(INSTALL_DIR)/VERSION)"; \
	elif [ -f VERSION ]; then \
		echo "Sagent version (not installed): $$(cat VERSION)"; \
	else \
		echo "Version file not found"; \
	fi

clean:
	@echo "Cleaning Python cache files..."
	@find sagent -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find sagent -type f -name "*.pyc" -delete 2>/dev/null || true
	@find sagent -type f -name "*.pyo" -delete 2>/dev/null || true
	@echo "Clean complete"

