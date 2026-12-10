#!/usr/bin/env python3
"""
MikroTik Interface Traffic Monitor - Command Line Version
Usage: python3 app.py <router_ip> [community_string]
Example: python3 app.py 192.168.44.1
"""

import subprocess
import time
import os
import sys
from datetime import datetime

# ---------- CONFIGURATION ----------
DEFAULT_COMMUNITY = "public"
POLL_INTERVAL = 5       # Seconds between polls
RATE_MULTIPLIER = 10    # Multiply rates by 10
SNMP_TIMEOUT = 15       # Timeout per SNMP call
SNMP_RETRIES = 2
DEBUG = False           # Set True for verbose SNMP debugging
# ------------------------------------


class MikroTikInterfaceMonitor:
    def __init__(self, host, community="public"):
        self.host = host
        self.community = community
        self.previous_data = {}
        self.interface_comments = {}

    # ---------- SNMP helpers ----------
    def _run(self, cmd, timeout):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return r
        except subprocess.TimeoutExpired:
            if DEBUG:
                print(f"[SNMP TIMEOUT] {' '.join(cmd)}")
            return None
        except Exception as e:
            if DEBUG:
                print(f"[SNMP ERROR] {e}")
            return None

    def snmp_walk(self, oid):
        """Walk an OID. Try snmpbulkwalk first, fall back to snmpwalk."""
        # 1) snmpbulkwalk
        cmd = ['snmpbulkwalk', '-v2c', '-c', self.community,
               '-t', str(SNMP_TIMEOUT), '-r', str(SNMP_RETRIES),
               self.host, oid]
        if DEBUG:
            print(f"[WALK] {' '.join(cmd)}")
        r = self._run(cmd, SNMP_TIMEOUT + 20)
        if r is not None and r.returncode == 0 and r.stdout.strip():
            return r.stdout
        if r is not None and r.returncode != 0 and DEBUG:
            print(f"[WALK FAILED] {r.stderr.strip()[:200]}")

        # 2) snmpwalk fallback
        cmd = ['snmpwalk', '-v2c', '-c', self.community,
               '-t', str(SNMP_TIMEOUT), '-r', str(SNMP_RETRIES),
               self.host, oid]
        if DEBUG:
            print(f"[WALK-FB] {' '.join(cmd)}")
        r = self._run(cmd, SNMP_TIMEOUT + 20)
        if r is not None and r.returncode == 0 and r.stdout.strip():
            return r.stdout

        return None

    def snmp_get(self, oid):
        """Get a single OID."""
        cmd = ['snmpget', '-v2c', '-c', self.community,
               '-t', str(SNMP_TIMEOUT), '-r', str(SNMP_RETRIES),
               self.host, oid]
        r = self._run(cmd, SNMP_TIMEOUT + 10)
        if r is not None and r.returncode == 0:
            return r.stdout
        return None

    def parse_value(self, snmp_output):
        if not snmp_output:
            return None
        if '=' in snmp_output:
            value_part = snmp_output.split('=', 1)[1].strip()
            if ':' in value_part:
                parts = value_part.split(':', 1)
                if len(parts) == 2:
                    value = parts[1].strip()
                    if value.startswith('"') and value.endswith('"'):
                        value = value[1:-1]
                    return value
            return value_part
        return None

    def _walk_map(self, oid):
        """Walk an OID and return {index_suffix: value}.

        Handles both single-index (ifDescr) and compound-index
        (ipNetToMediaTable) tables. Detects snmpwalk output format by
        trying several prefix candidates.
        """
        out = self.snmp_walk(oid)
        result = {}
        if not out:
            if DEBUG:
                print(f"[WALK_EMPTY] {oid}")
            return result

        # Build candidate prefixes. snmpwalk typically emits
        # "iso.<oid-without-leading-1>.<suffix>", but the format can
        # vary — we try every plausible variant.
        oid_stripped = oid[2:] if oid.startswith("1.") else oid
        candidates = [
            f"iso.{oid_stripped}.",
            f"{oid_stripped}.",
            f".{oid}.",
            f"iso.{oid}.",
            f"{oid}.",
        ]

        for line in out.split("\n"):
            if "=" not in line:
                continue
            oid_part = line.split("=", 1)[0].strip()

            idx = None
            for cand in candidates:
                if oid_part.startswith(cand):
                    idx = oid_part[len(cand):]
                    break
            if idx is None:
                if DEBUG:
                    print(f"[WALK_UNMATCHED] {oid_part!r}")
                idx = oid_part.split(".")[-1]

            v = self.parse_value(line)
            if v is not None:
                result[idx] = v
        return result


    # ---------- Discover all interfaces (bulk) ----------
    def get_all_interfaces(self):
        """Fetch ALL interfaces in 7 walks instead of N*5 gets."""
        if DEBUG:
            print(f"\n[DEBUG] Fetching interfaces from {self.host}...")

        # Walk everything once
        idx2name    = self._walk_map('1.3.6.1.2.1.2.2.1.2')    # ifDescr
        idx2type    = self._walk_map('1.3.6.1.2.1.2.2.1.3')    # ifType
        idx2status  = self._walk_map('1.3.6.1.2.1.2.2.1.8')    # ifOperStatus
        idx2speed   = self._walk_map('1.3.6.1.2.1.2.2.1.5')    # ifSpeed
        idx2rx      = self._walk_map('1.3.6.1.2.1.2.2.1.10')   # ifInOctets
        idx2tx      = self._walk_map('1.3.6.1.2.1.2.2.1.16')   # ifOutOctets
        idx2comment = self._walk_map('1.3.6.1.2.1.31.1.1.1.18') # ifAlias

        if DEBUG:
            print(f"[DEBUG] ifDescr entries:   {len(idx2name)}")
            print(f"[DEBUG] ifType entries:    {len(idx2type)}")
            print(f"[DEBUG] ifOperStatus:      {len(idx2status)}")
            print(f"[DEBUG] ifSpeed:           {len(idx2speed)}")
            print(f"[DEBUG] ifInOctets:        {len(idx2rx)}")
            print(f"[DEBUG] ifOutOctets:       {len(idx2tx)}")
            print(f"[DEBUG] ifAlias:           {len(idx2comment)}")

        if not idx2name:
            print("No interface data found")
            return []

        # IANA ifType → friendly name
        type_names = {
            '1':   'Other',
            '6':   'Ethernet',
            '7':   'Ethernet',
            '23':  'PPP',
            '24':  'Loopback',
            '53':  'Bridge',
            '54':  'L2TP',
            '131': 'Tunnel',
            '135': 'L2TP',
            '136': 'VLAN',
            '161': 'Bonded',
            '166': 'Wireless',
            '188': 'Bonded',
            '209': 'Tunnel',
        }

        def to_int(v):
            try:
                return int(v)
            except Exception:
                return 0

        interfaces = []
        for idx, name in idx2name.items():
            iftype = idx2type.get(idx, '1')
            iface_type = type_names.get(iftype, 'Other')

            # Fallback classification by name
            if iface_type == 'Other':
                n = name.lower()
                if 'bond' in n or 'lag' in n or 'smartgroup' in n:
                    iface_type = 'Bonded'
                elif 'vlan' in n:
                    iface_type = 'VLAN'
                elif 'bridge' in n:
                    iface_type = 'Bridge'
                elif 'ether' in n or 'sfp' in n or 'combo' in n:
                    iface_type = 'Ethernet'
                elif 'ppp' in n:
                    iface_type = 'PPP'
                elif 'wlan' in n or 'wifi' in n:
                    iface_type = 'Wireless'
                elif 'tunnel' in n or 'gre' in n or 'eoip' in n:
                    iface_type = 'Tunnel'
                elif n == 'lo' or 'loopback' in n:
                    iface_type = 'Loopback'

            interfaces.append({
                'index': idx,
                'name': name,
                'type': iface_type,
                'status': idx2status.get(idx, '2'),
                'speed': idx2speed.get(idx, '0'),
                'rx_bytes': to_int(idx2rx.get(idx, '0')),
                'tx_bytes': to_int(idx2tx.get(idx, '0')),
                'comment': idx2comment.get(idx, ''),
            })

        return interfaces

    def get_arp_table(self):
        """Walk ipNetToMediaTable. Return list of {ip, mac, ifindex}.

        Skips incomplete ARP entries (empty MAC).
        """
        arp_map = self._walk_map("1.3.6.1.2.1.4.22.1.2")
        result = []
        for oid_suffix, mac_raw in arp_map.items():
            if not mac_raw:
                continue
            mac_str = str(mac_raw).strip().strip('"')
            if not mac_str:
                continue
            # Normalise MAC: "00 04 56 D9 7A F5" -> "00:04:56:D9:7A:F5"
            mac_clean = mac_str.replace(" ", ":").replace("-", ":").upper()
            if len(mac_clean) != 17:
                continue

            # oid_suffix format: "ifIndex.IP1.IP2.IP3.IP4"
            parts = oid_suffix.split(".")
            if len(parts) < 5:
                continue
            ifindex = parts[0]
            ip = ".".join(parts[-4:])

            result.append({
                "ip": ip,
                "mac": mac_clean,
                "ifindex": ifindex,
            })
        return result


    def get_lldp_neighbors(self):
        """Walk LDDP remote table. Return list of dicts.

        Fields: {index, chassis_id, port_id, sys_name}
        """
        chassis_map = self._walk_map("1.0.8802.1.1.2.1.4.1.1.5")   # lldpRemChassisId
        port_map    = self._walk_map("1.0.8802.1.1.2.1.4.1.1.7")   # lldpRemPortId
        name_map    = self._walk_map("1.0.8802.1.1.2.1.4.1.1.9")   # lldpRemSysName

        result = []
        for idx in chassis_map:
            cid = str(chassis_map.get(idx) or "").strip().strip('"')
            result.append({
                "index": idx,
                "chassis_id": cid,
                "port_id": str(port_map.get(idx) or "").strip().strip('"'),
                "sys_name": str(name_map.get(idx) or "").strip().strip('"'),
            })
        return result

    # ---------- Display all interfaces ----------

    def load_iface_comments(self):
        """Populate self.interface_comments from IF-MIB::ifAlias."""
        out = {}
        try:
            raw = self.snmp_walk("1.3.6.1.2.1.31.1.1.1.18")
        except Exception as e:
            print("[iface_comments] walk failed:", e)
            self.interface_comments = {}
            return out

        for line in (raw or "").splitlines():
            if "=" not in line:
                continue
            left = line.split("=", 1)[0].strip()
            if left.startswith("iso."):
                left = left[4:]
            parts = left.split(".")
            if not parts:
                continue
            idx = parts[-1]
            try:
                v = self.parse_value(line)
            except Exception:
                v = None
            # normalise: strip surrounding quotes; '""' -> ''
            if isinstance(v, str):
                v = v.strip()
                if v == '""':
                    v = ""
                elif len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                    v = v[1:-1]
            if v:
                out[idx] = v

        self.interface_comments = out
        return out

    def display_available_interfaces(self, interfaces):
        print("\n" + "="*140)
        print(" AVAILABLE INTERFACES")
        print("="*140)

        groups = {}
        for i in interfaces:
            groups.setdefault(i['type'], []).append(i)

        order = ['Ethernet', 'Bonded', 'VLAN', 'Bridge', 'PPP',
                 'Tunnel', 'Wireless', 'Loopback', 'Other']

        ordered = []
        idx = 1

        for gtype in order:
            if gtype not in groups:
                continue
            print(f"\n--- {gtype.upper()} INTERFACES ---")
            for iface in groups[gtype]:
                status = "UP" if iface['status'] == '1' else "DOWN"
                speed = self.format_speed(iface['speed'])
                rx = self.format_bytes(iface['rx_bytes'])
                tx = self.format_bytes(iface['tx_bytes'])
                comment = iface.get('comment', '')[:25]
                print(f"{idx:<6} {iface['name']:<25} {iface['type']:<10} "
                      f"{status:<8} {speed:<12} {rx:<15} {tx:<15} {comment:<25}")
                ordered.append(iface)
                idx += 1

        # Remaining ungrouped
        for gtype, ifaces in groups.items():
            if gtype in order:
                continue
            print(f"\n--- {gtype.upper()} INTERFACES ---")
            for iface in ifaces:
                status = "UP" if iface['status'] == '1' else "DOWN"
                speed = self.format_speed(iface['speed'])
                rx = self.format_bytes(iface['rx_bytes'])
                tx = self.format_bytes(iface['tx_bytes'])
                comment = iface.get('comment', '')[:25]
                print(f"{idx:<6} {iface['name']:<25} {iface['type']:<10} "
                      f"{status:<8} {speed:<12} {rx:<15} {tx:<15} {comment:<25}")
                ordered.append(iface)
                idx += 1

        print("\n" + "="*140)
        return ordered

    # ---------- Interface selection ----------
    def select_interfaces(self, all_interfaces):
        print("\n" + "="*140)
        print(" SELECT INTERFACES TO MONITOR")
        print("="*140)
        print("\nEnter interface numbers separated by commas (e.g., 1,2,5)")
        print("Or type 'all' to monitor all interfaces")
        print("Or type 'ethernet', 'bonded', 'vlan', 'bridge', 'ppp', 'tunnel', 'wireless', 'loopback'")
        print("Press Enter to monitor active (UP) interfaces only")

        while True:
            selection = input("\nYour selection: ").strip().lower()

            if not selection:
                selected = [i for i in all_interfaces if i['status'] == '1']
                if selected:
                    print(f"Selected {len(selected)} active interfaces")
                    return selected
                else:
                    print("No active interfaces found. Selecting all...")
                    return all_interfaces

            elif selection == 'all':
                print(f"Selected all {len(all_interfaces)} interfaces")
                return all_interfaces

            elif selection in ('ethernet', 'bonded', 'vlan', 'bridge',
                               'ppp', 'tunnel', 'wireless', 'loopback', 'other'):
                target = selection.capitalize()
                selected = [i for i in all_interfaces if i['type'] == target]
                if selected:
                    print(f"Selected {len(selected)} {target} interfaces")
                    return selected
                else:
                    print(f"No {target} interfaces found. Try again.")

            else:
                try:
                    indices = [int(x.strip()) for x in selection.split(',')]
                    selected = []
                    for idx in indices:
                        if 1 <= idx <= len(all_interfaces):
                            selected.append(all_interfaces[idx - 1])
                        else:
                            print(f"Invalid index: {idx}")

                    if selected:
                        print(f"Selected {len(selected)} interfaces:")
                        for iface in selected:
                            comment = f" ({iface['comment']})" if iface.get('comment') else ''
                            print(f"  - {iface['name']} ({iface['type']}){comment}")
                        return selected
                    else:
                        print("No valid interfaces selected. Try again.")
                except ValueError:
                    print("Invalid input. Please enter numbers separated by commas.")

    # ---------- Rate calculation ----------
    def calculate_rates(self, ifindex, current_rx, current_tx):
        rates = {'rx_rate': 0, 'tx_rate': 0}

        if ifindex in self.previous_data:
            prev = self.previous_data[ifindex]
            time_diff = time.time() - prev['timestamp']

            if time_diff > 0:
                rx_diff = current_rx - prev['rx_bytes']
                tx_diff = current_tx - prev['tx_bytes']

                if rx_diff < 0:
                    rx_diff += 2**32
                if tx_diff < 0:
                    tx_diff += 2**32

                rates['rx_rate'] = (rx_diff / time_diff) * RATE_MULTIPLIER
                rates['tx_rate'] = (tx_diff / time_diff) * RATE_MULTIPLIER

        self.previous_data[ifindex] = {
            'rx_bytes': current_rx,
            'tx_bytes': current_tx,
            'timestamp': time.time()
        }
        return rates

    # ---------- Formatters ----------
    def format_bytes(self, value):
        try:
            value = int(value)
            if value > 1024**3:
                return f"{value/1024**3:.2f} GB"
            elif value > 1024**2:
                return f"{value/1024**2:.2f} MB"
            elif value > 1024:
                return f"{value/1024:.2f} KB"
            else:
                return f"{value} B"
        except Exception:
            return "0 B"

    def format_rate(self, value):
        if value > 1024**2:
            return f"{value/1024**2:.2f} MB/s"
        elif value > 1024:
            return f"{value/1024:.2f} KB/s"
        else:
            return f"{value:.2f} B/s"

    def format_speed(self, speed):
        try:
            speed = int(speed)
            if speed == 0:
                return "Auto"
            elif speed >= 10**9:
                return f"{speed/10**9:.1f} Gbps"
            elif speed >= 10**6:
                return f"{speed/10**6:.0f} Mbps"
            else:
                return f"{speed/10**3:.0f} Kbps"
        except Exception:
            return "Unknown"

    # ---------- Live monitor (bulk) ----------
    def monitor_interfaces(self, selected_interfaces):
        print("\n" + "="*140)
        print(f" MONITORING {len(selected_interfaces)} INTERFACES")
        print(" Press Ctrl+C to stop")
        print("="*140)

        for iface in selected_interfaces:
            self.previous_data[iface['index']] = {
                'rx_bytes': iface['rx_bytes'],
                'tx_bytes': iface['tx_bytes'],
                'timestamp': time.time()
            }

        try:
            while True:
                os.system('clear' if os.name == 'posix' else 'cls')

                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                # ---- Bulk fetch all traffic counters in 3 walks ----
                idx2rx     = self._walk_map('1.3.6.1.2.1.2.2.1.10')
                idx2tx     = self._walk_map('1.3.6.1.2.1.2.2.1.16')
                idx2status = self._walk_map('1.3.6.1.2.1.2.2.1.8')

                print("="*140)
                print(f" INTERFACE TRAFFIC MONITOR - {timestamp}")
                print(f" Router: {self.host} | Monitoring {len(selected_interfaces)} interfaces")
                print("="*140)
                print(f"{'Interface':<25} {'Type':<10} {'Status':<6} {'Speed':<10} "
                      f"{'RX Total':<12} {'TX Total':<12} {'RX Rate':<12} {'TX Rate':<12} {'Comment':<25}")
                print("-"*140)

                total_rx_rate = 0
                total_tx_rate = 0
                active_count = 0

                for iface in selected_interfaces:
                    idx = iface['index']
                    rx_bytes = int(idx2rx.get(idx, '0') or '0')
                    tx_bytes = int(idx2tx.get(idx, '0') or '0')
                    status = idx2status.get(idx, '2')

                    if status == '1':
                        active_count += 1
                        status_text = "UP"
                    else:
                        status_text = "DOWN"

                    rates = self.calculate_rates(idx, rx_bytes, tx_bytes)
                    total_rx_rate += rates['rx_rate']
                    total_tx_rate += rates['tx_rate']

                    comment = iface.get('comment', '')[:25]
                    print(f"{iface['name']:<25} {iface['type']:<10} {status_text:<6} "
                          f"{self.format_speed(iface['speed']):<10} "
                          f"{self.format_bytes(rx_bytes):<12} {self.format_bytes(tx_bytes):<12} "
                          f"{self.format_rate(rates['rx_rate']):<12} {self.format_rate(rates['tx_rate']):<12} "
                          f"{comment:<25}")

                print("-"*140)
                print(f" Active: {active_count}/{len(selected_interfaces)} | "
                      f"Total RX Rate: {self.format_rate(total_rx_rate)} | "
                      f"Total TX Rate: {self.format_rate(total_tx_rate)}")
                print("="*140)

                time.sleep(POLL_INTERVAL)

        except KeyboardInterrupt:
            print("\n\n[EXIT] Monitoring stopped by user")
        except Exception as e:
            print(f"\n[ERROR] {e}")


