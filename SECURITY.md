# Security

Sage was built for private clusters — multiple machines on a trusted LAN, no
public IP. The defaults reflect that: no auth, no TLS, mDNS announcing on all
interfaces. This document is honest about what that means and tells you what
to flip on before exposing anything beyond `127.0.0.1`.

## Threat model

**In scope.** A hostile process or user on a machine that can reach the LAN.
Examples: a guest device on your Wi-Fi network, a compromised IoT device, a
malicious task submitted by someone with API access.

**Out of scope.** A privileged attacker on the same host as the server (they
can read the database directly), supply-chain attacks against your Python
deps, and side-channel attacks on the postgres host.

## Default posture (out of the box)

* **No authentication.** Every endpoint on `sage-server` (port 54321) and
  `sage-store` (port 54322) is open. Anyone reachable on the LAN can submit
  jobs, read secrets, fetch artifacts, cancel tasks, or trigger a node
  reboot/upgrade.
* **Plain HTTP everywhere.** Server, store, sidecar, CLI, and WebSocket all
  use TCP without TLS.
* **mDNS announces on every IPv4 interface.** Includes Docker bridges and
  VPN tunnels unless you set `ADVERTISE_IP`.

This is fine on a trusted LAN you control. It is **not** fine on a Wi-Fi
network with guests, a co-working space, or a VPS.

## Hardening (opt-in, in order of impact)

### 1. Turn on bearer-token auth

```sh
# On the server host
export SAGE_AUTH_TOKEN=$(openssl rand -hex 32)
# Persist it for sagent and the CLI on the same box:
install -m 600 /dev/stdin ~/.sage/auth.token <<< "$SAGE_AUTH_TOKEN"
```

Once `SAGE_AUTH_TOKEN` is set in the server's environment, every request
must carry `Authorization: Bearer <token>` or it is rejected `401`. The CLI
and sagent read the token from `$SAGE_AUTH_TOKEN` or `~/.sage/auth.token`
automatically.

Endpoints that stay open even with auth enabled (intentional, for
bootstrap): `GET /health`, `GET /install`, `GET /ca.pem`, and any
`OPTIONS` preflight. Everything else is closed.

### 2. Bind to loopback when behind a reverse proxy

```sh
export SAGE_BIND_ADDR=127.0.0.1     # explicit
# or, the more common convention:
export SAGE_TLS_PROXY=1             # implies 127.0.0.1 unless SAGE_BIND_ADDR overrides
```

The default `0.0.0.0` is kept for back-compat. Setting `SAGE_TLS_PROXY=1`
makes both sage-server and sage-store bind to `127.0.0.1` so a Caddy/nginx
reverse proxy on the same host is the only public face.

### 3. Enable TLS with TOFU pinning

Sage does not terminate TLS itself. Put Caddy or nginx in front of
`127.0.0.1:54321` / `127.0.0.1:54322` and point the server at its CA so new
clients can pin it:

```sh
export SAGE_TLS_CA_PATH=/etc/caddy/pki/authorities/local/root.crt
```

With that set:

* `GET /ca.pem` returns the cert (404 otherwise).
* The mDNS TXT record adds `cert_fp=sha256:<hex>` so clients can verify the
  cert they download against the fingerprint they discovered.
* sagent's `bootstrap_tls(server_url, expected_fp=...)` downloads `/ca.pem`,
  verifies the fingerprint, and atomically writes `~/.sage/ca.pem` so all
  subsequent `requests` calls verify against the pinned root.
* `sage-cli` does the same lookup automatically — both the CLI and the
  agent will then refuse a server whose cert chain doesn't match.

A minimal Caddy config:

```caddyfile
{
  local_certs
  storage file_system /var/lib/sage/caddy
}
sage.lan:443 {
  tls internal
  reverse_proxy 127.0.0.1:54321
}
sage-store.lan:443 {
  tls internal
  reverse_proxy 127.0.0.1:54322
}
```

Operators can install the Caddy local root on their dev laptops once
(`sudo caddy trust`) for browser or CLI trust. Sagent boxes never need the
manual trust step because they fetch `/ca.pem` via TOFU.

### 4. Pin a cluster identifier (multi-cluster LANs)

If more than one Sage cluster lives on the same LAN — common when migrating
or testing — set:

```sh
export SAGE_CLUSTER_ID=production
```

on every server, agent, and CLI. mDNS advertises it as a TXT record, and
clients refuse to register with a server whose `cluster_id` doesn't match.
Without it, the agent will register with whichever cluster answers first.

### 5. Don't ship default credentials

`POSTGRES_PASSWORD`, `DATABASE_URL`, and `SAGE_DB_PASS` no longer have
shipped defaults: the server refuses to boot without an explicit value, the
hub installer generates a random one, and docker-compose requires it from
`.env`.

## What's still exploitable even with auth on

A few audit-Critical issues remain on the public roadmap:

* **`--network host` for sagent task containers** lets a task author with a
  valid token read other tasks' state and bind any host port. Mitigation:
  only grant tokens to people you'd give shell access to.
* **`mDNS server impersonation** can be detected only after a client has
  pinned a `cert_fp` via TLS — until you enable TLS, a hostile LAN node
  advertising `_sage._tcp.local.` will still get accepted on first contact
  (then sagent's `cluster_id` filter helps, but only if you set
  `SAGE_CLUSTER_ID` on both sides).
* **`/upload-sagent` and `/upload-cli`** are auth-gated now but the uploaded
  tarball is not signed; agents fetching it later trust whatever's on the
  server's disk. Plan: package signing.

## Reporting a vulnerability

Use GitHub private vulnerability reporting if it is enabled for the
repository. If it is not enabled, open a minimal public issue asking for a
private disclosure channel and avoid posting exploit details until a
maintainer responds.
