#!/usr/bin/env python3
"""
MikroTik SNMP Module
Importable functions for querying MikroTik routers via SNMP

Usage:
    from mikrotik_snmp import MikroTikSNMP

    mt = MikroTikSNMP("192.168.44.1")

    # Get interface IP
    info = mt.get_interface_ip("vlan63")
    print(info['ip'])         # 192.168.91.74
    print(info['network'])    # 192.168.91.72

    # Get next-hop for a destination
    route = mt.get_route("0.0.0.0/0")
    print(route['gateway'])   # 192.168.91.73
    print(route['interface']) # vlan63

    # Or find route by IP
    route = mt.get_route_for_ip("8.8.8.8")
"""

import subprocess
import ipaddress
import re

# ---------- Defaults ----------
DEFAULT_COMMUNITY = "public"
DEFAULT_TIMEOUT = 3


class MikroTikSNMP:
    """
    Query MikroTik routers via SNMP.
    Caches interface map and routing table for fast lookups.
    """

    # ---------- Class constants ----------
    OID_IFDESCR          = '1.3.6.1.2.1.2.2.1.2'
    OID_IPADENTADDR      = '1.3.6.1.2.1.4.20.1.1'
    OID_IPADENTIFINDEX   = '1.3.6.1.2.1.4.20.1.2'
    OID_IPADENTNETMASK   = '1.3.6.1.2.1.4.20.1.3'
    OID_IPROUTETABLE     = '1.3.6.1.2.1.4.24.4.1'
    OID_SYSNAME          = '1.3.6.1.2.1.1.5.0'

    PROTO_MAP = {
        '1': 'other',  '2': 'local',     '3': 'netmgmt',
        '4': 'icmp',   '8': 'rip',       '13': 'ospf',
        '14': 'bgp',   '18': 'static',   '19': 'connected',
    }

    # ---------- Init ----------
    def __init__(self, host, community=DEFAULT_COMMUNITY, timeout=DEFAULT_TIMEOUT):
        self.host = host
        self.community = community
        self.timeout = timeout

        # Caches
        self._idx2name        = None   # {ifIndex: name}
        self._name2idx        = None   # {name: ifIndex}
        self._ip_info         = None   # {iface: {ip, mask, prefix, network, ...}}
        self._routes          = None   # list of route dicts
        self._subnet_to_iface = None   # {ip_network: iface_name}

    # ---------- Low-level SNMP ----------
    def _walk(self, oid):
        cmd = ['snmpbulkwalk', '-v2c', '-c', self.community,
               '-t', str(self.timeout), '-r', '1', self.host, oid]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=self.timeout + 5)
            return r.stdout if r.returncode == 0 else ""
        except Exception:
            return ""

    def _get(self, oid):
        cmd = ['snmpget', '-v2c', '-c', self.community,
               '-t', '10', '-r', '1', self.host, oid]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
            return r.stdout if r.returncode == 0 else ""
        except Exception:
            return ""

    @staticmethod
    def _val(line):
        if '=' not in line:
            return None
        v = line.split('=', 1)[1].strip()
        if ':' in v:
            v = v.split(':', 1)[1].strip()
        return v.strip('"')

    @staticmethod
    def _strip_iso(s):
        return s[4:] if s.startswith("iso.") else s

    @staticmethod
    def _mask_to_prefix(mask):
        try:
            return sum(bin(int(x)).count('1') for x in mask.split('.'))
        except Exception:
            return 0

    # ---------- Build caches ----------
    def _build_iface_map(self, force=False):
        if self._idx2name is not None and not force:
            return

        idx2name = {}
        for line in self._walk(self.OID_IFDESCR).split('\n'):
            if '=' not in line:
                continue
            parts = self._strip_iso(line.split('=', 1)[0].strip()).split('.')
            if len(parts) < 10:
                continue
            idx2name[parts[9]] = self._val(line)

        self._idx2name = idx2name
        self._name2idx = {v: k for k, v in idx2name.items()}

    def _build_ip_info(self, force=False):
        if self._ip_info is not None and not force:
            return

        self._build_iface_map(force)
        idx2name = self._idx2name

        # IPs
        ips = []
        for line in self._walk(self.OID_IPADENTADDR).split('\n'):
            if '=' not in line:
                continue
            parts = self._strip_iso(line.split('=', 1)[0].strip()).split('.')
            if len(parts) < 13:
                continue
            ips.append('.'.join(parts[9:13]))

        # IP → ifIndex
        ip_ifidx = {}
        for line in self._walk(self.OID_IPADENTIFINDEX).split('\n'):
            if '=' not in line:
                continue
            parts = self._strip_iso(line.split('=', 1)[0].strip()).split('.')
            if len(parts) < 13:
                continue
            ip_ifidx['.'.join(parts[9:13])] = self._val(line)

        # IP → mask
        ip_mask = {}
        for line in self._walk(self.OID_IPADENTNETMASK).split('\n'):
            if '=' not in line:
                continue
            parts = self._strip_iso(line.split('=', 1)[0].strip()).split('.')
            if len(parts) < 13:
                continue
            ip_mask['.'.join(parts[9:13])] = self._val(line)

        # Build result
        result = {}
        subnet_map = {}

        for ip in ips:
            ifidx = ip_ifidx.get(ip)
            name  = idx2name.get(ifidx, f'if{ifidx}')
            mask  = ip_mask.get(ip, '255.255.255.255')

            try:
                net = ipaddress.ip_network(f"{ip}/{mask}", strict=False)
                prefix    = f"/{net.prefixlen}"
                network   = str(net.network_address)
                broadcast = str(net.broadcast_address)
                if net.prefixlen <= 30:
                    hosts = list(net.hosts())
                    first = str(hosts[0]) if hosts else '-'
                    last  = str(hosts[-1]) if hosts else '-'
                    usable = f"{first} - {last}"
                else:
                    usable = ip
                subnet_map[net] = name
            except Exception:
                prefix = network = broadcast = usable = '?'

            result[name] = {
                'iface':     name,
                'ip':        ip,
                'mask':      mask,
                'prefix':    prefix,
                'network':   network,
                'broadcast': broadcast,
                'usable':    usable,
            }

        self._ip_info = result
        self._subnet_to_iface = subnet_map

    def _build_routes(self, force=False):
        if self._routes is not None and not force:
            return

        self._build_ip_info(force)
        subnet_map = self._subnet_to_iface

        def iface_for(gw):
            if gw == '0.0.0.0':
                return 'direct'
            try:
                ip = ipaddress.ip_address(gw)
                for net, name in subnet_map.items():
                    if ip in net:
                        return name
            except Exception:
                pass
            return 'unknown'

        BASE = self.OID_IPROUTETABLE

        # Parse route index helper
        def parse_idx(parts):
            if len(parts) < 23:
                return None
            return (
                '.'.join(parts[10:14]),  # dest
                '.'.join(parts[14:18]),  # mask
                parts[18],               # tos
                '.'.join(parts[19:23]),  # gw
            )

        # Column 1: dest/mask/tos/gw
        routes = {}
        for line in self._walk(f'{BASE}.1').split('\n'):
            if '=' not in line:
                continue
            parts = self._strip_iso(line.split('=', 1)[0].strip()).split('.')
            idx = parse_idx(parts)
            if not idx:
                continue
            routes[idx] = {
                'dest': idx[0], 'mask': idx[1], 'tos': idx[2], 'gw': idx[3],
                'metric': '-', 'proto': '-', 'type': '-',
            }

        # Column 11: metric
        for line in self._walk(f'{BASE}.11').split('\n'):
            if '=' not in line:
                continue
            parts = self._strip_iso(line.split('=', 1)[0].strip()).split('.')
            idx = parse_idx(parts)
            if idx and idx in routes:
                routes[idx]['metric'] = self._val(line)

        # Column 7: proto
        for line in self._walk(f'{BASE}.7').split('\n'):
            if '=' not in line:
                continue
            parts = self._strip_iso(line.split('=', 1)[0].strip()).split('.')
            idx = parse_idx(parts)
            if idx and idx in routes:
                routes[idx]['proto'] = self._val(line)

        # Column 6: type
        for line in self._walk(f'{BASE}.6').split('\n'):
            if '=' not in line:
                continue
            parts = self._strip_iso(line.split('=', 1)[0].strip()).split('.')
            idx = parse_idx(parts)
            if idx and idx in routes:
                routes[idx]['type'] = self._val(line)

        out = []
        for idx, r in routes.items():
            r['iface'] = iface_for(r['gw'])
            r['cidr']  = f"{r['dest']}/{self._mask_to_prefix(r['mask'])}"
            r['proto_name'] = self.PROTO_MAP.get(r['proto'], r['proto'])
            out.append(r)

        self._routes = out

    # ---------- Public API ----------
    def get_hostname(self):
        """Return router hostname via SNMP."""
        out = self._get(self.OID_SYSNAME)
        return self._val(out) or self.host

    def get_interfaces(self):
        """Return list of all interface names."""
        self._build_iface_map()
        return list(self._idx2name.values())

    def get_interface_ip(self, interface_name):
        """
        Get IP details for a named interface.

        Returns dict or None:
            {'iface', 'ip', 'mask', 'prefix', 'network', 'broadcast', 'usable'}
        """
        self._build_ip_info()
        return self._ip_info.get(interface_name)

    def get_all_ips(self):
        """Return {iface: {ip, mask, ...}} for all interfaces with IPs."""
        self._build_ip_info()
        return dict(self._ip_info)

    def get_ip_to_interface_map(self):
        """Return {ip: iface_name} for all router IPs."""
        self._build_ip_info()
        return {d['ip']: name for name, d in self._ip_info.items()}

    def get_routes(self, refresh=False):
        """Return list of all routes."""
        self._build_routes(refresh)
        return list(self._routes)

    def get_route(self, destination):
        """
        Find the route matching a specific destination.

        destination can be:
          - '0.0.0.0/0'    exact CIDR
          - '0.0.0.0'      defaults to /32 unless a matching route is found
          - '192.168.91.0/29'

        Returns dict or None:
            {'cidr', 'gw', 'iface', 'metric', 'proto_name', ...}
        """
        self._build_routes()

        # Normalize
        dest = destination.strip()
        if '/' not in dest:
            # If input is a network without prefix, try to find best match
            try:
                ip = ipaddress.ip_address(dest)
                # Exact match on dest field first
                for r in self._routes:
                    if r['dest'] == dest:
                        return r
            except Exception:
                return None
            # Fall back to best-match lookup
            return self.get_route_for_ip(dest)

        # Parse CIDR
        try:
            target = ipaddress.ip_network(dest, strict=False)
        except Exception:
            return None

        for r in self._routes:
            try:
                net = ipaddress.ip_network(r['cidr'], strict=False)
                if net == target:
                    return r
            except Exception:
                continue
        return None

    def get_route_for_ip(self, ip):
        """
        Find the best (longest-prefix) route for a destination IP.

        Returns dict or None.
        """
        self._build_routes()
        try:
            target = ipaddress.ip_address(ip)
        except Exception:
            return None

        best = None
        best_prefix = -1
        for r in self._routes:
            try:
                net = ipaddress.ip_network(r['cidr'], strict=False)
                if target in net and net.prefixlen > best_prefix:
                    best = r
                    best_prefix = net.prefixlen
            except Exception:
                continue
        return best

    def get_next_hop(self, destination):
        """
        Shortcut: get gateway IP for a destination.

        Example:
            mt.get_next_hop('0.0.0.0/0')   → '192.168.91.73'
            mt.get_next_hop('8.8.8.8')     → '192.168.91.73'
        """
        if '/' in destination:
            r = self.get_route(destination)
        else:
            r = self.get_route_for_ip(destination)
        return r['gw'] if r else None

    def get_route_interface(self, destination):
        """
        Shortcut: get outgoing interface for a destination.

        Example:
            mt.get_route_interface('0.0.0.0/0')  → 'vlan63'
        """
        if '/' in destination:
            r = self.get_route(destination)
        else:
            r = self.get_route_for_ip(destination)
        return r['iface'] if r else None

    def get_interface_for_ip(self, ip):
        """
        Return which interface owns a specific IP (as a local IP).

        Example:
            mt.get_interface_for_ip('192.168.44.1')  → 'bridge1'
        """
        self._build_ip_info()
        ip_to_iface = {d['ip']: name for name, d in self._ip_info.items()}
        return ip_to_iface.get(ip)

    def find_routes_by_interface(self, interface_name, partial=True):
        """Return routes exiting through a given interface."""
        self._build_routes()
        if partial:
            return [r for r in self._routes
                    if interface_name.lower() in r['iface'].lower()]
        return [r for r in self._routes if r['iface'] == interface_name]

    def find_routes_by_proto(self, proto):
        """Return routes by protocol name (e.g. 'ospf', 'static', 'connected')."""
        self._build_routes()
        return [r for r in self._routes if r['proto_name'] == proto.lower()]

    def find_routes_by_prefix(self, prefix):
        """Return routes whose dest starts with a prefix (e.g. '41.79')."""
        self._build_routes()
        return [r for r in self._routes if r['dest'].startswith(prefix)]

    # ---------- Display helpers ----------
    def print_ips(self):
        self._build_ip_info()
        print(f"\n{'='*120}")
        print(f" IP ADDRESSES - {self.host}")
        print(f"{'='*120}")
        print(f"{'Interface':<26} {'IP':<16} {'Mask':<16} {'Prefix':<7} "
              f"{'Network':<18} {'Broadcast':<18} {'Usable':<28}")
        print("-"*120)
        for name in sorted(self._ip_info):
            d = self._ip_info[name]
            print(f"{name:<26} {d['ip']:<16} {d['mask']:<16} {d['prefix']:<7} "
                  f"{d['network']:<18} {d['broadcast']:<18} {d['usable']:<28}")
        print("="*120)

    def print_routes(self):
        self._build_routes()
        print(f"\n{'='*110}")
        print(f" ROUTES - {self.host}  ({len(self._routes)} routes)")
        print(f"{'='*110}")
        print(f"{'Destination':<24} {'Gateway':<18} {'Interface':<26} "
              f"{'Proto':<10} {'Metric':<8}")
        print("-"*110)
        for r in sorted(self._routes,
                        key=lambda x: (self._mask_to_prefix(x['mask']), x['dest'])):
            print(f"{r['cidr']:<24} {r['gw']:<18} {r['iface']:<26} "
                  f"{r['proto_name']:<10} {r['metric']:<8}")
        print("="*110)


