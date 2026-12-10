# NetMap

A network topology mapper for MikroTik routers.

**Python FastAPI backend** + **Laravel frontend** + **Cytoscape.js graph**.

![NetMap screenshot](docs/screenshot.png)

## Features

- **Auto-discovered topology** — MikroTik routers linked when they share a subnet
- **Live traffic** — per-interface byte rates updated every 5 seconds
- **Health status** — green/yellow/red based on ICMP ping
- **ARP children** — OLTs and APs discovered from ARP tables, clustered around their parent router
- **Radio links** — APs appearing on 2+ routers become dashed edges between them
- **MAC vendor classification** — C-Data, ZTE, HS Fiber, Cambium, Ubiquiti (plus live API fallback)
- **LDDP identity** — AP names resolved from LDDP when available
- **Persistent state** — routers, children, and LDDP names survive restarts
- **Long-running** — cache caps, worker auto-restart, disk persistence

## Architecture

```mermaid
flowchart TD
    A[Browser] --> B["Laravel (frontend/)<br/><i>thin proxy</i>"]
    B -->|HTTP| C["Python FastAPI (backend/)<br/><i>SNMP polling + topology engine</i>"]
    C -->|SNMP| D[MikroTik routers]
```


## Requirements

### Backend
- Python 3.10+
- `snmpget` and `snmpwalk` binaries (`net-snmp`)
- Python packages: `fastapi`, `uvicorn[standard]`, `pydantic`

```bash
sudo apt install snmp python3 python3-venv

```

Frontend

- PHP 8.2+

- Composer

- An existing Laravel 10/11/12 project

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Configure routers
cp routers.example.json routers.json
# Edit routers.json with your MikroTik IPs

# Run
uvicorn api.main:app --host 0.0.0.0 --port 8300
```

## Backend Endpoints

| Endpoint | Purpose |
| :--- | :--- |
| `GET /api/health` | Health + cache stats |
| `GET /api/routers` | List routers |
| `POST /api/routers` | Add a router |
| `DELETE /api/routers/{host}` | Remove a router |
| `GET /api/links` | Peer links with traffic |
| `GET /api/topology` | Full graph (nodes + edges) |
| `GET /api/routers/{host}/routes` | Route table (per router) |

## Frontend Setup

The `frontend/` folder contains drop-in Laravel files. See `frontend/README.md`.

### Quick Start
1. Copy `frontend/app/*` into `YOUR_LARAVEL/app/`
2. Copy `frontend/resources/*` into `YOUR_LARAVEL/resources/`
3. Merge `frontend/routes/web.php` into your `routes/web.php`
4. Add `NETMAP_API=http://127.0.0.1:8300` to `YOUR_LARAVEL/.env`
5. Visit `/network/map`

## How Topology is Discovered

1. **Peer-to-peer links** — two routers are linked when an interface on each has the same subnet (prefix ≤ `/29`)
2. **ARP children** — each router's ARP table is walked; entries classified by MAC OUI:
   * **OLT:** C-Data, ZTE, HS Fiber
   * **AP:** Cambium, Ubiquiti
3. **Radio links** — an AP in 2+ routers' ARP tables becomes a dashed edge
4. **Health** — every router and child IP is pinged; unreachable ones turn red

## Data Files

* **`backend/routers.json`** — Deployment-specific. Copy from `routers.example.json` and edit with your routers.
* **`backend/children_cache.json`** — Auto-generated. Persists discovered ARP children across restarts. Do not edit. Delete to force fresh discovery.

*(Both files are gitignored.)*

## Docker

```bash
cd backend
docker build -t netmap-backend .
docker run -p 8300:8300 -v $(pwd)/routers.json:/app/routers.json netmap-backend
```

## License

MIT — see LICENSE.

---

