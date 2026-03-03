#!/usr/bin/env python3
"""Seed the FactoryLM cluster topology into Nautobot.

Creates:
  - 1 Location (FactoryLM Lake Wales)
  - 1 Prefix (192.168.1.0/24)
  - 5 Devices with interfaces and IPs
  - Manufacturer + DeviceType entries as needed
"""

import json
import sys
import time
import urllib.request
import urllib.error

BASE = "http://localhost:8443/api"
TOKEN = "7ed85bda94d2c7b5396bd83b319cd7235fe57e0f"

HEADERS = {
    "Authorization": f"Token {TOKEN}",
    "Content-Type": "application/json",
    "Accept": "application/json",
}


def api(method, path, data=None):
    """Make an API call to Nautobot."""
    url = f"{BASE}{path}"
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=HEADERS, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        body_text = e.read().decode()
        print(f"  ERROR {e.code} {method} {path}: {body_text}")
        return None


def get_or_create(path, match_field, match_value, data):
    """Get existing object or create it."""
    result = api("GET", f"{path}?{match_field}={match_value}")
    if result and result.get("count", 0) > 0:
        obj = result["results"][0]
        print(f"  EXISTS: {path} {match_field}={match_value} -> {obj['id']}")
        return obj
    obj = api("POST", path, data)
    if obj:
        print(f"  CREATED: {path} {match_field}={match_value} -> {obj['id']}")
    return obj


