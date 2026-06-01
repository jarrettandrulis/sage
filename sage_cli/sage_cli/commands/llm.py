"""`sage llm` command group — bridge to the sage_llm subdirectory.

Locates sage_llm via $SAGE_LLM_DIR or the repo-root sibling, then shells
out. sage_llm carries its own deps (huggingface_hub) and runs as plain
scripts; this group is intentionally a thin wrapper.
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

import click


def _resolve_sage_llm_dir() -> Optional[Path]:
    env = os.environ.get("SAGE_LLM_DIR")
    if env:
        p = Path(env).expanduser()
        return p if (p / "deploy.py").is_file() else None
    # sage_cli/sage_cli/commands/llm.py → repo root is .parent x 4
    repo_root = Path(__file__).resolve().parents[3]
    candidate = repo_root / "sage_llm"
    return candidate if (candidate / "deploy.py").is_file() else None


def _invoke(script: str, *args: str) -> int:
    llm_dir = _resolve_sage_llm_dir()
    if llm_dir is None:
        click.echo(
            "sage_llm/ not found. Set SAGE_LLM_DIR or run from a Sage checkout "
            "that includes the sage_llm/ subdirectory.",
            err=True,
        )
        return 2
    script_path = llm_dir / script
    if not script_path.is_file():
        click.echo(f"sage_llm/{script} not found at {script_path}", err=True)
        return 2
    return subprocess.call([sys.executable, str(script_path), *args], cwd=str(llm_dir))


def register(cli) -> None:
    @cli.group()
    def llm():
        """Deploy and chat with open-weight LLMs on this Sage cluster."""

    @llm.command(name="deploy")
    @click.option(
        "--port", type=int, help="Host port for the llama.cpp OpenAI endpoint"
    )
    @click.option("--repo", help="HuggingFace GGUF repo (skips curated picker)")
    @click.option("--quant", help="Quantization tag e.g. Q5_K_M (use with --repo)")
    def llm_deploy(port, repo, quant):
        """Interactive picker; deploys a llama.cpp model as a Sage task."""
        args: list = []
        if port:
            args += ["--port", str(port)]
        if repo:
            args += ["--repo", repo]
        if quant:
            args += ["--quant", quant]
        sys.exit(_invoke("deploy.py", *args))

    @llm.command(name="list")
    def llm_list():
        """Print the curated GGUF model registry."""
        sys.exit(_invoke("deploy.py", "--list"))

    @llm.command(name="search")
    @click.argument("query")
    @click.option("--port", type=int)
    def llm_search(query, port):
        """Live-search bartowski/unsloth GGUF repos on HuggingFace."""
        args = ["--search", query]
        if port:
            args += ["--port", str(port)]
        sys.exit(_invoke("deploy.py", *args))

    @llm.command(name="chat")
    def llm_chat():
        """Launch the local chat UI (http://localhost:8090)."""
        sys.exit(_invoke("chat.py"))
