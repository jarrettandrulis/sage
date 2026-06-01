.PHONY: deploy list chat search help

# Optional: override port with `make deploy PORT=8081`
PORT_ARG := $(if $(PORT),--port $(PORT),)

help:
	@echo "Targets:"
	@echo "  make deploy                   - Interactively deploy a curated model"
	@echo "  make deploy PORT=8081         - Same, but use port 8081 instead of 8080"
	@echo "  make list                     - List curated models from GGUF_MODELS.md"
	@echo "  make search Q=qwen            - Search bartowski/unsloth for GGUF repos"
	@echo "  make search Q=qwen PORT=8081  - Same, plus specify port"
	@echo "  make chat                     - Run local chat UI (http://localhost:8090)"

deploy:
	@python3 deploy.py $(PORT_ARG)

list:
	@python3 deploy.py --list

search:
	@python3 deploy.py --search "$(Q)" $(PORT_ARG)

chat:
	@python3 chat.py
