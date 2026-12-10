#!/usr/bin/env python3
"""
routes.py - MikroTik route inspector.

Refactored to accept host/community as arguments. No sleeps in the
hot path - returns counters, caller diffs them.
"""

import subprocess
import ipaddress
import sys

from rt1 import is_rt1_iface, RT1_VLAN_MIN, RT1_VLAN_MAX


DEFAULT_HOST = "192.168.44.1"
DEFAULT_COMMUNITY = "public"
TIMEOUT = 15
RETRIES = 1


def _run(cmd, timeout):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def walk(oid, host, community):
    cmd = ["snmpbulkwalk", "-v2c", "-c", community,
           "-t", str(TIMEOUT), "-r", str(RETRIES), host, oid]
    return _run(cmd, TIMEOUT + 10)


def get(oid, host, community):
    cmd = ["snmpget", "-v2c", "-c", community,
           "-t", str(TIMEOUT), "-r", str(RETRIES), host, oid]
    return _run(cmd, TIMEOUT + 5)


def val(line):
    if "=" not in line:
        return None
    v = line.split("=", 1)[1].strip()
    if ":" in v:
        v = v.split(":", 1)[1].strip()
    return v.strip('"')


def strip_iso(s):
    return s[4:] if s.startswith("iso.") else s


def mask_to_prefix(m):
    try:
        return sum(bin(int(x)).count("1") for x in m.split("."))
    except Exception:
        return 0


def get_iface_maps(host, community):
    idx2name = {}
    name2idx = {}
    for line in walk("1.3.6.1.2.1.2.2.1.2", host, community).split("\n"):
        if "=" not in line:
            continue
        parts = strip_iso(line.split("=", 1)[0].strip()).split(".")
        if len(parts) < 10:
            continue
        idx = parts[9]
        name = val(line)
        if name:
            idx2name[idx] = name
            name2idx[name] = idx
    return idx2name, name2idx


def get_ip_addresses(host, community):
    idx2name, _ = get_iface_maps(host, community)
    ips = []
    for line in walk("1.3.6.1.2.1.4.20.1.1", host, community).split("\n"):
        if "=" not in line:
            continue
        parts = strip_iso(line.split("=", 1)[0].strip()).split(".")
        if len(parts) < 13:
            continue
        ips.append(".".join(parts[9:13]))

    ip_ifindex, ip_mask = {}, {}
    for line in walk("1.3.6.1.2.1.4.20.1.2", host, community).split("\n"):
        if "=" not in line:
            continue
        parts = strip_iso(line.split("=", 1)[0].strip()).split(".")
        if len(parts) < 13:
            continue
        ip_ifindex[".".join(parts[9:13])] = val(line)
    for line in walk("1.3.6.1.2.1.4.20.1.3", host, community).split("\n"):
        if "=" not in line:
            continue
        parts = strip_iso(line.split("=", 1)[0].strip()).split(".")
        if len(parts) < 13:
            continue
        ip_mask[".".join(parts[9:13])] = val(line)

    result = {}
    for ip in ips:
        ifidx = ip_ifindex.get(ip)
        name = idx2name.get(ifidx, "if{}".format(ifidx))
        mask = ip_mask.get(ip, "255.255.255.255")
        try:
            net = ipaddress.ip_network("{}/{}".format(ip, mask), strict=False)
            prefix = "/{}".format(net.prefixlen)
            network = str(net.network_address)
        except Exception:
            prefix, network = "?", "?"
        result[name] = {
            "ip": ip, "mask": mask,
            "prefix": prefix, "network": network,
            "ifindex": ifidx,
        }
    return result


PROTO_MAP = {
    "1": "other", "2": "local", "3": "netmgmt", "4": "icmp",
    "8": "rip", "13": "ospf", "14": "bgp",
    "18": "static", "19": "connected",
}
TYPE_MAP = {"1": "other", "2": "reject", "3": "local", "4": "remote"}


def parse_route_index(parts):
    if len(parts) < 23:
        return None
    return (
        ".".join(parts[10:14]),
        ".".join(parts[14:18]),
        parts[18],
        ".".join(parts[19:23]),
    )


