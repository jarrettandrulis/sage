# Sage P2P Artifact Distribution

Sage supports Peer-to-Peer (P2P) distribution of large artifacts (datasets, model weights) between agents. This significantly reduces central store bandwidth and improves cluster scalability.

## How it works

1. **Chunking**: When an artifact is uploaded, it is logically divided into 1MB chunks.
2. **Manifests**: Sage Store provides an artifact manifest containing the SHA256 hashes of all chunks.
3. **Discovery**: Sagent nodes announce their P2P capabilities via mDNS (`_sage-p2p._tcp.local.`).
4. **Swarm Tracking**: The Sage Server tracks which agents have which chunks in its database.
5. **Distribution**: When an agent needs an artifact, it tries to download chunks from available peers first before falling back to the central store.

## Configuration

P2P is enabled by default in Sagent. The following defaults are used:
- **P2P Port**: `54324`
- **Chunk Size**: `1MB`
- **Discovery Service**: `_sage-p2p._tcp.local.`

## Diagnostics

You can check P2P discovery using `sage doctor`:
```bash
sage doctor
```
Look for the **P2P Discovery (mDNS)** check under the Network category.

## Advanced Usage

### Manual Manifest Retrieval
You can retrieve the chunk-level manifest for any artifact from the store:
`GET /artifact/manifest/{path}`

### Peer Announcement
Agents announce their pieces to the server:
`POST /swarm/announce`
- **Payload**: `{"artifact_id": "...", "worker_id": "...", "piece_index": 0, "ip_address": "...", "port": 54324}`

#### Bulk Announcement (Bitfield)
Agents can announce multiple pieces at once:
`POST /swarm/bitfield`
- **Payload**: `{"artifact_id": "...", "worker_id": "...", "pieces": [0, 1, 2, ...], "ip_address": "...", "port": 54324}`
