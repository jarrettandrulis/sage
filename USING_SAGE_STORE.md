# Using Sage Store

Sage Store is the artifact and log storage service for the Sage network. It runs on port 54322 and provides HTTP APIs for uploading, downloading, and listing files.

## Environment Variables

Inside a task container, these are available automatically:

- `SAGE_STORE_URL` -- Base URL of the Sage Store (e.g., `http://192.168.1.10:54322`)
- `SAGE_TASK_ID` -- Your task's unique ID (useful for organizing artifacts by task)

## Automatic Artifact Upload

Anything placed in `/app/artifacts/` during task execution is automatically uploaded to Sage Store when the task finishes. This is the simplest way to save output:

```python
import os, json

os.makedirs("/app/artifacts", exist_ok=True)

# Save a model
torch.save(model.state_dict(), "/app/artifacts/model.pt")

# Save metrics
with open("/app/artifacts/metrics.json", "w") as f:
    json.dump({"accuracy": 0.95, "loss": 0.05}, f)
```

Files are uploaded to `tasks/{task_id}/` in the store.

## Manual Upload (via API)

For intermediate checkpoints or large files during execution, upload directly:

```python
import os, requests

store = os.environ["SAGE_STORE_URL"]
task_id = os.environ["SAGE_TASK_ID"]

def upload_artifact(local_path, sub_dir=None):
    """Upload a file to Sage Store."""
    url = f"{store}/artifact/upload"
    sub = sub_dir or f"tasks/{task_id}"
    with open(local_path, "rb") as f:
        r = requests.post(url, files={"file": f}, data={"sub_dir": sub})
        r.raise_for_status()
        return r.json()["url"]

# Upload a checkpoint
url = upload_artifact("checkpoint_epoch10.pt", sub_dir=f"checkpoints/{task_id}")
print(f"Uploaded to: {url}")
```

## Downloading Artifacts

### Simple Download

```python
def download_artifact(remote_path, local_path):
    """Download a file from Sage Store."""
    store = os.environ["SAGE_STORE_URL"]
    r = requests.get(f"{store}/artifact/download/{remote_path}")
    r.raise_for_status()
    with open(local_path, "wb") as f:
        f.write(r.content)
```

### Streaming Download (for large files, 100GB+)

```python
def download_large(remote_path, local_path):
    """Stream a large artifact without loading it all into memory."""
    store = os.environ["SAGE_STORE_URL"]
    url = f"{store}/artifact/download/{remote_path}"
    with requests.get(url, stream=True) as r:
        r.raise_for_status()
        with open(local_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):  # 1MB chunks
                f.write(chunk)
```

The store supports HTTP Range headers for resumable downloads.

## Listing Artifacts

```python
r = requests.get(f"{store}/artifact/list", params={"prefix": f"tasks/{task_id}"})
files = r.json()["files"]
for f in files:
    print(f)
```

## Task Logs

Task execution logs are streamed to the store automatically by sagent. You can read them:

```python
# Get full task log
r = requests.get(f"{store}/logs/{task_id}")
print(r.text)
```

### Log Append (internal, used by sagent)

```
POST /log/{task_id}/append
Content-Type: text/plain

<raw log text>
```

## API Reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/artifact/upload` | POST | Upload file (multipart/form-data). Fields: `file`, `sub_dir` |
| `/artifact/download/{path}` | GET | Download a file. Supports Range headers. |
| `/artifact/list` | GET | List artifacts. Query: `prefix` or `sub_dir` |
| `/artifact/{path}` | DELETE | Delete an artifact |
| `/artifact/manifest/{path}` | GET | Get chunk hashes for P2P distribution |
| `/log/{task_id}/append` | POST | Append raw text to task log |
| `/log/{task_id}` | GET | Read full task log |
| `/health` | GET | Store health (disk usage, artifact count) |

## Best Practices

- **Use `/app/artifacts/` for final outputs** -- they're auto-uploaded, no code needed.
- **Use manual upload for checkpoints** -- upload periodically during long training runs so progress isn't lost on failure.
- **Use `sub_dir` to organize** -- prevents filename collisions between tasks/projects.
- **Stream large files** -- use `stream=True` with `iter_content()` for files over ~100MB.
- **P2P distribution** -- large artifacts shared across nodes benefit from Sage's BitTorrent-style chunk distribution (automatic when multiple nodes need the same artifact).
