# Sage

Sage is a distributed compute network for running containerized ML workloads,
batch jobs, and pipelines across private clusters. It schedules
tasks by resource fit (CPU/RAM/GPU type/VRAM), passes through GPUs (NVIDIA,
AMD, Intel, Apple/UTM), survives node restarts mid-task, and stores artifacts
and logs centrally.

The intended deployment shape is a few machines on a LAN — one runs the
coordinator + artifact store, the rest run an agent and accept tasks. Auto-
discovery is mDNS, so the worker side is one `curl | bash` away from being a
working node.

## Components

| Name            | Port  | Role                                                         |
| --------------- | ----- | ------------------------------------------------------------ |
| **sage-server** | 54321 | REST API, scheduler, workflow DAG, secrets, mDNS announcer.  |
| **sage-store**  | 54322 | Artifact + log storage, chunk manifests for P2P.             |
| **sagent**      | —     | Per-node agent. Polls for tasks, runs them in Podman.        |
| **sage-cli**    | —     | `sage` command for deploying, inspecting, log tailing.       |
| **sage-llm**    | —     | Bundled deployer for llama.cpp GGUF models + research stack. |

## Quick start

You need Python 3.10+, Podman or Docker, and PostgreSQL. On macOS, install
Podman from `brew install podman` and run `podman machine init && podman
machine start` before continuing.

### Run the coordinator locally (one box)

```sh
cp .env.example .env       # set POSTGRES_PASSWORD (openssl rand -hex 24)
make run-local-container   # boots Postgres + sage-server + sage-store
```

The server is at `http://localhost:54321` and the store is at
`http://localhost:54322`. To stop: `make stop`.

### Add a worker (any other LAN box)

For an interactive runbook covering Ubuntu Server, SSH, worker install, and
optional AMD/ROCm setup:

```sh
sage setup
```

The direct worker install path is:

```sh
curl -fsSL http://<server-host>:54321/install | sudo -E bash
```

This installs sagent under `/opt/sagent`, registers a systemd unit, and lets
it find the server via mDNS. To override discovery on a quiet network, set
`SAGE_SERVER_URL` and `SAGE_STORE_URL` before running the install.

### Submit a task

```sh
sage init my-project      # or: mkdir my-project && cd my-project && sage init
cd my-project
sage run                  # local smoke test
sage build
sage deploy
sage task list
sage logs <task-id>
```

`MANIFEST.json` declares the resources a task needs and the container image
to run; see `USING_SAGE.md` for the format.

### Deploy a local LLM

```sh
make llm-deploy            # interactive picker from sage_llm/GGUF_MODELS.md
make llm-chat              # browser chat on :8090, finds running models
```

Everything in `sage_llm/` builds standard Sage tasks, so the same `sage
deploy` machinery applies.

## Public LAN? Enable hardening before exposing past localhost

Auth, bind address, and TLS are all opt-in env vars so existing clusters keep
working until you flip them. The minimum to put this on a routable network:

```sh
export SAGE_AUTH_TOKEN=$(openssl rand -hex 32)   # require bearer token
echo "$SAGE_AUTH_TOKEN" > ~/.sage/auth.token     # let local sagent + CLI use it
chmod 600 ~/.sage/auth.token
```

For TLS, point a Caddy/nginx reverse proxy at `127.0.0.1:54321` (set
`SAGE_TLS_PROXY=1` so the server binds loopback only), then set
`SAGE_TLS_CA_PATH=/path/to/ca.pem` so `/ca.pem` and the mDNS `cert_fp` TXT
record let agents TOFU-pin the cluster CA. See `SECURITY.md` for the full
walk-through and threat model.

## Repo layout

```
sage_server/   coordinator (aiohttp + asyncpg)
sage_store/   artifact + log storage (aiohttp + aiofiles)
sagent/        per-node agent (Python daemon + Podman launcher)
sage_cli/      `sage` command (Click)
sage_api/      shared client/server spec (YAML → generated clients)
sage_llm/      llama.cpp + research-agent deployer (interactive `make llm-deploy`)
sage_script/   .sage script runtime (legacy, smaller surface)
sage_packager/ build .pyz artefacts for offline install
scripts/       infra/install scripts (deploy-infra, setup_postgres, …)
deployments/   per-host deployment manifests (example.yaml is the template)
```

## Development

```sh
make build            # reconcile requirements across components and run tests
./check.sh            # black + flake8 + mypy + pytest, per component
./check.sh --release  # stricter, used in CI
make build-sagent     # build a versioned sagent tarball under sage_server/packages/
make install-cli      # install the `sage` CLI globally
```

The pre-commit hook runs `./check.sh`.

## Documentation

- `USING_SAGE.md` — task author's guide; what `MANIFEST.json` accepts, what's
  in the container at runtime, working examples.
- `USING_SAGE_OVERVIEW.md` — env vars + paths injected into every task.
- `USING_SAGE_STORE.md` — artifact storage endpoints.
- `WORKFLOWS.md` — DAG dependencies and master tasks.
- `SIDECAR_API.md` — the per-task HTTP API at `127.0.0.1:54323`.
- `API_DOCUMENTATION.md` — REST surface auto-generated from `sage_api/specs/`.
- `DISCOVERY.md` — mDNS service shape and the cluster_id/cert_fp TXT records.
- `SECURITY.md` — threat model, auth + TLS bootstrap, secure deployment.
- `DEVELOPMENT.md` — contributor commands, architecture notes, and local
  conventions.
- `sage_server/README.md`, `sagent/README.md` — per-component internals.

## License

See `LICENSE`.
