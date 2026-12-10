import json
import os
import threading
from pathlib import Path

_HERE = Path(__file__).resolve().parent.parent
STORE = Path(os.getenv("NETMAP_STORE", _HERE / "routers.json"))
_lock = threading.Lock()


def load_routers() -> list:
    if not STORE.exists():
        return []
    with _lock:
        try:
            return json.loads(STORE.read_text() or "[]")
        except Exception:
            return []


def save_routers(routers: list) -> None:
    with _lock:
        STORE.write_text(json.dumps(routers, indent=2))


def add_router(host: str, community: str, connecting_iface):
    routers = load_routers()
    if any(r["host"] == host for r in routers):
        return False
    routers.append({
        "host": host,
        "community": community,
        "connecting_iface": connecting_iface,
    })
    save_routers(routers)
    return True


def remove_router(host: str) -> None:
    routers = [r for r in load_routers() if r["host"] != host]
    save_routers(routers)
