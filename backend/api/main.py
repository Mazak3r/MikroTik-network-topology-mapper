import json
import os
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException

import time as _time_mod
START_TIME = _time_mod.time()
from fastapi.middleware.cors import CORSMiddleware

from api.models import RouterIn, RouterOut, LinkOut, TopologyOut
from api.service import service


app = FastAPI(title="NetMap API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[s.strip() for s in
                   os.getenv("NETMAP_CORS_ORIGINS", "*").split(",")
                   if s.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)



def _seed_from_bts_config():
    """Read rt_ip values from net_data/bts_config.json and add any missing
    ones to routers.json. Runs on a background thread; store.add_router()
    is fast (no SNMP), and the poller picks up new entries on its next tick.
    Only reads bts_sites[*].rt_ip. Ignores regions, zones, olts, etc."""
    import api.store as store  # local import — keeps module top minimal

    cfg = Path(os.getenv(
        "BTS_CONFIG_PATH",
        Path(__file__).resolve().parents[3] / "net_data" / "bts_config.json",
    ))
    if not cfg.exists():
        print(f"[seed] bts_config.json not found at {cfg}", flush=True)
        return

    try:
        data = json.loads(cfg.read_text())
    except Exception as e:
        print(f"[seed] parse error: {e}", flush=True)
        return

    sites = data.get("bts_sites") or []
    if not isinstance(sites, list):
        print("[seed] bts_sites missing or not a list — skipping", flush=True)
        return

    existing = {r.get("host") for r in store.load_routers() if isinstance(r, dict)}
    added = 0
    for s in sites:
        ip = (s or {}).get("rt_ip")
        if not ip or ip in existing:
            continue
        if store.add_router(host=ip, community="public", connecting_iface=None):
            print(f"[seed] + {ip}", flush=True)
            existing.add(ip)
            added += 1
    print(f"[seed] done. added={added}", flush=True)


@app.on_event("startup")
def startup():
    # Bootstrap in the background so slow SNMP doesn't block the app.
    import threading

    def _do_bootstrap():
        try:
            service.bootstrap()
            print("[bootstrap] complete")
        except Exception as e:
            print("[bootstrap] error:", e)

    threading.Thread(target=_do_bootstrap, daemon=True).start()

    # Start background workers immediately
    service.start_poller(interval=5)


@app.on_event("shutdown")
def shutdown():
    service.stop_poller()


@app.get("/api/health")
def health():
    import time
    svc = service
    workers = {
        name: {
            "running": w._running if w else False,
            "last_run": w.last_run if w else 0,
            "last_error": w.last_error if w else None,
            "age_s": round(time.time() - w.last_run, 1) if w and w.last_run else None,
            "run_count": w.run_count if w else 0,
        }
        for name, w in [
            ("counters", svc._counter_worker),
            ("ips", svc._ip_worker),
            ("links", svc._link_worker),
            ("topology", svc._topology_worker),
        ]
    }
    return {
        "ok": True,
        "uptime_s": round(time.time() - START_TIME, 1),
        "routers": len(svc.nm.routers),
        "known_children": len(svc._known_children),
        "lldp_cache": len(svc._lldp_name_cache),
        "workers": workers,
    }


@app.get("/api/routers", response_model=list[RouterOut])
def list_routers():
    return service.list_routers()


@app.post("/api/routers", response_model=RouterOut)
def add_router(body: RouterIn):
    try:
        node = service.add(body.host, body.community, body.connecting_iface)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    if not node:
        raise HTTPException(400,
            "Could not add router (unreachable or duplicate)")
    return node


@app.delete("/api/routers/{host}")
def remove_router(host: str):
    service.remove(host)
    return {"ok": True}


@app.get("/api/links", response_model=list[LinkOut])
def list_links():
    return service.cached_links()


@app.get("/api/topology", response_model=TopologyOut)
def topology():
    return service.topology()


@app.get("/api/routers/{host}/routes")
def router_routes(host: str):
    data = service.routes_of(host)
    if data is None:
        raise HTTPException(404, f"Router {host} not in map")
    return data


@app.get("/api/workers")
def workers():
    """Return status of all background workers."""
    try:
        return service.worker_status()
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/bootstrap")
def bootstrap_status():
    """Return whether bootstrap has completed and how many routers are loaded."""
    return {
        "routers_loaded": len(service.nm.routers),
        "routers_on_disk": len(load_routers()),
    }
