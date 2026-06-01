# Service Discovery (mDNS)

Sage uses mDNS via Zeroconf so agents and the CLI can locate the server
without hardcoded URLs. The defaults work on a single LAN; the env vars below
let you carve out multi-cluster setups or fall back to explicit URLs when
multicast isn't available.

## Service types

| Service                   | Component   | Port  |
| ------------------------- | ----------- | ----- |
| `_sage._tcp.local.`       | sage-server | 54321 |
| `_sage-store._tcp.local.` | sage-store  | 54322 |
| `_sage-p2p._tcp.local.`   | sagent (P2P chunk peers) | per-node |

## TXT records

Both server and store advertise:

| Key          | Meaning                                                         |
| ------------ | --------------------------------------------------------------- |
| `version`    | Service protocol version (`1.0`).                               |
| `cluster_id` | Cluster identifier — `$SAGE_CLUSTER_ID` or `host-<hostname>`.   |
| `cert_fp`    | `sha256:<hex>` of the cluster CA when `$SAGE_TLS_CA_PATH` is set. Used for TLS TOFU pinning. |

## Address advertisement

By default, the announcer registers the service on **every routable IPv4**
the host owns (excluding loopback and link-local). This means multi-NIC and
VLAN hosts are reachable on every interface, not just the default gateway.

To pin to a single address, set:

```sh
export ADVERTISE_IP=192.0.2.10
```

For air-gapped hosts where the kernel's default route doesn't reach the
public internet, set:

```sh
export SAGE_LAN_PROBE_IP=192.0.2.1   # any reachable IP on the LAN
```

## Client behaviour

Resolution order in the CLI and sagent:

1. `SAGE_SERVER_URL` / `SAGE_STORE_URL` (most explicit; no validation).
2. `~/.sage/config` `SAGE_SERVER_URL=…` / `SAGE_STORE_URL=…`.
3. mDNS browse with two short passes (multicast is lossy). Every candidate is
   hit at `/health` before being returned, and if `$SAGE_CLUSTER_ID` is set,
   candidates whose `cluster_id` differs are rejected.
4. `http://localhost:<port>` as last-ditch fallback, validated against
   `/health`.

When a `cert_fp` TXT is present, sagent's `bootstrap_tls()` helper downloads
`/ca.pem` over plain HTTP and refuses to pin it unless the fingerprint
matches — a TOFU defense against rogue `_sage._tcp.local.` announcers on the
same LAN.

## Cleanup

Both server and store unregister their services on `SIGINT`/`SIGTERM`. Stale
records eventually time out, but graceful shutdown is faster.