# ============================================================
# CLI for quick testing
# ============================================================
def _cli():
    import sys
    if len(sys.argv) < 3:
        print("Usage:")
        print("  python3 mikrotik_snmp.py <router_ip> <command> [args]")
        print()
        print("Commands:")
        print("  hostname                       - show router hostname")
        print("  ips                            - list all interface IPs")
        print("  routes                         - list all routes")
        print("  ip <interface>                 - IP info for an interface")
        print("  iface <ip>                     - which interface owns this IP")
        print("  route <destination>            - find route by CIDR or IP")
        print("  nexthop <destination>          - next-hop for a destination")
        print("  route-iface <destination>      - outgoing interface for a destination")
        print("  by-iface <interface>           - routes via an interface")
        print("  by-proto <proto>               - routes by protocol")
        print("  by-prefix <prefix>             - routes matching a prefix")
        sys.exit(1)

    host = sys.argv[1]
    cmd  = sys.argv[2].lower()
    args = sys.argv[3:]

    mt = MikroTikSNMP(host)

    if cmd == 'hostname':
        print(mt.get_hostname())
    elif cmd == 'ips':
        mt.print_ips()
    elif cmd == 'routes':
        mt.print_routes()
    elif cmd == 'ip' and args:
        d = mt.get_interface_ip(args[0])
        if d:
            for k, v in d.items():
                print(f"{k:12}: {v}")
        else:
            print(f"No IP found for interface '{args[0]}'")
    elif cmd == 'iface' and args:
        name = mt.get_interface_for_ip(args[0])
        print(name if name else f"No interface owns IP {args[0]}")
    elif cmd == 'route' and args:
        r = mt.get_route(args[0])
        if r:
            for k in ('cidr', 'gw', 'iface', 'metric', 'proto_name'):
                print(f"{k:12}: {r[k]}")
        else:
            print(f"No route matches {args[0]}")
    elif cmd == 'nexthop' and args:
        print(mt.get_next_hop(args[0]) or 'not found')
    elif cmd == 'route-iface' and args:
        print(mt.get_route_interface(args[0]) or 'not found')
    elif cmd == 'by-iface' and args:
        for r in mt.find_routes_by_interface(args[0]):
            print(f"{r['cidr']:<24} via {r['gw']:<18} ({r['proto_name']}, metric={r['metric']})")
    elif cmd == 'by-proto' and args:
        for r in mt.find_routes_by_proto(args[0]):
            print(f"{r['cidr']:<24} via {r['gw']:<18} iface={r['iface']}")
    elif cmd == 'by-prefix' and args:
        for r in mt.find_routes_by_prefix(args[0]):
            print(f"{r['cidr']:<24} via {r['gw']:<18} iface={r['iface']}")
    else:
        print(f"Unknown command: {cmd}")


if __name__ == "__main__":
    _cli()
