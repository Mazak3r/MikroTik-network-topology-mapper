#!/usr/bin/env python3
"""netmap.py - MikroTik topology mapper (backend-ready)."""

import time

from routeip_fetch import MikroTikSNMP
from app import MikroTikInterfaceMonitor

ROOT_MARKER = "0.0.0.0"
DEFAULT_MAX_PREFIX = 30    # include /30 point-to-point links
LIVE_POLL_INTERVAL = 5
LIVE_RATE_MULTIPLIER = 10


def is_darkfiber_uplink_iface(iface_name):
    return is_darkfiber_iface(iface_name)


def format_bytes(value):
    try:
        value = int(value)
        if value >= 1024 ** 3:
            return "{:.2f} GB".format(value / 1024 ** 3)
        if value >= 1024 ** 2:
            return "{:.2f} MB".format(value / 1024 ** 2)
        if value >= 1024:
            return "{:.2f} KB".format(value / 1024)
        return "{} B".format(value)
    except Exception:
        return "0 B"


def format_rate(value):
    try:
        value = float(value)
    except Exception:
        return "0"
    if value >= 1024 ** 3:
        return "{:.1f}GB/s".format(value / 1024 ** 3)
    if value >= 1024 ** 2:
        return "{:.1f}MB/s".format(value / 1024 ** 2)
    if value >= 1024:
        return "{:.0f}KB/s".format(value / 1024)
    return "{:.0f}B/s".format(value)


class RouterNode:
    def __init__(self, host, community="public"):
        self.host = host
        self.community = community
        self.snmp = MikroTikSNMP(host, community)
        self.monitor = MikroTikInterfaceMonitor(host, community)
        self.hostname = None
        self.connecting_iface = None
        self.connecting_iface_index = None
        self.interfaces = []
        self._iface_index_by_name = {}

    def load(self):
        self.hostname = self.snmp.get_hostname()
        self.interfaces = self.monitor.get_all_interfaces()

        # Attach the interface comment (ifAlias) to each interface, if available.
        try:
            comments = self.monitor.load_iface_comments()
            for i in self.interfaces:
                i["comment"] = comments.get(str(i.get("index")), "")
        except Exception as e:
            print("[netmap] iface comments unavailable:", e)
            for i in self.interfaces:
                i.setdefault("comment", "")

        self._iface_index_by_name = {
            i["name"].lower(): i["index"] for i in self.interfaces
        }
        return self

    def set_connecting(self, iface_dict):
        self.connecting_iface = iface_dict["name"]
        self.connecting_iface_index = iface_dict["index"]

    def local_ips(self):
        return self.snmp.get_ip_to_interface_map()

    def ifindex_for(self, iface_name):
        if not iface_name:
            return None
        return self._iface_index_by_name.get(iface_name.lower())


    def read_counters(self, ifindex):
        """Read rx/tx byte counters from SNMP for one ifindex.

        Runs the two SNMP calls in parallel to halve the wall time.
        """
        if ifindex is None:
            return None, None

        from concurrent.futures import ThreadPoolExecutor

        rx_oid = "1.3.6.1.2.1.2.2.1.10.{}".format(ifindex)
        tx_oid = "1.3.6.1.2.1.2.2.1.16.{}".format(ifindex)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_rx = pool.submit(self.monitor.snmp_get, rx_oid)
            f_tx = pool.submit(self.monitor.snmp_get, tx_oid)
            try:
                rx_out = f_rx.result(timeout=15)
            except Exception:
                rx_out = ""
            try:
                tx_out = f_tx.result(timeout=15)
            except Exception:
                tx_out = ""

        rx = self.monitor.parse_value(rx_out)
        tx = self.monitor.parse_value(tx_out)
        try:
            return int(rx), int(tx)
        except (TypeError, ValueError):
            return None, None


