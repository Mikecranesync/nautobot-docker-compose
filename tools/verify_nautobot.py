#!/usr/bin/env python3
"""FactoryLM Nautobot Verification Suite -- 20 automated tests.

Tests:
   1. Nautobot API reachable
   2. API authentication works
   3. Device count = 14
   4. alpha exists with LAN IP 192.168.1.10
   5. bravo exists with LAN IP 192.168.1.11
   6. charlie exists with LAN IP 192.168.1.12
   7. pi-factory exists with LAN IP 192.168.1.30
   8. micro820-1 exists with LAN IP 192.168.1.100
   9. sg605-sw-1 exists with LAN IP 192.168.1.1
  10. plc-laptop exists with LAN IP 192.168.1.20
  11. factorylm-prod exists with TS IP 100.68.120.99
  12. factorylm-hetzner exists with TS IP 100.67.25.53
  13. srv1078052 exists with TS IP 100.102.30.102
  14. Tailscale prefix 100.64.0.0/10 exists
  15. LAN prefix 192.168.1.0/24 exists
  16. gs10-vfd-1 has NO IP assigned (RS-485 fix verified)
  17. plc-laptop has BOTH eth0 and tailscale0 interfaces
  18. charlie has BOTH eth0 and tailscale0 interfaces
  19. Topology file contains all 14 device names
  20. factorylm-prod comments contain 'Jarvis' and 'n8n'
"""

import json
import os
import sys
import urllib.request
import urllib.error

BASE = "http://localhost:8443/api"
TOKEN = "7ed85bda94d2c7b5396bd83b319cd7235fe57e0f"
HEADERS = {
    "Authorization": "Token {}".format(TOKEN),
    "Content-Type": "application/json",
    "Accept": "application/json",
}

TOPOLOGY_FILE = "/Users/Shared/cluster/betterclaw/memory/network-topology.md"

TOTAL = 20
PASS = 0
FAIL = 0


