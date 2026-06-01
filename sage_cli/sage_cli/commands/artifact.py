"""`sage artifact` command group — upload / get / list / delete files in Sage Store."""

import os
from pathlib import Path

import click
import requests

from sage_cli import ui
from sage_cli.discovery import discover_store


def register(cli) -> None:
    @cli.group()
    def artifact():
        """Manage artifacts in Sage Store."""
        pass

    @artifact.command(name="upload")
    @click.argument("path", type=click.Path(exists=True))
    @click.option("--store", help="Sage Store URL")
    @click.option("--sub-dir", help="Subdirectory to store artifact in")
    def artifact_upload(path, store, sub_dir):
        """Upload a file to Sage Store (supports large files)."""
        if not store:
            store = discover_store()
            if not store:
                click.echo("Error: Could not discover Sage Store.")
                return

        file_path = Path(path)
        filename = file_path.name

        click.echo(f"Uploading {filename} to {store}...")

        try:
            # We construct the URL with sub_dir query param to ensure it's handled correctly
            # even if multipart ordering is weird (though requests usually orders files last).
            url = f"{store}/artifacts/upload"
            params = {}
            if sub_dir:
                params["sub_dir"] = sub_dir

            with open(file_path, "rb") as f:
                # We use 'files' with a tuple (filename, fileobj) to stream via multipart
                files = {"file": (filename, f)}

                # Since requests streams the upload from the file object, this handles large files
                # as long as the server (aiohttp) consumes it as a stream (which we just enabled).
                r = requests.post(url, files=files, params=params)

            if r.status_code == 200:
                data = r.json()
                click.echo(f"Upload successful!")
                click.echo(f"Path: {data.get('path')}")
                click.echo(f"URL:  {data.get('url')}")
            else:
                ui.error(f"Upload failed: {r.status_code} - {r.text}")

        except Exception as e:
            ui.error(f"Error during upload: {e}")

    @artifact.command(name="get")
    @click.argument("path")
    @click.argument("out", required=False)
    @click.option("--store", help="Sage Store URL")
    def artifact_get(path, out, store):
        """Download an artifact from Sage Store."""
        if not store:
            store = discover_store()
            if not store:
                ui.error("Could not discover Sage Store.")
                return

        # If out is not provided, use the filename from the path
        if not out:
            out_path = Path.cwd() / Path(path).name
        else:
            out_path = Path(out)
            if out_path.is_dir():
                out_path = out_path / Path(path).name

        # The endpoint is /artifacts/download/{path}
        url_path = path.lstrip("/")
        url = f"{store.rstrip('/')}/artifacts/download/{url_path}"

        try:
            click.echo(f"Downloading {ui.bold(path)} from {ui.dim(store)}...")

            # Use streaming to handle large files
            with requests.get(url, stream=True, timeout=30) as r:
                if r.status_code == 200:
                    total_size = int(r.headers.get("content-length", 0))

                    # Ensure destination directory exists
                    out_path.parent.mkdir(parents=True, exist_ok=True)

                    with open(out_path, "wb") as f:
                        if total_size > 0:
                            with ui.progress_bar(
                                length=total_size, label="Downloading"
                            ) as bar:
                                for chunk in r.iter_content(chunk_size=8192):
                                    if chunk:
                                        f.write(chunk)
                                        bar.update(len(chunk))
                        else:
                            for chunk in r.iter_content(chunk_size=8192):
                                if chunk:
                                    f.write(chunk)

                    ui.success(f"Successfully downloaded to {out_path}")
                elif r.status_code == 404:
                    ui.error(f"Artifact not found: {path}")
                else:
                    ui.error(f"Download failed: {r.status_code} - {r.text}")

        except Exception as e:
            ui.error(f"Error during download: {e}")

    @artifact.command(name="list")
    @click.option("--store", help="Sage Store URL")
    @click.option("--prefix", default="", help="Filter by path prefix")
    @click.option(
        "--limit",
        default=1000,
        type=int,
        help="Max entries to return. 0 for unlimited (slow on large stores).",
    )
    def artifact_list(store, prefix, limit):
        """List artifacts in Sage Store."""
        if not store:
            ui.info("Discovering Sage Store...")
            store = discover_store()
            if not store:
                ui.error("Could not discover Sage Store.")
                return

        try:
            r = requests.get(
                f"{store}/artifacts/list",
                params={"prefix": prefix, "limit": limit},
                timeout=60,
            )
            if r.status_code == 200:
                data = r.json()
                files = data.get("files", [])
                truncated = data.get("truncated", False)

                if not files:
                    ui.info("No artifacts found.")
                    return

                title = f"Artifacts in Store ({len(files)} files"
                if truncated:
                    title += f", capped at --limit {limit}"
                title += ")"
                ui.header(title)

                total_size = 0
                for f in files:
                    name = f.get("name", "unknown")
                    size = f.get("size", 0)
                    total_size += size

                    # Format size
                    if size > 1e9:
                        size_str = f"{size/1e9:.1f}GB"
                    elif size > 1e6:
                        size_str = f"{size/1e6:.1f}MB"
                    elif size > 1e3:
                        size_str = f"{size/1e3:.1f}KB"
                    else:
                        size_str = f"{size}B"

                    click.echo(f"  {size_str:>10}  {name}")

                click.echo()
                click.echo(f"Total: {total_size/1e9:.2f} GB")
            else:
                ui.error(f"Failed to list artifacts: {r.status_code}")
        except Exception as e:
            ui.error(f"Error listing artifacts: {e}")

    @artifact.command(name="delete")
    @click.argument("path")
    @click.option("--store", help="Sage Store URL")
    @click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
    def artifact_delete(path, store, yes):
        """Delete an artifact from Sage Store."""
        if not store:
            store = discover_store()
            if not store:
                ui.error("Could not discover Sage Store.")
                return

        if not yes:
            if not click.confirm(f"Delete artifact '{path}' from store?"):
                click.echo("Aborted.")
                return

        try:
            url_path = path.lstrip("/")
            r = requests.delete(f"{store.rstrip('/')}/artifacts/{url_path}", timeout=10)
            if r.status_code == 200:
                ui.success(f"Deleted artifact: {path}")
            elif r.status_code == 404:
                ui.error(f"Artifact not found: {path}")
            else:
                ui.error(f"Delete failed: {r.status_code} - {r.text}")
        except Exception as e:
            ui.error(f"Error deleting artifact: {e}")

    # =========================================================================
    # Schedule / Cron Commands
    # =========================================================================
