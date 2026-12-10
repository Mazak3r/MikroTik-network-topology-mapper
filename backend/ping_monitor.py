"""ping_monitor.py - background ICMP health checks for topology edges.

Runs its own thread, pings the interface IPs already attached to each
edge in the topology, and caches the results with a short TTL. The
topology builder reads from the cache — it never blocks on ping.
"""

import asyncio
import re
import subprocess
import threading
import time


PING_INTERVAL = 5          # seconds between full ping passes
PING_TIMEOUT  = 1           # per-ping timeout in seconds
CACHE_TTL     = 25          # treat cached results older than this as stale

# Module-level cache: {ip: {"ok": bool, "ms": float, "ts": float}}
_cache = {}
_cache_lock = threading.Lock()

# Track the current set of IPs to ping (updated by the topology builder)
_targets = set()
_targets_lock = threading.Lock()

# Thread control
_running = False
_thread = None


_TIME_RE = re.compile(r"time[=<]([\d.]+)\s*ms", re.IGNORECASE)


def _ping_sync(ip, timeout=PING_TIMEOUT):
    """Ping a single IP. Return (ok: bool, latency_ms: float)."""
    if not ip or ip in ("0.0.0.0/0", "0.0.0.0", "unknown", "-"):
        return False, 0.0
    try:
        proc = subprocess.run(
            ["ping", "-c", "1", "-W", str(timeout), ip],
            capture_output=True, text=True, timeout=timeout + 2,
        )
    except Exception:
        return False, 0.0
    if proc.returncode != 0:
        return False, 0.0
    m = _TIME_RE.search(proc.stdout or "")
    if not m:
        # reachable but no latency in output — treat as ok with 0 ms
        return True, 0.0
    try:
        return True, float(m.group(1))
    except ValueError:
        return True, 0.0


def _ping_pass(ips):
    """Ping a batch of IPs concurrently. Return {ip: (ok, ms)}.

    Uses ThreadPoolExecutor with a bounded pool so we don't spawn one
    thread per IP. 32 concurrent pings is enough to saturate a LAN.
    """
    if not ips:
        return {}
    from concurrent.futures import ThreadPoolExecutor, as_completed

    results = {}
    with ThreadPoolExecutor(max_workers=32) as pool:
        futures = {pool.submit(_ping_sync, ip): ip for ip in ips}
        for fut in as_completed(futures, timeout=PING_TIMEOUT * 3 + 5):
            ip = futures[fut]
            try:
                results[ip] = fut.result(timeout=1)
            except Exception:
                results[ip] = (False, 0.0)
    return results


def set_targets(ips):
    """Called by the topology builder to declare which IPs are interesting."""
    with _targets_lock:
        _targets.clear()
        _targets.update(i for i in ips if i and i not in ("0.0.0.0/0", "0.0.0.0"))


def get(ip):
    """Return (ok, ms, age_seconds). (None, None, None) if never pinged or stale."""
    with _cache_lock:
        rec = _cache.get(ip)
    if not rec:
        return None, None, None
    age = time.time() - rec["ts"]
    if age > CACHE_TTL:
        return None, None, age
    return rec["ok"], rec["ms"], age


def health_for(a_ip, b_ip):
    """
    Return (state, a_ok, b_ok, a_ms, b_ms) for a pair of IPs.

    Handles three cases:
      * both endpoints real  -> up / degraded / down
      * only a_ip real       -> "up" if a_ok else "down"     (single-sided)
      * only b_ip real       -> "up" if b_ok else "down"     (single-sided)
      * neither real         -> "unknown"

    "Single-sided" edges are used for uplinks to synthetic nodes
    (RT1, DarkFiber switch): if the router side is unreachable, the
    link is DOWN, not DEGRADED — there's nothing else to check.
    """
    def _real(ip):
        return bool(ip) and ip not in ("0.0.0.0/0", "0.0.0.0", "unknown", "-")

    a_real = _real(a_ip)
    b_real = _real(b_ip)

    if not a_real and not b_real:
        return "unknown", None, None, None, None

    # ---- single-sided edge ----
    if a_real and not b_real:
        with _cache_lock:
            ra = _cache.get(a_ip)
        if ra is None:
            return "unknown", None, None, None, None
        a_ok = ra["ok"]
        a_ms = ra["ms"] if a_ok else None
        return ("up" if a_ok else "down"), a_ok, None, a_ms, None

    if b_real and not a_real:
        with _cache_lock:
            rb = _cache.get(b_ip)
        if rb is None:
            return "unknown", None, None, None, None
        b_ok = rb["ok"]
        b_ms = rb["ms"] if b_ok else None
        return ("up" if b_ok else "down"), None, b_ok, None, b_ms

    # ---- both sides real (existing logic) ----
    ra = _cache.get(a_ip) if _cache_lock else None
    rb = _cache.get(b_ip) if _cache_lock else None
    with _cache_lock:
        ra = _cache.get(a_ip)
        rb = _cache.get(b_ip)

    now = time.time()
    a_stale = (ra is None) or (now - ra["ts"] > CACHE_TTL)
    b_stale = (rb is None) or (now - rb["ts"] > CACHE_TTL)

    if a_stale or b_stale:
        return "unknown", None, None, None, None

    a_ok = ra["ok"]; a_ms = ra["ms"] if a_ok else None
    b_ok = rb["ok"]; b_ms = rb["ms"] if b_ok else None

    if a_ok and b_ok:
        return "up", a_ok, b_ok, a_ms, b_ms
    if a_ok or b_ok:
        return "degraded", a_ok, b_ok, a_ms, b_ms
    return "down", a_ok, b_ok, a_ms, b_ms

def start():
    """Start the background ping thread. Idempotent."""
    global _running, _thread
    if _running:
        return
    _running = True

    def loop():
        print("[ping] started (every {}s)".format(PING_INTERVAL))
        while _running:
            try:
                with _targets_lock:
                    ips = list(_targets)
                if ips:
                    results = _ping_pass(ips)
                    now = time.time()
                    with _cache_lock:
                        for ip, (ok, ms) in results.items():
                            _cache[ip] = {"ok": ok, "ms": ms, "ts": now}
            except Exception as e:
                print("[ping] error:", e)
            time.sleep(PING_INTERVAL)

    _thread = threading.Thread(target=loop, daemon=True)
    _thread.start()


def stop():
    global _running
    _running = False


def status():
    """Return a snapshot for debugging."""
    with _cache_lock:
        return dict(_cache)