# ---------- Helpers ----------
def validate_ip(ip):
    try:
        parts = ip.split('.')
        if len(parts) == 4:
            return all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)
    except Exception:
        pass
    return False


def main():
    global DEBUG

    # Parse args
    args = sys.argv[1:]
    if '--debug' in args:
        DEBUG = True
        args.remove('--debug')

    if len(args) < 1:
        print("Usage: python3 app.py <router_ip> [community_string] [--debug]")
        print("Example: python3 app.py 192.168.44.1")
        print("         python3 app.py 192.168.44.1 private")
        print("         python3 app.py 192.168.51.1 public --debug")
        sys.exit(1)

    router_ip = args[0]
    if not validate_ip(router_ip):
        print(f"Error: Invalid IP address: {router_ip}")
        sys.exit(1)

    community = args[1] if len(args) > 1 else DEFAULT_COMMUNITY

    print("="*140)
    print(" MIKROTIK INTERFACE TRAFFIC MONITOR")
    print("="*140)
    print(f" Router: {router_ip}")
    print(f" Community: {community}")
    print(f" Debug: {DEBUG}")
    print("="*140)

    monitor = MikroTikInterfaceMonitor(router_ip, community)

    try:
        print("\nFetching interfaces...")
        interfaces = monitor.get_all_interfaces()

        if not interfaces:
            print("No interfaces found!")
            print("\nPossible issues:")
            print("1. Router is unreachable")
            print("2. SNMP community is incorrect")
            print("3. SNMP is not enabled on router")
            print("\nRe-run with --debug for more info:")
            print(f"  python3 app.py {router_ip} {community} --debug")
            sys.exit(1)

        all_interfaces = monitor.display_available_interfaces(interfaces)
        selected = monitor.select_interfaces(all_interfaces)

        if not selected:
            print("No interfaces selected. Exiting.")
            sys.exit(0)

        monitor.monitor_interfaces(selected)

    except KeyboardInterrupt:
        print("\n\n[EXIT] Monitoring stopped by user")
    except Exception as e:
        print(f"\n[ERROR] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