class NetworkMap:
    def __init__(self):
        self.routers = {}
        self._live_prev = {}
        # Cache of interface counters from the last SNMP pass.
        #   {host: {ifindex_str: {"rx": int, "tx": int, "ts": float}}}
        self._counter_cache = {}
        self._counter_cache_ts = 0.0
        # Cache of all IPs per router from the last walk.
        #   {host: {iface_name: {"ip","mask","prefix","network","ifindex"}}}
        self._ip_cache = {}
        self._ip_cache_ts = 0.0
        # Interfaces we actually care about (only those on edges).
        #   {host: {iface_name: ifindex}}
        # Populated by the topology builder each cycle, read by the
        # counter worker.  Avoids polling every interface on every
        # router — 100+ router deployments only walk a small subset.
        self._wanted_ifaces = {}
        import threading as _th_lock
        self._wanted_ifaces_lock = _th_lock.Lock()

    def set_wanted_ifaces(self, host, iface_names):
        """Declare which interfaces on this router are interesting.

        Called by the topology builder each cycle. The counter worker
        will only SNMP-poll these ifindexes. If a router has 100
        interfaces but only 3 are on edges, we do 3 gets instead of 100.
        """
        node = self.routers.get(host)
        if node is None:
            return
        wanted = {}
        for name in iface_names:
            idx = node.ifindex_for(name)
            if idx is not None:
                wanted[name] = idx
        with self._wanted_ifaces_lock:
            self._wanted_ifaces[host] = wanted

    def refresh_counters(self):
        """Poll ONLY interfaces that appear on edges.

        Interfaces to poll come from self._wanted_ifaces, which the
        topology builder refreshes each cycle. This keeps the cycle
        bounded regardless of how many interfaces a router has.
        """
        import time as _t
        from concurrent.futures import ThreadPoolExecutor, as_completed

        now = _t.time()
        new_cache = {}
        prev_cache = self._counter_cache or {}

        # Snapshot of what we should poll (may be empty on the first cycle)
        with self._wanted_ifaces_lock:
            wanted_snapshot = dict(self._wanted_ifaces)

        def scan_one_router(host, node, wanted):
            """Poll only the ifindexes in `wanted` for this router."""
            host_cache = {}
            for iface_name, idx in wanted.items():
                try:
                    rx, tx = node.read_counters(idx)
                    if rx is not None and tx is not None:
                        host_cache[str(idx)] = {"rx": rx, "tx": tx, "ts": now}
                except Exception as e:
                    print("[refresh_counters] {} {}: {}".format(
                        host, iface_name, e))
            return host_cache

        # Only iterate routers that have at least one wanted iface
        routers_list = [
            (host, node, wanted_snapshot[host])
            for host, node in self.routers.items()
            if wanted_snapshot.get(host)
        ]

        if not routers_list:
            # Nothing to poll yet (topology builder hasn't run). Preserve
            # the previous cache so the UI doesn't show 0.
            self._counter_cache_ts = now
            return 0

        max_workers = min(16, len(routers_list))

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(scan_one_router, host, node, wanted): host
                for host, node, wanted in routers_list
            }
            try:
                for fut in as_completed(futures, timeout=60.0):
                    host = futures[fut]
                    try:
                        new_cache[host] = fut.result(timeout=1)
                    except Exception as e:
                        print("[refresh_counters] {} failed: {}".format(host, e))
                        if host in prev_cache:
                            new_cache[host] = prev_cache[host]
            except Exception as e:
                print("[refresh_counters] cycle timeout: {}".format(e))
                for host, _, _ in routers_list:
                    if host not in new_cache and host in prev_cache:
                        new_cache[host] = prev_cache[host]

        self._counter_cache = new_cache
        self._counter_cache_ts = now
        return len(new_cache)

    def refresh_ips(self):
        """Walk every router's IP table in parallel. Per-router isolation."""
        import time as _t
        from concurrent.futures import ThreadPoolExecutor, as_completed

        now = _t.time()
        new_cache = {}
        prev_cache = self._ip_cache or {}

        def scan_one(host, node):
            return host, node.snmp.get_all_ips()

        routers_list = list(self.routers.items())
        if not routers_list:
            self._ip_cache = {}
            self._ip_cache_ts = now
            return 0

        max_workers = min(16, len(routers_list))

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(scan_one, host, node): host
                for host, node in routers_list
            }
            try:
                for fut in as_completed(futures, timeout=120.0):
                    host = futures[fut]
                    try:
                        h, ips = fut.result(timeout=1)
                        new_cache[h] = ips
                    except Exception as e:
                        print("[refresh_ips] {} failed: {}".format(host, e))
                        if host in prev_cache:
                            new_cache[host] = prev_cache[host]
            except Exception as e:
                print("[refresh_ips] cycle timeout: {}".format(e))
                for host, _ in routers_list:
                    if host not in new_cache:
                        if host in prev_cache:
                            new_cache[host] = prev_cache[host]

        self._ip_cache = new_cache
        self._ip_cache_ts = now
        return len(new_cache)

    def add_router(self, host, community="public",
                   connecting_iface=None, interactive=True):
        print("\n[+] Connecting to {} ...".format(host))
        node = RouterNode(host, community).load()

        if not node.interfaces:
            print("[!] No Ethernet/VLAN interfaces found on {}.".format(host))
            return None

        print("[+] Router: {} ({})".format(node.hostname, host))

        rt1_uplinks = node.rt1_uplink_ifaces()
        if rt1_uplinks:
            print("[!] RT1 uplink detected: {}".format(", ".join(rt1_uplinks)))

        if interactive:
            all_ifaces = node.monitor.display_available_interfaces(
                node.interfaces)
            selected = node.monitor.select_interfaces(all_ifaces)
            if not selected:
                print("[!] No connecting interface selected - aborting add.")
                return None
            chosen = selected[0]
        else:
            chosen = None
            if connecting_iface:
                chosen = next(
                    (i for i in node.interfaces
                     if i["name"].lower() == connecting_iface.lower()),
                    None,
                )
                if chosen is None:
                    print("[!] Interface '{}' not found on {}; "
                          "falling back to auto.".format(
                              connecting_iface, node.hostname))
            if chosen is None and rt1_uplinks:
                chosen = next(
                    (i for i in node.interfaces
                     if i["name"] in rt1_uplinks),
                    None,
                )
            if chosen is None:
                chosen = node.interfaces[0]

        node.set_connecting(chosen)
        print("[+] Connecting interface for {}: {}".format(
            node.hostname, node.connecting_iface))

        self.routers[host] = node
        return node

    def find_router_by_ip(self, ip):
        for node in self.routers.values():
            if ip in node.local_ips():
                return node
        return None

    def discover_links(self, max_prefix=DEFAULT_MAX_PREFIX):
        links = []
        hosts = list(self.routers.keys())
        ip_info = {}
        for host in hosts:
            # Prefer the cache; fall back to a fresh walk only if empty.
            cached = self._ip_cache.get(host)
            if cached:
                ip_info[host] = cached
            else:
                ip_info[host] = self.routers[host].snmp.get_all_ips()

        for i, host_a in enumerate(hosts):
            for host_b in hosts[i + 1:]:
                for iface_a, info_a in ip_info[host_a].items():
                    for iface_b, info_b in ip_info[host_b].items():
                        if not info_a.get("network") or \
                           not info_b.get("network"):
                            continue
                        if info_a["network"] != info_b["network"]:
                            continue
                        if info_a["prefix"] != info_b["prefix"]:
                            continue
                        try:
                            prefix_len = int(info_a["prefix"].lstrip("/"))
                        except Exception:
                            continue
                        if prefix_len > max_prefix:
                            continue

                        links.append({
                            "a_host":  host_a,
                            "a_iface": iface_a,
                            "a_ip":    info_a["ip"],
                            "b_host":  host_b,
                            "b_iface": iface_b,
                            "b_ip":    info_b["ip"],
                            "subnet":  "{}{}".format(
                                info_a["network"], info_a["prefix"]),
                        })
        return links

    def _read_side_rate(self, host, iface):
        node = self.routers.get(host)
        if node is None:
            return 0.0, 0.0, 0, 0
        ifindex = node.ifindex_for(iface)
        if ifindex is None:
            return 0.0, 0.0, 0, 0

        # Prefer the cache. Fall back to a live SNMP read only if we've
        # never seen this interface.
        host_cache = self._counter_cache.get(host) or {}
        rec = host_cache.get(str(ifindex))
        if rec is not None:
            rx_now, tx_now = rec["rx"], rec["tx"]
        else:
            rx_now, tx_now = node.read_counters(ifindex)

        key = (host, iface)
        now_ts = time.time()

        if rx_now is None or tx_now is None:
            # Don't update _live_prev on failure — but DO NOT freeze the
            # old value either. Just report 0 and let the next successful
            # read start from a clean baseline.
            self._live_prev.pop(key, None)
            return 0.0, 0.0, 0, 0

        prev = self._live_prev.get(key)
        rx_rate = tx_rate = 0.0
        if prev is not None:
            dt = now_ts - prev["ts"]
            if dt > 0:
                drx = rx_now - prev["rx"]
                dtx = tx_now - prev["tx"]
                if drx < 0:
                    drx += 2 ** 32
                if dtx < 0:
                    dtx += 2 ** 32
                rx_rate = (drx / dt) * LIVE_RATE_MULTIPLIER
                tx_rate = (dtx / dt) * LIVE_RATE_MULTIPLIER
        self._live_prev[key] = {
            "rx": rx_now, "tx": tx_now, "ts": now_ts,
        }
        return rx_rate, tx_rate, rx_now, tx_now


if __name__ == "__main__":
    print("netmap.py is a library module; run uvicorn instead.")
