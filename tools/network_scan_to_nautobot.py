#!/usr/bin/env python3
"""FactoryLM Network Auto-Discovery → Nautobot Sync.

Runs nmap ping-scan on 192.168.1.0/24, compares results to Nautobot,
and updates device status (Active/Offline) accordingly.

Designed to run on the Pi edge node (192.168.1.30) via cron every 5 min:
  */5 * * * * /usr/bin/python3 /opt/factorylm/tools/network_scan_to_nautobot.py

Can also run from any cluster node pointing at Nautobot on CHARLIE.
"""

import json
import subprocess
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone

# --- Config ---
NAUTOBOT_URL = "http://192.168.1.12:8443/api"
TOKEN = "7ed85bda94d2c7b5396bd83b319cd7235fe57e0f"
SUBNET = "192.168.1.0/24"
LOG_FILE = "/tmp/network_scan_results.log"

HEADERS = {
    "Authorization": f"Token {TOKEN}",
    "Content-Type": "application/json",
    "Accept": "application/json",
}

# Known IP → device name mapping
KNOWN_DEVICES = {
    "192.168.1.12": "charlie",
    "192.168.1.30": "pi-factory",
    "192.168.1.100": "micro820-1",
    "192.168.1.20": "gs10-vfd-1",
    "192.168.1.1": "sg605-sw-1",
    # Additional cluster nodes (not in Nautobot yet but tracked)
    "192.168.1.10": "alpha",
    "192.168.1.11": "bravo",
}


def api(method, path, data=None):
    """Make an API call to Nautobot."""
    url = f"{NAUTOBOT_URL}{path}"
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=HEADERS, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {}
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        print(f"  API ERROR: {e}")
        return None


def nmap_ping_scan(subnet):
    """Run nmap ping scan and return set of live IPs."""
    try:
        result = subprocess.run(
            ["nmap", "-sn", "-n", subnet],
            capture_output=True, text=True, timeout=60
        )
        live_ips = set()
        for line in result.stdout.splitlines():
            if "Nmap scan report for" in line:
                ip = line.split()[-1].strip("()")
                live_ips.add(ip)
        return live_ips
    except FileNotFoundError:
        print("ERROR: nmap not installed. Install with: sudo apt install nmap")
        sys.exit(1)
    except subprocess.TimeoutExpired:
        print("ERROR: nmap scan timed out")
        return set()


def get_nautobot_devices():
    """Get all devices from Nautobot with their IPs."""
    devices = api("GET", "/dcim/devices/?limit=100")
    if not devices:
        return {}

    device_map = {}
    for dev in devices.get("results", []):
        dev_id = dev["id"]
        dev_name = dev["name"]
        dev_status = dev.get("status", {}).get("name", "Unknown")

        # Get interfaces and IPs for this device
        intfs = api("GET", f"/dcim/interfaces/?device={dev_id}")
        ips = []
        if intfs:
            for intf in intfs.get("results", []):
                ip_assigns = api("GET", f"/ipam/ip-address-to-interface/?interface={intf['id']}")
                if ip_assigns:
                    for assign in ip_assigns.get("results", []):
                        ip_obj = assign.get("ip_address", {})
                        if ip_obj:
                            addr = ip_obj.get("address", "").split("/")[0]
                            if addr:
                                ips.append(addr)

        device_map[dev_name] = {
            "id": dev_id,
            "name": dev_name,
            "status": dev_status,
            "ips": ips,
        }
    return device_map


def update_device_status(device_id, status_name):
    """Update device status in Nautobot."""
    # Look up status ID
    status_result = api("GET", f"/extras/statuses/?name={status_name}")
    if not status_result or status_result["count"] == 0:
        print(f"  Status '{status_name}' not found")
        return
    status_id = status_result["results"][0]["id"]
    api("PATCH", f"/dcim/devices/{device_id}/", {"status": status_id})


def main():
    timestamp = datetime.now(timezone.utc).isoformat()
    print(f"[{timestamp}] FactoryLM Network Scan Starting...")

    # Step 1: Scan the network
    print(f"Scanning {SUBNET}...")
    live_ips = nmap_ping_scan(SUBNET)
    print(f"Found {len(live_ips)} live hosts: {sorted(live_ips)}")

    # Step 2: Get Nautobot inventory
    print("Fetching Nautobot device inventory...")
    devices = get_nautobot_devices()
    print(f"Nautobot has {len(devices)} devices")

    # Step 3: Compare and update
    changes = []
    for dev_name, dev_info in devices.items():
        is_reachable = any(ip in live_ips for ip in dev_info["ips"])
        current_status = dev_info["status"]

        if is_reachable and current_status != "Active":
            print(f"  {dev_name}: {current_status} -> Active (now reachable)")
            update_device_status(dev_info["id"], "Active")
            changes.append(f"{dev_name}: became Active")
        elif not is_reachable and current_status == "Active":
            print(f"  {dev_name}: Active -> Offline (unreachable)")
            update_device_status(dev_info["id"], "Offline")
            changes.append(f"{dev_name}: became Offline")
        else:
            print(f"  {dev_name}: {current_status} (no change)")

    # Step 4: Detect unknown hosts
    known_ips = set()
    for dev_info in devices.values():
        known_ips.update(dev_info["ips"])
    for ip in KNOWN_DEVICES:
        known_ips.add(ip)

    unknown = live_ips - known_ips
    if unknown:
        print(f"\n  UNKNOWN HOSTS DETECTED: {sorted(unknown)}")
        changes.append(f"Unknown hosts: {sorted(unknown)}")

    # Step 5: Write log
    log_entry = {
        "timestamp": timestamp,
        "live_hosts": sorted(live_ips),
        "known_devices": len(devices),
        "changes": changes,
        "unknown_hosts": sorted(unknown) if unknown else [],
    }
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(log_entry) + "\n")

    print(f"\n[{timestamp}] Scan complete. {len(changes)} changes.")


if __name__ == "__main__":
    main()