def api(method, path):
    url = "{}{}".format(BASE, path)
    req = urllib.request.Request(url, headers=HEADERS, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


def test(num, name, fn):
    global PASS, FAIL
    try:
        result = fn()
        if result:
            print("  PASS [{:2d}/{}] {}".format(num, TOTAL, name))
            PASS += 1
        else:
            print("  FAIL [{:2d}/{}] {}".format(num, TOTAL, name))
            FAIL += 1
    except Exception as e:
        print("  FAIL [{:2d}/{}] {} -- {}".format(num, TOTAL, name, e))
        FAIL += 1


def get_device(name):
    result = api("GET", "/dcim/devices/?name={}".format(name))
    if result and result.get("count", 0) > 0:
        return result["results"][0]
    return None


def get_device_ips(device_name):
    """Get all IPs assigned to a device's interfaces."""
    dev = get_device(device_name)
    if not dev:
        return []
    intfs = api("GET", "/dcim/interfaces/?device={}".format(dev["id"]))
    ips = []
    for intf in intfs.get("results", []):
        assigns = api("GET", "/ipam/ip-address-to-interface/?interface={}".format(intf["id"]))
        for a in assigns.get("results", []):
            ip_ref = a.get("ip_address", {})
            if ip_ref and ip_ref.get("id"):
                ip_detail = api("GET", "/ipam/ip-addresses/{}/".format(ip_ref["id"]))
                if ip_detail:
                    addr = ip_detail.get("address", "")
                    ips.append(addr.split("/")[0])
    return ips


def get_device_interfaces(device_name):
    """Get interface names for a device."""
    dev = get_device(device_name)
    if not dev:
        return []
    intfs = api("GET", "/dcim/interfaces/?device={}".format(dev["id"]))
    return [i["name"] for i in intfs.get("results", [])]


def device_has_ip(device_name, expected_ip):
    ips = get_device_ips(device_name)
    return expected_ip in ips


def main():
    print("=" * 60)
    print("FactoryLM Nautobot Verification Suite (20 tests)")
    print("=" * 60)

    # Test 1: API reachable
    test(1, "Nautobot API reachable",
         lambda: api("GET", "/status/") is not None)

    # Test 2: Auth works
    test(2, "API authentication works",
         lambda: api("GET", "/dcim/devices/") is not None)

    # Test 3: Device count = 14
    test(3, "Device count is 14 (13 active + 1 decommissioning)",
         lambda: api("GET", "/dcim/devices/")["count"] == 14)

    # Tests 4-10: LAN devices with correct IPs
    lan_expected = [
        (4, "alpha", "192.168.1.10"),
        (5, "bravo", "192.168.1.11"),
        (6, "charlie", "192.168.1.12"),
        (7, "pi-factory", "192.168.1.30"),
        (8, "micro820-1", "192.168.1.100"),
        (9, "sg605-sw-1", "192.168.1.1"),
        (10, "plc-laptop", "192.168.1.20"),
    ]
    for num, dev_name, expected_ip in lan_expected:
        test(num, "{} exists with LAN IP {}".format(dev_name, expected_ip),
             lambda dn=dev_name, eip=expected_ip: device_has_ip(dn, eip))

    # Tests 11-13: Cloud/TS-only devices
    ts_expected = [
        (11, "factorylm-prod", "100.68.120.99"),
        (12, "factorylm-hetzner", "100.67.25.53"),
        (13, "srv1078052", "100.102.30.102"),
    ]
    for num, dev_name, expected_ip in ts_expected:
        test(num, "{} exists with TS IP {}".format(dev_name, expected_ip),
             lambda dn=dev_name, eip=expected_ip: device_has_ip(dn, eip))

    # Test 14: Tailscale prefix
    test(14, "Tailscale prefix 100.64.0.0/10 exists",
         lambda: api("GET", "/ipam/prefixes/?prefix=100.64.0.0%2F10")["count"] >= 1)

    # Test 15: LAN prefix
    test(15, "LAN prefix 192.168.1.0/24 exists",
         lambda: api("GET", "/ipam/prefixes/?prefix=192.168.1.0%2F24")["count"] >= 1)

    # Test 16: gs10-vfd-1 has NO IP
    test(16, "gs10-vfd-1 has NO IP assigned (RS-485 fix)",
         lambda: len(get_device_ips("gs10-vfd-1")) == 0)

    # Test 17: plc-laptop has both eth0 and tailscale0
    test(17, "plc-laptop has BOTH eth0 and tailscale0",
         lambda: "eth0" in get_device_interfaces("plc-laptop") and
                 "tailscale0" in get_device_interfaces("plc-laptop"))

    # Test 18: charlie has both eth0 and tailscale0
    test(18, "charlie has BOTH eth0 and tailscale0",
         lambda: "eth0" in get_device_interfaces("charlie") and
                 "tailscale0" in get_device_interfaces("charlie"))

    # Test 19: Topology file contains all 14 device names
    def check_topology():
        if not os.path.exists(TOPOLOGY_FILE):
            return False
        with open(TOPOLOGY_FILE) as f:
            content = f.read()
        expected_names = [
            "charlie", "alpha", "bravo", "pi-factory", "micro820-1",
            "gs10-vfd-1", "sg605-sw-1", "plc-laptop", "travel-laptop",
            "factorylm-prod", "factorylm-hetzner", "srv1078052",
            "pixel-9a", "motorola-edge-2022",
        ]
        for name in expected_names:
            if name not in content:
                print("    (missing: {})".format(name))
                return False
        return True
    test(19, "Topology file contains all 14 device names", check_topology)

    # Test 20: factorylm-prod comments contain Jarvis and n8n
    def check_prod_comments():
        dev = get_device("factorylm-prod")
        if not dev:
            return False
        c = dev.get("comments", "")
        return "Jarvis" in c and "n8n" in c
    test(20, "factorylm-prod comments contain 'Jarvis' and 'n8n'",
         check_prod_comments)

    # Summary
    print("\n" + "=" * 60)
    print("RESULTS: {} passed, {} failed out of {}".format(PASS, FAIL, TOTAL))
    if FAIL == 0:
        print("ALL TESTS PASSED")
    else:
        print("FAILURES DETECTED: {}".format(FAIL))
    print("=" * 60)

    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
