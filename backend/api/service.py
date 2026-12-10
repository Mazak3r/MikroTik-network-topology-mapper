import time
import threading

from netmap import NetworkMap
from workers import Worker
import ping_monitor
from api.store import (
    load_routers,
    add_router as store_add,
    remove_router as store_rm,
)


# Cache caps — prevents unbounded growth on long-running deployments
MAX_CHILDREN = 5000
MAX_LLDP_CACHE = 5000


class NetMapService:
    def __init__(self):
        self.nm = NetworkMap()
        self._lock = threading.Lock()
        self._last_links = {}
        self._running = False
        self._poller = None

        # caches
        self._default_route_cache = {}
        self._default_route_ttl = 300
        self._routes_cache = {}
        self._routes_ttl = 60
        self._topology_cache = {"value": None, "ts": 0.0}
        self._topology_ttl = 3

        # Worker instances (started in start_poller)
        self._counter_worker = None
        self._ip_worker = None
        self._link_worker = None
        self._topology_worker = None
        self._arp_worker = None

        # Persistent child cache — kids never disappear on ARP misses.
        self._known_children = {}
        self._lldp_name_cache = {}
        # Disk persistence
        import os
        self._children_store = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..", "children_cache.json")
        self._children_store = os.path.normpath(self._children_store)
        self._children_last_save = 0.0
        self._children_save_interval = 60.0   # save at most once per minute

    # ---------- bootstrap ----------

    def bootstrap(self):
        # Load persisted children before routers so they're available immediately
        self._load_children()
        for r in load_routers():
            host = r["host"]
            try:
                import threading
                box = {"node": None, "err": None}

                def _work():
                    try:
                        box["node"] = self.nm.add_router(
                            host, r["community"],
                            connecting_iface=r.get("connecting_iface"),
                            interactive=False,
                        )
                    except Exception as e:
                        box["err"] = str(e)

                t = threading.Thread(target=_work, daemon=True)
                t.start()
                t.join(timeout=120)

                if t.is_alive():
                    print("[bootstrap] {} timed out (30s), skipping".format(host))
                    continue

                if box["err"]:
                    print("[bootstrap] {} error: {}".format(host, box["err"]))
                    continue

                if not box["node"]:
                    print("[bootstrap] {} could not be loaded".format(host))

            except Exception as e:
                print("[bootstrap] {} failed: {}".format(host, e))

    # ---------- router CRUD ----------

    def add(self, host, community, connecting_iface=None):
        with self._lock:
            import threading
            box = {"node": None, "err": None}

            def _work():
                try:
                    box["node"] = self.nm.add_router(
                        host, community,
                        connecting_iface=connecting_iface,
                        interactive=False,
                    )
                except Exception as e:
                    box["err"] = str(e)

            t = threading.Thread(target=_work, daemon=True)
            t.start()
            t.join(timeout=90)

            if t.is_alive():
                raise RuntimeError(
                    "Timeout: {} did not respond to SNMP within 90s".format(host))

            if box["err"]:
                raise RuntimeError(box["err"])

            node = box["node"]
            if not node:
                return None

            store_add(host, community, node.connecting_iface)
            self._invalidate(host)
            return self._router_out(node)


    def remove(self, host):
        with self._lock:
            self.nm.routers.pop(host, None)
            # Clear per-host rate state to prevent stale memory
            for key in list(self.nm._live_prev.keys()):
                if key and key[0] == host:
                    del self.nm._live_prev[key]
            if hasattr(self, "_radio_live_prev"):
                for key in list(self._radio_live_prev.keys()):
                    if key and key[0] == host:
                        del self._radio_live_prev[key]
            # Also remove children whose only parent was this router
            for cid in list(self._known_children.keys()):
                kid = self._known_children[cid]
                if host in kid.get("parent_hosts", []):
                    kid["parent_hosts"] = [
                        h for h in kid["parent_hosts"] if h != host]
                    if not kid["parent_hosts"]:
                        del self._known_children[cid]
            self._invalidate(host)
            store_rm(host)

    def _invalidate(self, host):
        self._default_route_cache.pop(host, None)
        self._routes_cache.pop(host, None)
        self._topology_cache = {"value": None, "ts": 0.0}

    def _router_out(self, node):
        return {
            "host": node.host,
            "hostname": node.hostname or node.host,
            "connecting_iface": node.connecting_iface,
        }

    def list_routers(self):
        return [self._router_out(n) for n in list(self.nm.routers.values())]

    # ---------- link snapshot ----------

    def snapshot_links(self):
        if not self.nm.routers:
            return []

        # Base peer links: shared interface subnets
        links = self.nm.discover_links()

        # Additional links: management IPs on the same /24
        mgmt_links = self._discover_management_links()

        # Dedupe against base links by unordered (host_a, host_b) pair
        existing_pairs = set()
        for l in links:
            existing_pairs.add(frozenset([l["a_host"], l["b_host"]]))
        for ml in mgmt_links:
            pair = frozenset([ml["a_host"], ml["b_host"]])
            if pair not in existing_pairs:
                links.append(ml)
                existing_pairs.add(pair)
        out = []
        for link in links:
            a_rx, a_tx, _, _ = self.nm._read_side_rate(
                link["a_host"], link["a_iface"])
            b_rx, b_tx, _, _ = self.nm._read_side_rate(
                link["b_host"], link["b_iface"])

            node_a = self.nm.routers.get(link["a_host"])
            node_b = self.nm.routers.get(link["b_host"])

            out.append({
                "id": "{}|{}:{}|{}:{}".format(
                    link["subnet"],
                    link["a_host"], link["a_iface"],
                    link["b_host"], link["b_iface"]),
                "name": link["subnet"],
                "subnet": link["subnet"],
                "a_host": link["a_host"],
                "a_hostname": (node_a.hostname if node_a else link["a_host"]),
                "a_iface": link["a_iface"],
                "a_ip": link["a_ip"],
                "b_host": link["b_host"],
                "b_hostname": (node_b.hostname if node_b else link["b_host"]),
                "b_iface": link["b_iface"],
                "b_ip": link["b_ip"],
                "a_rx": float(a_rx),
                "a_tx": float(a_tx),
                "b_rx": float(b_rx),
                "b_tx": float(b_tx),
                "link_rx": float(a_rx + b_rx),
                "link_tx": float(a_tx + b_tx),
                "updated_at": time.time(),
            })
        return out

    def _discover_management_links(self):
        """Find router-to-router links by management IP adjacency.

        Two routers are linked if their management IPs (node.host)
        are on the same /24 subnet. This catches cases like:
            Router A: 192.168.1.1
            Router B: 192.168.1.2     ← same /24, adjacent
        These links are drawn even if no interface subnets overlap —
        useful for co-located routers on a shared management VLAN.
        """
        import ipaddress

        links = []
        routers = list(self.nm.routers.values())

        for i, a in enumerate(routers):
            for b in routers[i + 1:]:
                a_ip = a.host
                b_ip = b.host

                # Skip if either isn't a valid IPv4
                try:
                    ai = ipaddress.ip_address(a_ip)
                    bi = ipaddress.ip_address(b_ip)
                except ValueError:
                    continue

                # Skip if they're the same address
                if ai == bi:
                    continue

                # Both must be on the same /24
                try:
                    a_net = ipaddress.ip_network(f"{a_ip}/24", strict=False)
                    b_net = ipaddress.ip_network(f"{b_ip}/24", strict=False)
                except ValueError:
                    continue

                if a_net != b_net:
                    continue

                links.append({
                    "a_host":  a.host,
                    "a_iface": a.connecting_iface or "mgmt",
                    "a_ip":    a_ip,
                    "b_host":  b.host,
                    "b_iface": b.connecting_iface or "mgmt",
                    "b_ip":    b_ip,
                    "subnet":  str(a_net),
                })

        return links


    def _iface_for_subnet(self, node, target_ip):
        """Find the iface on this router whose IP shares a subnet with
        target_ip. Returns (iface_name, ifindex) or (None, None).
        """
        if node is None or not target_ip:
            return None, None
        import ipaddress
        try:
            target = ipaddress.ip_address(target_ip)
        except ValueError:
            return None, None

        ip_map = self.nm._ip_cache.get(node.host, {}) or {}
        for iface_name, info in ip_map.items():
            try:
                net = ipaddress.ip_network(
                    "{}/{}".format(info["ip"], info["mask"]), strict=False)
                if target in net:
                    idx = node.ifindex_for(iface_name)
                    return iface_name, idx
            except Exception:
                continue
        return None, None

    def _radio_rate(self, host, iface):
        """Compute rate for a radio edge iface without touching _live_prev.

        Uses its own _radio_live_prev store so it doesn't collide with
        peer-edge rate tracking.
        """
        import time as _t
        if not hasattr(self, "_radio_live_prev"):
            self._radio_live_prev = {}
        node = self.nm.routers.get(host)
        if node is None or not iface:
            return 0.0, 0.0, 0, 0
        idx = node.ifindex_for(iface)
        if idx is None:
            return 0.0, 0.0, 0, 0
        host_cache = self.nm._counter_cache.get(host) or {}
        rec = host_cache.get(str(idx))
        if rec is None:
            return 0.0, 0.0, 0, 0
        key = (host, iface)
        prev = self._radio_live_prev.get(key)
        now = _t.time()
        rx_rate = tx_rate = 0.0
        if prev is not None:
            dt = now - prev["ts"]
            if dt > 0:
                drx = rec["rx"] - prev["rx"]
                dtx = rec["tx"] - prev["tx"]
                if drx < 0: drx += 2 ** 32
                if dtx < 0: dtx += 2 ** 32
                rx_rate = (drx / dt) * 10   # same multiplier
                tx_rate = (dtx / dt) * 10
        self._radio_live_prev[key] = {"rx": rec["rx"], "tx": rec["tx"], "ts": now}
        return rx_rate, tx_rate, rec["rx"], rec["tx"]

    def _save_children(self, force=False):
        """Persist _known_children to disk (debounced)."""
        import json, time as _t
        now = _t.time()
        if not force and (now - self._children_last_save) < self._children_save_interval:
            return
        try:
            with open(self._children_store, "w") as f:
                json.dump({
                    "children": self._known_children,
                    "lldp_cache": self._lldp_name_cache,
                    "saved_at": now,
                }, f)
            self._children_last_save = now
        except Exception as e:
            print("[children] save failed:", e)

    def _load_children(self):
        """Load persisted children from disk on startup."""
        import json, os
        if not os.path.exists(self._children_store):
            print("[children] no cache on disk — starting fresh")
            return
        try:
            with open(self._children_store) as f:
                data = json.load(f)
            self._known_children = data.get("children", {})
            self._lldp_name_cache = data.get("lldp_cache", {})
            import time as _t
            self._children_last_save = data.get("saved_at", _t.time())
            print("[children] loaded {} kids + {} lldp names from disk".format(
                len(self._known_children), len(self._lldp_name_cache)))
        except Exception as e:
            print("[children] load failed:", e)

    def _enforce_cache_caps(self):
        """Cap _known_children and _lldp_name_cache to prevent unbounded growth."""
        # Cap _known_children by last_seen
        if len(self._known_children) > MAX_CHILDREN:
            by_age = sorted(
                self._known_children.items(),
                key=lambda kv: kv[1].get("last_seen", 0))
            to_drop = len(by_age) - MAX_CHILDREN
            for cid, _ in by_age[:to_drop]:
                del self._known_children[cid]
            print("[cache] pruned {} oldest children (cap {})".format(
                to_drop, MAX_CHILDREN))

        # Cap _lldp_name_cache (arbitrary order, oldest evicted)
        if len(self._lldp_name_cache) > MAX_LLDP_CACHE:
            to_drop = len(self._lldp_name_cache) - MAX_LLDP_CACHE
            for mac in list(self._lldp_name_cache.keys())[:to_drop]:
                del self._lldp_name_cache[mac]
            print("[cache] pruned {} oldest LDDP entries (cap {})".format(
                to_drop, MAX_LLDP_CACHE))

    def _discover_arp_children(self):
        """Walk ARP + LDDP. Classify MACs. Merge into persistent cache.

        Kids never disappear from the cache on an ARP miss — they just
        accumulate missing_since. Only kids missing for > 7 days are
        dropped. LDDP sys_names are cached per-MAC and survive misses.
        """
        from mac_vendors import classify
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import ipaddress
        import time as _t

        now = _t.time()
        discoveries = []

        def scan_router(host, node):
            local = []
            try:
                arp = node.monitor.get_arp_table()
            except Exception as e:
                print("[arp] {} get_arp_table: {}".format(host, e))
                arp = []

            lldp_by_mac = {}
            try:
                neigh = node.monitor.get_lldp_neighbors()
                for n in neigh:
                    cid = (n.get("chassis_id") or "").replace(" ", "").upper()
                    if cid and len(cid) == 17:
                        sysname = n.get("sys_name") or ""
                        lldp_by_mac[cid] = sysname
                        # Persist sys_name so future LDDP misses fall back to it
                        if sysname:
                            self._lldp_name_cache[cid] = sysname
            except Exception as e:
                print("[lldp] {} get_lldp_neighbors: {}".format(host, e))

            for entry in arp:
                mac = (entry.get("mac") or "").upper()
                ip = entry.get("ip") or ""
                if not mac or not ip:
                    continue
                kind, vendor = classify(mac)
                if kind not in ("olt", "ap"):
                    continue
                local.append({
                    "parent_host": host,
                    "mac": mac,
                    "ip": ip,
                    "kind": kind,
                    "vendor": vendor,
                    "lldp_name": lldp_by_mac.get(mac, ""),
                })
            return local

        routers = list(self.nm.routers.items())
        if not routers:
            return self._materialize_children()

        max_workers = min(16, len(routers))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(scan_router, host, node): host
                for host, node in routers
            }
            for fut in as_completed(futures, timeout=120):
                try:
                    discoveries.extend(fut.result(timeout=1))
                except Exception as e:
                    print("[arp] worker failed:", e)

        # ---- Merge discoveries into persistent cache ----
        seen_ids = set()
        for d in discoveries:
            cid = "arp|" + d["mac"].replace(":", "").lower()
            seen_ids.add(cid)
            existing = self._known_children.get(cid)
            if existing is None:
                # New kid
                self._known_children[cid] = {
                    "mac": d["mac"],
                    "ip": d["ip"],
                    "kind": d["kind"],
                    "vendor": d["vendor"],
                    "sys_name": d["lldp_name"] or self._lldp_name_cache.get(d["mac"], ""),
                    "parent_hosts": [d["parent_host"]],
                    "first_seen": now,
                    "last_seen": now,
                    "last_ok": None,
                    "missing_since": None,
                }
            else:
                # Existing kid — update
                existing["ip"] = d["ip"]
                existing["kind"] = d["kind"]
                existing["vendor"] = d["vendor"]
                # Update sys_name only if LDDP found one this round
                if d["lldp_name"]:
                    existing["sys_name"] = d["lldp_name"]
                elif not existing.get("sys_name"):
                    existing["sys_name"] = self._lldp_name_cache.get(d["mac"], "")
                # Accumulate parent_hosts
                if d["parent_host"] not in existing["parent_hosts"]:
                    existing["parent_hosts"].append(d["parent_host"])
                existing["last_seen"] = now
                existing["missing_since"] = None

        # ---- Kids not seen this round: mark missing ----
        for cid, kid in self._known_children.items():
            if cid not in seen_ids and kid.get("missing_since") is None:
                kid["missing_since"] = now

        # ---- Drop kids missing for > 7 days ----
        seven_days = 7 * 24 * 60 * 60
        to_remove = [
            cid for cid, kid in self._known_children.items()
            if kid.get("missing_since") is not None
            and (now - kid["missing_since"]) > seven_days
        ]
        for cid in to_remove:
            del self._known_children[cid]
        if to_remove:
            print("[arp] pruned {} stale children (>7d missing)".format(len(to_remove)))

        print("[arp] {} kids in cache, {} discovered this round, {} missing".format(
            len(self._known_children),
            len(seen_ids),
            sum(1 for k in self._known_children.values() if k.get("missing_since")),
        ))

        # Enforce caps before returning
        self._enforce_cache_caps()
        # Persist to disk (debounced)
        self._save_children()

        return self._materialize_children()

    def _materialize_children(self):
        """Turn _known_children cache into the flat list format expected by
        _build_topology. Computes is_radio based on parent count and
        peer-link subnets.
        """
        import ipaddress
        import time as _t

        result = []

        # Collect peer-link subnets for radio rule (b)
        peer_subnets = []
        try:
            for link in self.nm.discover_links():
                try:
                    peer_subnets.append(
                        ipaddress.ip_network(link["subnet"], strict=False))
                except Exception:
                    pass
        except Exception:
            pass

        for cid, kid in self._known_children.items():
            # Label selection
            if kid["kind"] == "ap":
                if kid.get("sys_name"):
                    label = "{} ({})".format(kid["sys_name"], kid["ip"])
                else:
                    label = "{} ({})".format(kid["vendor"] or "AP", kid["ip"])
            else:
                label = "{} ({})".format(kid["vendor"] or "OLT", kid["ip"])

            # is_radio detection (2 rules)
            is_radio = False
            if len(kid["parent_hosts"]) >= 2:
                is_radio = True
            if not is_radio:
                try:
                    cip = ipaddress.ip_address(kid["ip"])
                    for sn in peer_subnets:
                        if cip in sn:
                            is_radio = True
                            break
                except Exception:
                    pass

            # Emit one row per parent
            for parent in kid["parent_hosts"]:
                result.append({
                    "parent_host": parent,
                    "child_id": cid,
                    "ip": kid["ip"],
                    "mac": kid["mac"],
                    "kind": kid["kind"],
                    "vendor": kid["vendor"],
                    "label": label,
                    "is_radio": is_radio,
                    "missing_since": kid.get("missing_since"),
                })

        return result


    # ---------- per-router routes (cached) ----------

    def routes_of(self, host):
        node = self.nm.routers.get(host)
        if node is None:
            return None
        now = time.time()
        c = self._routes_cache.get(host)
        if c and (now - c["ts"]) < self._routes_ttl:
            return c["value"]
        try:
            from routes import routes_payload
            data = routes_payload(host, node.community)
        except Exception as e:
            print("[routes_of] {}: {}".format(host, e))
            return None
        self._routes_cache[host] = {"value": data, "ts": now}
        return data

    # ---------- topology (cached) ----------

    def topology(self):
        # Serve the last good snapshot. The topology worker refreshes it
        # every 5 seconds in the background. If no snapshot exists yet
        # (during first few seconds after startup), build one immediately.
        if self._topology_cache["value"] is not None:
            return self._topology_cache["value"]
        result = self._build_topology()
        self._topology_cache = {"value": result, "ts": time.time()}
        return result

    def _build_topology(self):
        
        nodes = []
        edges = []

        # ---------------- router nodes -------------------------------
        routers_snapshot = list(self.nm.routers.values())

        # helper: comment lookup for a node's interfaces
        def iface_comment(node, iface_name):
            if node is None:
                return ""
            for i in (node.interfaces or []):
                if i.get("name") == iface_name:
                    return i.get("comment", "") or ""
            return ""

        for node in routers_snapshot:
            try:
                ok, _ms, _age = ping_monitor.get(node.host)
            except Exception:
                ok = None
            if ok is True:
                node_health = "up"
            elif ok is False:
                node_health = "down"
            else:
                node_health = "unknown"
            nodes.append({
                "id": node.host,
                "label": node.hostname or node.host,
                "ip": node.host,
                "kind": "router",
                "iface_count": len(node.interfaces or []),
                "connecting_iface": node.connecting_iface,
                "health": node_health,
            })

        # ---------------- peer-to-peer subnet links ------------------
        for link in self.cached_links():
            status = "up" if (link["a_ip"] and link["b_ip"]) else "unknown"
            edges.append({
                "id": link["id"],
                "source": link["a_host"],
                "target": link["b_host"],
                "subnet": link["subnet"],
                "a_hostname": link.get("a_hostname", link["a_host"]),
                "b_hostname": link.get("b_hostname", link["b_host"]),
                "a_iface": link["a_iface"],
                "a_iface_comment": iface_comment(
                    self.nm.routers.get(link["a_host"]), link["a_iface"]),
                "b_iface": link["b_iface"],
                "b_iface_comment": iface_comment(
                    self.nm.routers.get(link["b_host"]), link["b_iface"]),
                "a_ip": link["a_ip"],
                "b_ip": link["b_ip"],
                "a_rx": float(link.get("a_rx", 0)),
                "a_tx": float(link.get("a_tx", 0)),
                "b_rx": float(link.get("b_rx", 0)),
                "b_tx": float(link.get("b_tx", 0)),
                "link_rx": float(link.get("link_rx", 0)),
                "link_tx": float(link.get("link_tx", 0)),
                "status": status,
            })

        # ---------------- ping health --------------------------------
        # Register every interface IP on every edge as a ping target,
        # then attach health info to each edge.
        target_ips = set()
        for e in edges:
            if e.get("a_ip") and e["a_ip"] not in ("0.0.0.0/0", "0.0.0.0"):
                target_ips.add(e["a_ip"])
            if e.get("b_ip") and e["b_ip"] not in ("0.0.0.0/0", "0.0.0.0"):
                target_ips.add(e["b_ip"])
        # Ping every router's management IP so we can flag
        # unreachable routers on the node itself.
        for node in routers_snapshot:
            if node.host:
                target_ips.add(node.host)
        try:
            ping_monitor.set_targets(target_ips)
        except Exception:
            pass

        for e in edges:
            state, a_ok, b_ok, a_ms, b_ms = ping_monitor.health_for(
                e.get("a_ip"), e.get("b_ip"))
            e["health"] = state
            e["ping_a_ms"] = a_ms
            e["ping_b_ms"] = b_ms

        # ---------------- node health (router reachable?) -----------
        for n in nodes:
            # Skip synthetic roots
            if n["id"].startswith("__"):
                n["health"] = "unknown"
                continue
            ok, ms, age = ping_monitor.get(n["id"])
            if ok is True:
                n["health"] = "up"
            elif ok is False:
                n["health"] = "down"
            else:
                n["health"] = "unknown"

        # ---------------- wanted interfaces (for counter worker) ------
        # Tell the counter worker exactly which interfaces to poll so we
        # don't SNMP-walk 100 ifaces per router when only 3 are on edges.
        wanted_by_host = {}
        for e in edges:
            for side in ("a", "b"):
                host = e.get(side + "_host")
                iface = e.get(side + "_iface")
                if not host or not iface:
                    continue
                if host.startswith("__"):
                    continue
                wanted_by_host.setdefault(host, set()).add(iface)
        for host, iface_names in wanted_by_host.items():
            try:
                self.nm.set_wanted_ifaces(host, list(iface_names))
            except Exception as exc:
                print("[wanted_ifaces] {}: {}".format(host, exc))

        # ---------------- ARP children (OLTs / APs) ------------------
        try:
            arp_children = self._discover_arp_children()
        except Exception as e:
            print("[topology] arp discovery failed:", e)
            arp_children = []

        # Split into radio APs (2+ parents) and normal children
        radio_children = [c for c in arp_children if c.get("is_radio")]
        normal_children = [c for c in arp_children if not c.get("is_radio")]

        # --- Normal children: emit node + parent edge ---
        child_nodes = {}
        child_edges = []
        for c in normal_children:
            cid = c["child_id"]
            if cid not in child_nodes:
                child_nodes[cid] = {
                    "id": cid,
                    "label": c["label"],
                    "ip": c["ip"],
                    "kind": c["kind"],        # "olt" or "ap"
                    "mac": c["mac"],
                    "vendor": c["vendor"],
                    "iface_count": 0,
                    "connecting_iface": None,
                    "health": "up",
                }
            edge_id = "child|{}|{}".format(c["parent_host"], cid)
            child_edges.append({
                "id": edge_id,
                "source": c["parent_host"],
                "target": cid,
                "subnet": "arp",
                "a_hostname": c["parent_host"],
                "b_hostname": c["label"],
                "a_iface": "",
                "b_iface": "",
                "a_ip": c["parent_host"],
                "b_ip": c["ip"],
                "a_rx": 0.0, "a_tx": 0.0,
                "b_rx": 0.0, "b_tx": 0.0,
                "link_rx": 0.0, "link_tx": 0.0,
                "is_radio": False,
                "health": "unknown",
                "status": "up",
            })

        # --- Radio APs: merge into one edge between parent routers ---
        radio_groups = {}
        for c in radio_children:
            radio_groups.setdefault(c["child_id"], []).append(c)

        for child_id, entries in radio_groups.items():
            parents = sorted(set(e["parent_host"] for e in entries))
            if len(parents) < 2:
                # Not actually a radio — treat as normal
                meta = entries[0]
                if child_id not in child_nodes:
                    child_nodes[child_id] = {
                        "id": child_id,
                        "label": meta["label"],
                        "ip": meta["ip"],
                        "kind": meta["kind"],
                        "mac": meta["mac"],
                        "vendor": meta["vendor"],
                        "iface_count": 0,
                        "connecting_iface": None,
                        "health": "up",
                    }
                for e in entries:
                    child_edges.append({
                        "id": "child|{}|{}".format(e["parent_host"], child_id),
                        "source": e["parent_host"],
                        "target": child_id,
                        "subnet": "arp",
                        "a_hostname": e["parent_host"],
                        "b_hostname": meta["label"],
                        "a_iface": "", "b_iface": "",
                        "a_ip": e["parent_host"],
                        "b_ip": meta["ip"],
                        "a_rx": 0.0, "a_tx": 0.0,
                        "b_rx": 0.0, "b_tx": 0.0,
                        "link_rx": 0.0, "link_tx": 0.0,
                        "is_radio": False,
                        "health": "unknown",
                        "status": "up",
                    })
                continue

            meta = entries[0]
            # Emit one edge per adjacent pair in the chain
            # For 2 parents: 1 edge. For 3+: chain A-B, B-C, ...
            for i in range(len(parents) - 1):
                a, b = parents[i], parents[i + 1]
                node_a = self.nm.routers.get(a)
                node_b = self.nm.routers.get(b)

                # Find which iface on each side carries the AP's subnet
                a_iface, a_idx = self._iface_for_subnet(node_a, meta["ip"])
                b_iface, b_idx = self._iface_for_subnet(node_b, meta["ip"])

                # Look up rates
                a_rx = a_tx = b_rx = b_tx = 0.0
                if a_iface:
                    a_rx, a_tx, _, _ = self._radio_rate(a, a_iface)
                if b_iface:
                    b_rx, b_tx, _, _ = self._radio_rate(b, b_iface)

                edges.append({
                    "id": "radio|{}|{}|{}".format(a, b, child_id),
                    "source": a,
                    "target": b,
                    "subnet": "radio",
                    "is_radio": True,
                    "ap_mac": meta["mac"],
                    "ap_ip": meta["ip"],
                    "ap_label": meta["label"],
                    "ap_vendor": meta["vendor"],
                    "a_hostname": (node_a.hostname if node_a else a),
                    "b_hostname": (node_b.hostname if node_b else b),
                    "a_iface": a_iface or "",
                    "b_iface": b_iface or "",
                    "a_iface_comment": iface_comment(node_a, a_iface) if a_iface else "",
                    "b_iface_comment": iface_comment(node_b, b_iface) if b_iface else "",
                    "a_ip": meta["ip"],
                    "b_ip": "0.0.0.0/0",
                    "a_rx": a_rx, "a_tx": a_tx,
                    "b_rx": b_rx, "b_tx": b_tx,
                    "link_rx": a_rx + b_rx,
                    "link_tx": a_tx + b_tx,
                    "health": "unknown",
                    "status": "up",
                })

        nodes.extend(child_nodes.values())
        edges.extend(child_edges)

        # ---------------- dedupe --------------------------------------
        seen_n = set()
        uniq_nodes = []
        for n in nodes:
            if n["id"] not in seen_n:
                seen_n.add(n["id"])
                uniq_nodes.append(n)

        seen_e = set()
        uniq_edges = []
        for e in edges:
            if e["id"] not in seen_e:
                seen_e.add(e["id"])
                uniq_edges.append(e)

        return {
            "nodes": uniq_nodes,
            "edges": uniq_edges,
            "generated_at": time.time(),
        }


    # ---------- poller ----------

    def _refresh_topology(self):
        """Recompute the topology JSON. Reads only from caches."""
        try:
            result = self._build_topology()
            self._topology_cache = {"value": result, "ts": time.time()}
        except Exception as e:
            print("[worker:topology] error:", e)

    def _refresh_links(self):
        """Recompute peer-link snapshot from cached counters/IPs.

        On failure, clear _last_links so the API returns empty rather
        than serving stale values for another cycle.
        """
        try:
            snaps = self.snapshot_links()
            self._last_links = {s["id"]: s for s in snaps}
        except Exception as e:
            print("[worker:links] error:", e)
            # Don't keep stale data — clear it so the next successful
            # pass starts clean.
            self._last_links = {}

    def start_poller(self, interval=5):
        if self._running:
            return
        self._running = True

        # 1. Counter worker — walks all interfaces every 5s
        self._counter_worker = Worker(
            "counters", self.nm.refresh_counters, 5.0)
        self._counter_worker.start()

        # 2. IP worker — walks routing tables every 20s
        self._ip_worker = Worker(
            "ips", self.nm.refresh_ips, 20.0)
        self._ip_worker.start()

        # 3. Link worker — rebuilds peer-link cache from counters every 5s
        self._link_worker = Worker(
            "links", self._refresh_links, 5.0)
        self._link_worker.start()

        # 4. Topology worker — rebuilds graph JSON every 5s
        self._topology_worker = Worker(
            "topology", self._refresh_topology, 5.0)
        self._topology_worker.start()

        # 5. Ping monitor — separate thread, already has its own loop
        try:
            ping_monitor.start()
        except Exception as e:
            print("[service] could not start ping_monitor:", e)

    def stop_poller(self):
        self._running = False
        for w in (self._counter_worker, self._ip_worker,
                  self._link_worker, self._topology_worker):
            if w:
                w.stop()
        try:
            ping_monitor.stop()
        except Exception:
            pass

    def worker_status(self):
        return {
            "counters": self._counter_worker.status() if self._counter_worker else None,
            "ips": self._ip_worker.status() if self._ip_worker else None,
            "links": self._link_worker.status() if self._link_worker else None,
            "topology": self._topology_worker.status() if self._topology_worker else None,
        }

    def cached_links(self):
        if self._last_links:
            return list(self._last_links.values())
        return self.snapshot_links()


service = NetMapService()