def get_routes(host, community):
    iface_ips = get_ip_addresses(host, community)
    subnet_map = {}
    for name, d in iface_ips.items():
        try:
            net = ipaddress.ip_network(
                "{}/{}".format(d["ip"], d["mask"]), strict=False)
            subnet_map[net] = name
        except Exception:
            pass

    def iface_for(gw):
        if gw == "0.0.0.0":
            return "direct"
        try:
            ip = ipaddress.ip_address(gw)
            for net, name in subnet_map.items():
                if ip in net:
                    return name
        except Exception:
            pass
        return "unknown"

    BASE = "1.3.6.1.2.1.4.24.4.1"
    routes = {}

    for line in walk("{}.1".format(BASE), host, community).split("\n"):
        if "=" not in line:
            continue
        parts = strip_iso(line.split("=", 1)[0].strip()).split(".")
        idx = parse_route_index(parts)
        if not idx:
            continue
        routes[idx] = {
            "dest": idx[0], "mask": idx[1],
            "tos": idx[2], "gw": idx[3],
            "metric": "-", "proto": "-", "type": "-",
        }

    for col, field in [("11", "metric"), ("7", "proto"), ("6", "type")]:
        for line in walk("{}.{}".format(BASE, col), host, community).split("\n"):
            if "=" not in line:
                continue
            parts = strip_iso(line.split("=", 1)[0].strip()).split(".")
            idx = parse_route_index(parts)
            if idx and idx in routes:
                routes[idx][field] = val(line)

    out = []
    for idx, r in routes.items():
        r["iface"] = iface_for(r["gw"])
        r["cidr"] = "{}/{}".format(r["dest"], mask_to_prefix(r["mask"]))
        r["proto_name"] = PROTO_MAP.get(r["proto"], r["proto"])
        r["type_name"] = TYPE_MAP.get(r["type"], r["type"])
        r["is_rt1"] = is_rt1_iface(r["iface"])
        out.append(r)
    return out


def get_iface_counters(ifindex, host, community):
    def c(suffix):
        return val(get("1.3.6.1.2.1.2.2.1.{}.{}".format(suffix, ifindex),
                       host, community))
    try:
        rx = int(c(10)) if c(10) else 0
    except Exception:
        rx = 0
    try:
        tx = int(c(16)) if c(16) else 0
    except Exception:
        tx = 0
    return rx, tx


def routes_payload(host, community):
    routes = get_routes(host, community)
    _, name2idx = get_iface_maps(host, community)
    rt1_ifaces = sorted(set(r["iface"] for r in routes if r["is_rt1"]))

    iface_counters = {}
    for name in rt1_ifaces:
        idx = name2idx.get(name)
        if not idx:
            continue
        rx, tx = get_iface_counters(idx, host, community)
        iface_counters[name] = {"ifindex": idx, "rx": rx, "tx": tx}

    return {
        "host": host,
        "routes": routes,
        "rt1_ifaces": rt1_ifaces,
        "iface_counters": iface_counters,
    }


def view_all(routes, show_rt1_only=False):
    filtered = [r for r in routes if (not show_rt1_only) or r["is_rt1"]]
    title = "ALL ROUTES" if not show_rt1_only else "RT1 ROUTES"
    print("\n" + "=" * 100)
    print(" {} ({})".format(title, len(filtered)))
    print("=" * 100)
    for r in sorted(filtered,
                    key=lambda x: (mask_to_prefix(x["mask"]), x["dest"])):
        tag = " RT1" if r["is_rt1"] else ""
        print("{:<24} {:<18} {:<26} {:<10} {:<8}{}".format(
            r["cidr"], r["gw"], r["iface"], r["proto_name"],
            r["metric"], tag))


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print("Usage: python3 routes.py [host] [community] all")
        return

    host = DEFAULT_HOST
    community = DEFAULT_COMMUNITY

    if len(args) >= 1 and args[0].count(".") == 3:
        host = args[0]
        args = args[1:]
    if len(args) >= 1 and args[0] not in ("all", "rt1-only"):
        community = args[0]
        args = args[1:]

    print("Fetching routes from {} ...".format(host))
    routes = get_routes(host, community)
    print("  {} routes".format(len(routes)))
    cmd = (args[0] if args else "all").lower()
    if cmd == "all":
        view_all(routes)
    elif cmd == "rt1-only":
        view_all(routes, show_rt1_only=True)
    else:
        print("Unknown command")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped")