def main():
    print("=" * 60)
    print("FactoryLM Nautobot Topology Seeder")
    print("=" * 60)

    # Wait for API to be ready
    for i in range(10):
        try:
            status = api("GET", "/status/")
            if status:
                print(f"Nautobot version: {status.get('nautobot-version', 'unknown')}")
                break
        except Exception:
            pass
        print(f"Waiting for Nautobot API... ({i+1}/10)")
        time.sleep(3)
    else:
        print("FATAL: Nautobot API not reachable")
        sys.exit(1)

    # ---- Step 1: Create Location Type ----
    print("\n--- Location Type ---")
    loc_type = get_or_create(
        "/dcim/location-types/", "name", "Site",
        {
            "name": "Site",
            "nestable": False,
            "content_types": [
                "dcim.device",
                "dcim.rack",
                "ipam.prefix",
                "ipam.vlan",
            ],
        }
    )
    # If it already exists, update content_types to ensure devices are allowed
    if loc_type:
        api("PATCH", f"/dcim/location-types/{loc_type['id']}/", {
            "content_types": [
                "dcim.device",
                "dcim.rack",
                "ipam.prefix",
                "ipam.vlan",
            ],
        })
        print(f"  Updated content_types on Location Type")

    # ---- Step 2: Create Statuses we need ----
    # Nautobot comes with default statuses; look them up
    print("\n--- Statuses ---")
    active_status = api("GET", "/extras/statuses/?name=Active")
    if active_status and active_status["count"] > 0:
        active_id = active_status["results"][0]["id"]
        print(f"  Active status ID: {active_id}")
    else:
        print("  FATAL: No 'Active' status found")
        sys.exit(1)

    # ---- Step 3: Create Location ----
    print("\n--- Location ---")
    location = get_or_create(
        "/dcim/locations/", "name", "FactoryLM+Lake+Wales",
        {
            "name": "FactoryLM Lake Wales",
            "location_type": loc_type["id"],
            "status": active_id,
            "description": "FactoryLM industrial automation cluster - Lake Wales FL",
            "physical_address": "Lake Wales, FL 33859",
        }
    )

    # ---- Step 4: Create Manufacturers ----
    print("\n--- Manufacturers ---")
    manufacturers = {}
    for mfg_name in ["Apple", "Raspberry Pi Foundation", "Allen-Bradley", "AutomationDirect", "Netgear"]:
        m = get_or_create(
            "/dcim/manufacturers/", "name", mfg_name.replace(" ", "+"),
            {"name": mfg_name}
        )
        manufacturers[mfg_name] = m

    # ---- Step 5: Create Device Roles ----
    print("\n--- Device Roles ---")
    roles = {}
    role_defs = [
        ("Server", "ff0000", "Cluster compute/storage node"),
        ("Sensor Bridge", "00ff00", "Edge sensor gateway"),
        ("PLC", "0000ff", "Programmable Logic Controller"),
        ("VFD", "ff8800", "Variable Frequency Drive"),
        ("Switch", "888888", "Network switch"),
    ]
    for role_name, color, desc in role_defs:
        # Roles in Nautobot 2.x are under /extras/roles/
        r = get_or_create(
            "/extras/roles/", "name", role_name.replace(" ", "+"),
            {
                "name": role_name,
                "color": color,
                "description": desc,
                "content_types": ["dcim.device"],
            }
        )
        roles[role_name] = r

    # ---- Step 6: Create Device Types ----
    print("\n--- Device Types ---")
    device_types = {}
    type_defs = [
        ("Mac Mini M4", "Apple", 0),
        ("Raspberry Pi 4B", "Raspberry Pi Foundation", 0),
        ("Micro820", "Allen-Bradley", 0),
        ("GS10 VFD", "AutomationDirect", 0),
        ("SG605", "Netgear", 0),
    ]
    for dt_name, mfg_name, u_height in type_defs:
        dt = get_or_create(
            "/dcim/device-types/", "model", dt_name.replace(" ", "+"),
            {
                "model": dt_name,
                "manufacturer": manufacturers[mfg_name]["id"],
                "u_height": u_height,
            }
        )
        device_types[dt_name] = dt

    # ---- Step 7: Create Devices ----
    print("\n--- Devices ---")
    devices_def = [
        ("charlie", "Mac Mini M4", "Server", "CHARLIE node - Vector KB, Qdrant, Nautobot"),
        ("pi-factory", "Raspberry Pi 4B", "Sensor Bridge", "Pi edge node - garage sensor bridge (RESERVED)"),
        ("micro820-1", "Micro820", "PLC", "Micro820 PLC - Modbus TCP 192.168.1.100:502"),
        ("gs10-vfd-1", "GS10 VFD", "VFD", "GS10 VFD - Modbus RTU RS-485 via PLC bridge"),
        ("sg605-sw-1", "SG605", "Switch", "Netgear SG605 5-port unmanaged switch"),
    ]
    devices = {}
    for dev_name, dt_name, role_name, desc in devices_def:
        d = get_or_create(
            "/dcim/devices/", "name", dev_name,
            {
                "name": dev_name,
                "device_type": device_types[dt_name]["id"],
                "role": roles[role_name]["id"],
                "location": location["id"],
                "status": active_id,
                "comments": desc,
            }
        )
        devices[dev_name] = d

    # ---- Step 8: Create Interfaces ----
    print("\n--- Interfaces ---")
    intf_defs = [
        ("charlie", "eth0", "1000base-t"),
        ("pi-factory", "eth0", "1000base-t"),
        ("micro820-1", "eth0", "100base-tx"),
        ("gs10-vfd-1", "rs485", "other"),
        ("sg605-sw-1", "port1", "1000base-t"),
        ("sg605-sw-1", "port2", "1000base-t"),
        ("sg605-sw-1", "port3", "1000base-t"),
        ("sg605-sw-1", "port4", "1000base-t"),
        ("sg605-sw-1", "port5", "1000base-t"),
    ]
    interfaces = {}
    for dev_name, intf_name, intf_type in intf_defs:
        # Check existing
        result = api("GET", f"/dcim/interfaces/?device={devices[dev_name]['id']}&name={intf_name}")
        if result and result.get("count", 0) > 0:
            intf = result["results"][0]
            print(f"  EXISTS: {dev_name}/{intf_name} -> {intf['id']}")
        else:
            intf = api("POST", "/dcim/interfaces/", {
                "device": devices[dev_name]["id"],
                "name": intf_name,
                "type": intf_type,
                "status": active_id,
            })
            if intf:
                print(f"  CREATED: {dev_name}/{intf_name} -> {intf['id']}")
        interfaces[f"{dev_name}/{intf_name}"] = intf

    # ---- Step 9: Create Namespace and Prefix ----
    print("\n--- Namespace & Prefix ---")
    # Get default namespace
    ns_result = api("GET", "/ipam/namespaces/?name=Global")
    if ns_result and ns_result["count"] > 0:
        namespace = ns_result["results"][0]
        print(f"  Global namespace: {namespace['id']}")
    else:
        namespace = get_or_create(
            "/ipam/namespaces/", "name", "Global",
            {"name": "Global", "description": "Default namespace"}
        )

    prefix = get_or_create(
        "/ipam/prefixes/", "prefix", "192.168.1.0%2F24",
        {
            "prefix": "192.168.1.0/24",
            "namespace": namespace["id"],
            "status": active_id,
            "type": "network",
            "description": "FactoryLM cluster LAN",
            "location": location["id"],
        }
    )

    # ---- Step 10: Create IP Addresses and assign to interfaces ----
    print("\n--- IP Addresses ---")
    ip_defs = [
        ("192.168.1.12/24", "charlie/eth0", "CHARLIE - Vector KB"),
        ("192.168.1.30/24", "pi-factory/eth0", "Pi Factory - Sensor Bridge"),
        ("192.168.1.100/24", "micro820-1/eth0", "Micro820 PLC"),
        ("192.168.1.20/24", "gs10-vfd-1/rs485", "GS10 VFD (bridged via PLC)"),
        ("192.168.1.1/24", "sg605-sw-1/port1", "SG605 Switch uplink"),
    ]
    for ip_addr, intf_key, desc in ip_defs:
        # Check existing
        encoded_ip = ip_addr.replace("/", "%2F")
        result = api("GET", f"/ipam/ip-addresses/?address={encoded_ip}")
        if result and result.get("count", 0) > 0:
            ip = result["results"][0]
            print(f"  EXISTS: {ip_addr} -> {ip['id']}")
        else:
            ip = api("POST", "/ipam/ip-addresses/", {
                "address": ip_addr,
                "namespace": namespace["id"],
                "status": active_id,
                "description": desc,
            })
            if ip:
                print(f"  CREATED: {ip_addr} -> {ip['id']}")

        # Assign IP to interface
        if ip and interfaces.get(intf_key):
            assign_result = api("GET", f"/ipam/ip-address-to-interface/?ip_address={ip['id']}&interface={interfaces[intf_key]['id']}")
            if assign_result and assign_result.get("count", 0) > 0:
                print(f"  ASSIGNED (exists): {ip_addr} -> {intf_key}")
            else:
                assign = api("POST", "/ipam/ip-address-to-interface/", {
                    "ip_address": ip["id"],
                    "interface": interfaces[intf_key]["id"],
                })
                if assign:
                    print(f"  ASSIGNED: {ip_addr} -> {intf_key}")

    # ---- Summary ----
    print("\n" + "=" * 60)
    print("SEED COMPLETE")
    print(f"  Devices: {len(devices)}")
    print(f"  Interfaces: {len(interfaces)}")
    print(f"  IP Addresses: {len(ip_defs)}")
    print(f"  Prefix: 192.168.1.0/24")
    print(f"  Location: FactoryLM Lake Wales")
    print("=" * 60)


if __name__ == "__main__":
    main()
