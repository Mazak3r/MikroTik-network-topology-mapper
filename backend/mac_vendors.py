"""mac_vendors.py - MAC OUI -> vendor classification.

Fast path: hardcoded OUI prefixes for vendors we know.
Slow path: live lookup via api.macvendors.com, cached in memory
           so each unique MAC only triggers one API call.
"""

import time
import urllib.request
import json


# ---------- Known OUI prefixes ----------
# Format: lowercase hex without separators, 6 chars.
# Match on first 6 hex characters of the MAC.

OLT_OUIS = {
    # Shenzhen C-Data Technology
    "E067B3": "Shenzhen C-Data Technology",
    # ZTE Corporation
    "001c25": "ZTE",
    "0019c6": "ZTE",
    "0015eb": "ZTE",
    # Shenzhen HS Fiber Communication
    "98C7A4": "Shenzhen C-Data Technology",
    "383A21": "Shenzhen C-Data Technology",
    "98C7A4": "Shenzhen C-Data Technology"
}

AP_OUIS = {
    # Cambium Networks
    "58c17a": "Cambium Networks",
    "000456": "Cambium Networks",

    # Ubiquiti
    "68d79a": "Ubiquiti",
    "245a4c": "Ubiquiti",
    "9c05d6": "Ubiquiti",
    "e43883": "Ubiquiti",
    "f4e2c6": "Ubiquiti",
    "602232": "Ubiquiti",
    "e063da": "Ubiquiti",
    "70a741": "Ubiquiti",
    "b4fbe4": "Ubiquiti",
    "18e829": "Ubiquiti",
    "dc9fdb": "Ubiquiti",
    "fcecda": "Ubiquiti",
    "f09fc2": "Ubiquiti",
    "7483c2": "Ubiquiti",
    "44d9e7": "Ubiquiti",
    "74acb9": "Ubiquiti",
    "788a20": "Ubiquiti",
}

# ---------- Live API cache ----------
_api_cache = {}          # mac_prefix -> (vendor_name_or_None, ts)
_api_ttl = 86400         # 24 hours per unique OUI
_api_timeout = 3.0       # seconds


def _normalize_mac(mac):
    """Return the first 6 hex chars, lowercase, no separators."""
    if not mac:
        return ""
    clean = "".join(c for c in mac if c in "0123456789abcdefABCDEF")
    return clean[:6].lower()


def _api_lookup(mac_prefix):
    """Call api.macvendors.com. Return vendor string or None."""
    url = "https://api.macvendors.com/" + mac_prefix
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "netmap/1.0"})
        with urllib.request.urlopen(req, timeout=_api_timeout) as resp:
            if resp.status == 200:
                text = resp.read().decode("utf-8", errors="replace").strip()
                return text or None
    except Exception:
        pass
    return None


def classify(mac):
    """Return (kind, vendor) for a MAC address.

    kind is "olt" | "ap" | "unknown"
    vendor is a human-readable string or empty
    """
    prefix = _normalize_mac(mac)
    if not prefix or len(prefix) < 6:
        return "unknown", ""

    # Hardcoded OUI table first (fast)
    if prefix in OLT_OUIS:
        return "olt", OLT_OUIS[prefix]
    if prefix in AP_OUIS:
        return "ap", AP_OUIS[prefix]

    # Live API lookup with cache
    now = time.time()
    cached = _api_cache.get(prefix)
    if cached and (now - cached[1]) < _api_ttl:
        vendor = cached[0]
    else:
        vendor = _api_lookup(prefix)
        _api_cache[prefix] = (vendor, now)

    if not vendor:
        return "unknown", ""

    vlow = vendor.lower()
    if "c-data" in vlow or "zte" in vlow or "hs fiber" in vlow:
        return "olt", vendor
    if "cambium" in vlow or "ubiquiti" in vlow:
        return "ap", vendor

    return "unknown", vendor
