#!/usr/bin/env python3
"""Seed the FULL FactoryLM topology into Nautobot.

Creates 14 devices (13 active + 1 decommissioning) across LAN, Tailscale,
cloud, and mobile locations. Fixes gs10-vfd-1 bad IP, adds Tailscale
namespace/prefix, and writes service comments on every device.

Devices:
  LAN:   charlie, pi-factory, micro820-1, gs10-vfd-1, sg605-sw-1,
         alpha, bravo, plc-laptop
  Cloud: factorylm-prod, factorylm-hetzner, srv1078052
  TS:    travel-laptop
  Mob:   pixel-9a, motorola-edge-2022 (decommissioning)
"""

import json
import sys
import time
import urllib.request
import urllib.error

BASE = "http://localhost:8443/api"
TOKEN = "7ed85bda94d2c7b5396bd83b319cd7235fe57e0f"
HEADERS = {
    "Authorization": "Token {}".format(TOKEN),
    "Content-Type": "application/json",
    "Accept": "application/json",
}


# --------------- helpers ---------------

def api(method, path, data=None):
    url = "{}{}".format(BASE, path)
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=HEADERS, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        body_text = e.read().decode()
        print("  ERROR {} {} {}: {}".format(e.code, method, path, body_text[:300]))
        return None


def get_or_create(path, match_field, match_value, data):
    encoded = match_value.replace(" ", "+").replace("/", "%2F")
    result = api("GET", "{}?{}={}".format(path, match_field, encoded))
    if result and result.get("count", 0) > 0:
        obj = result["results"][0]
        print("  EXISTS: {} {}={} -> {}".format(path, match_field, match_value, obj["id"][:8]))
        return obj
    obj = api("POST", path, data)
    if obj:
        print("  CREATED: {} {}={} -> {}".format(path, match_field, match_value, obj["id"][:8]))
    return obj


def find_by_name(path, name):
    encoded = name.replace(" ", "+")
    result = api("GET", "{}?name={}".format(path, encoded))
    if result and result.get("count", 0) > 0:
        return result["results"][0]
    return None


# --------------- main ---------------

def main():
    print("=" * 60)
    print("FactoryLM Full Topology Seeder")
    print("=" * 60)

    # Wait for API
    for i in range(10):
        try:
            status = api("GET", "/status/")
            if status:
                print("Nautobot version: {}".format(status.get("nautobot-version", "unknown")))
                break
        except Exception:
            pass
        print("Waiting for Nautobot API... ({}/10)".format(i + 1))
        time.sleep(3)
    else:
        print("FATAL: Nautobot API not reachable")
        sys.exit(1)

    # ========================= STATUSES =========================
    print("\n--- Statuses ---")
    statuses = {}
    for sname in ["Active", "Offline", "Decommissioning"]:
        s = find_by_name("/extras/statuses/", sname)
        if not s:
            print("FATAL: Status '{}' not found".format(sname))
            sys.exit(1)
        statuses[sname] = s["id"]
        print("  {} -> {}".format(sname, s["id"][:8]))

    active_id = statuses["Active"]
    offline_id = statuses["Offline"]
    decom_id = statuses["Decommissioning"]

    # ========================= LOCATION TYPES =========================
    print("\n--- Location Types ---")
    site_type = get_or_create(
        "/dcim/location-types/", "name", "Site",
        {"name": "Site", "nestable": False,
         "content_types": ["dcim.device", "dcim.rack", "ipam.prefix", "ipam.vlan"]}
    )
    # Ensure content_types are set
    api("PATCH", "/dcim/location-types/{}/".format(site_type["id"]),
        {"content_types": ["dcim.device", "dcim.rack", "ipam.prefix", "ipam.vlan"]})

    cloud_type = get_or_create(
        "/dcim/location-types/", "name", "Cloud Region",
        {"name": "Cloud Region", "nestable": False,
         "content_types": ["dcim.device"]}
    )
    if cloud_type:
        api("PATCH", "/dcim/location-types/{}/".format(cloud_type["id"]),
            {"content_types": ["dcim.device"]})

    mobile_type = get_or_create(
        "/dcim/location-types/", "name", "Mobile",
        {"name": "Mobile", "nestable": False,
         "content_types": ["dcim.device"]}
    )
    if mobile_type:
        api("PATCH", "/dcim/location-types/{}/".format(mobile_type["id"]),
            {"content_types": ["dcim.device"]})

    # ========================= LOCATIONS =========================
    print("\n--- Locations ---")
    loc_lw = get_or_create(
        "/dcim/locations/", "name", "FactoryLM Lake Wales",
        {"name": "FactoryLM Lake Wales", "location_type": site_type["id"],
         "status": active_id,
         "description": "FactoryLM industrial automation cluster - Lake Wales FL"})

    loc_do = get_or_create(
        "/dcim/locations/", "name", "DigitalOcean NYC",
        {"name": "DigitalOcean NYC", "location_type": cloud_type["id"],
         "status": active_id,
         "description": "DigitalOcean NYC datacenter"})

    loc_hz = get_or_create(
        "/dcim/locations/", "name", "Hetzner FSN",
        {"name": "Hetzner FSN", "location_type": cloud_type["id"],
         "status": active_id,
         "description": "Hetzner Falkenstein datacenter"})

    loc_ts = get_or_create(
        "/dcim/locations/", "name", "Tailscale Overlay",
        {"name": "Tailscale Overlay", "location_type": cloud_type["id"],
         "status": active_id,
         "description": "Tailscale mesh VPN overlay network"})

    loc_mob = get_or_create(
        "/dcim/locations/", "name", "Mobile",
        {"name": "Mobile", "location_type": mobile_type["id"],
         "status": active_id,
         "description": "Mobile / roaming devices"})

    # ========================= MANUFACTURERS =========================
    print("\n--- Manufacturers ---")
    mfg_names = [
        "Apple", "Raspberry Pi Foundation", "Allen-Bradley",
        "AutomationDirect", "Netgear", "Google", "Motorola",
        "Lenovo", "DigitalOcean", "Hetzner",
    ]
    mfgs = {}
    for name in mfg_names:
        m = get_or_create("/dcim/manufacturers/", "name", name, {"name": name})
        mfgs[name] = m

    # ========================= DEVICE TYPES =========================
    print("\n--- Device Types ---")
    dt_defs = [
        ("Mac Mini M4", "Apple", 0),
        ("Raspberry Pi 4B", "Raspberry Pi Foundation", 0),
        ("Micro820", "Allen-Bradley", 0),
        ("GS10 VFD", "AutomationDirect", 0),
        ("SG605", "Netgear", 0),
        ("VPS", "DigitalOcean", 0),
        ("Hetzner Cloud", "Hetzner", 0),
        ("ThinkPad", "Lenovo", 0),
        ("Pixel 9A", "Google", 0),
        ("Motorola Edge 2022", "Motorola", 0),
    ]
    dtypes = {}
    for model, mfg, height in dt_defs:
        dt = get_or_create(
            "/dcim/device-types/", "model", model,
            {"model": model, "manufacturer": mfgs[mfg]["id"], "u_height": height})
        dtypes[model] = dt

    # ========================= ROLES =========================
    print("\n--- Roles ---")
    role_defs = [
        ("Server", "ff0000", "Cluster compute/storage node"),
        ("Sensor Bridge", "00ff00", "Edge sensor gateway"),
        ("PLC", "0000ff", "Programmable Logic Controller"),
        ("VFD", "ff8800", "Variable Frequency Drive"),
        ("Switch", "888888", "Network switch"),
        ("Cloud Server", "9900ff", "Cloud VPS instance"),
        ("PLC Laptop", "00ccff", "PLC programming / Factory IO laptop"),
        ("Travel Laptop", "ffcc00", "Remote / travel workstation"),
        ("Boss Agent", "ff0066", "Orchestrator / boss agent node"),
        ("Mobile Phone", "66ff66", "Mobile device"),
    ]
    roles = {}
    for rname, color, desc in role_defs:
        r = get_or_create(
            "/extras/roles/", "name", rname,
            {"name": rname, "color": color, "description": desc,
             "content_types": ["dcim.device"]})
        roles[rname] = r

    # ========================= NAMESPACES =========================
    print("\n--- Namespaces ---")
    ns_global = find_by_name("/ipam/namespaces/", "Global")
    if not ns_global:
        ns_global = get_or_create(
            "/ipam/namespaces/", "name", "Global",
            {"name": "Global", "description": "Default namespace"})
    print("  Global NS: {}".format(ns_global["id"][:8]))

    ns_ts = get_or_create(
        "/ipam/namespaces/", "name", "Tailscale",
        {"name": "Tailscale", "description": "Tailscale CGNAT address space"})

    # ========================= PREFIXES =========================
    print("\n--- Prefixes ---")
    pfx_lan = get_or_create(
        "/ipam/prefixes/", "prefix", "192.168.1.0/24",
        {"prefix": "192.168.1.0/24", "namespace": ns_global["id"],
         "status": active_id, "type": "network",
         "description": "FactoryLM cluster LAN",
         "location": loc_lw["id"]})

    pfx_ts = get_or_create(
        "/ipam/prefixes/", "prefix", "100.64.0.0/10",
        {"prefix": "100.64.0.0/10", "namespace": ns_ts["id"],
         "status": active_id, "type": "network",
         "description": "Tailscale CGNAT prefix"})

    # ======== STEP 1: FIX gs10-vfd-1 — remove bad IP ========
    print("\n--- Step 1: Fix gs10-vfd-1 (remove 192.168.1.20) ---")
    vfd_dev = find_by_name("/dcim/devices/", "gs10-vfd-1")
    if vfd_dev:
        vfd_intfs = api("GET", "/dcim/interfaces/?device={}".format(vfd_dev["id"]))
        if vfd_intfs and vfd_intfs["count"] > 0:
            for intf in vfd_intfs["results"]:
                if intf["name"] == "rs485":
                    assigns = api("GET", "/ipam/ip-address-to-interface/?interface={}".format(intf["id"]))
                    if assigns and assigns.get("count", 0) > 0:
                        for a in assigns["results"]:
                            print("  Removing IP assignment {} from rs485".format(a["id"][:8]))
                            api("DELETE", "/ipam/ip-address-to-interface/{}/".format(a["id"]))
                    # Also delete the 192.168.1.20 IP object itself
                    ip_check = api("GET", "/ipam/ip-addresses/?address=192.168.1.20%2F24&namespace={}".format(ns_global["id"]))
                    if ip_check and ip_check.get("count", 0) > 0:
                        for ip_obj in ip_check["results"]:
                            print("  Deleting IP 192.168.1.20/24 object {}".format(ip_obj["id"][:8]))
                            api("DELETE", "/ipam/ip-addresses/{}/".format(ip_obj["id"]))
        # Update gs10-vfd-1 comments
        api("PATCH", "/dcim/devices/{}/".format(vfd_dev["id"]),
            {"comments": "GS10 VFD - Modbus RTU RS-485 via PLC bridge. No IP address (serial only)."})
        print("  gs10-vfd-1 fix complete")

    # ======== STEP 2+3: CREATE DEVICES ========
    print("\n--- Step 2+3: Create/Update Devices ---")

    # Service comments for each device
    comments = {
        "alpha": (
            "ALPHA node (Tailscale: macaroni) — Orchestrator + Boss Agent (Tony Macaroni)\n"
            "Services: LLM Router :7100, Boss Agent (Tony)\n"
            "SMB host for /Users/Shared/cluster/\n"
            "Cowork scheduled tasks: midnight, 6AM, Sunday 2AM\n"
            "Discord webhook: #alpha-status"
        ),
        "bravo": (
            "BRAVO node (Tailscale: factorylm-bravo) — Compute node\n"
            "Services: Ollama :11434\n"
            "Models: see /cluster/models/ manifest\n"
            "SMB mount to Alpha"
        ),
        "charlie": (
            "CHARLIE node (Tailscale: charlienodes-mac-mini) — Vector KB + Nautobot host\n"
            "Services: Qdrant :8000, Nautobot :8443, CompactCom :5020, Pi-Factory Web :8081\n"
            "Cosmos Cookoff sim :8080\n"
            "Docker via Colima, SMB mount to Alpha"
        ),
        "pi-factory": (
            "Pi edge node (Tailscale: factorylm-edge-pi) — Garage sensor bridge\n"
            "Status: RESERVED — hardware deployed, software pending"
        ),
        "micro820-1": (
            "Allen-Bradley Micro820 PLC\n"
            "Modbus TCP: 192.168.1.100:502\n"
            "Registers: HR100=motor_speed, HR101=current, HR102=temp\n"
            "Coils: Coil0=motor_run, Coil1=motor_stop, Coil2=fault\n"
            "Connected Controls Workbench programming"
        ),
        "gs10-vfd-1": (
            "GS10 VFD - Modbus RTU RS-485 via PLC bridge. No IP address (serial only).\n"
            "Motor speed, current, temp monitoring via PLC bridge"
        ),
        "sg605-sw-1": (
            "Netgear SG605 5-port unmanaged switch\n"
            "Cluster backbone — connects all LAN devices\n"
            "No management interface (unmanaged switch)"
        ),
        "plc-laptop": (
            "PLC Laptop (Tailscale: laptop-0ka3c70h) — Windows workstation\n"
            "Services: Jarvis :8765, Matrix API :8000, Demo UI :8080,\n"
            "PLC Modbus Bridge :8001, Conveyor Backend :3001, Webcam :8081\n"
            "Factory IO installed, scene: Sorting by Height\n"
            "Connected Controls Workbench for Micro820"
        ),
        "travel-laptop": (
            "TRAVEL node (Tailscale: miguelomaniac) — Windows laptop\n"
            "Services: Jarvis :8765\n"
            "Bots: Friday (@FRIDAY_MCU_bot), Pepper (@Spicyclawd_bot)\n"
            "Mobile entry point, always reconnects via Tailscale"
        ),
        "factorylm-prod": (
            "Primary VPS (Tailscale: factorylm-prod) — DigitalOcean NYC\n"
            "WAN: 165.245.138.91 (Miami)\n"
            "Services: Jarvis :8765, RemoteMe :8100, n8n :5678, OpenClaw :8340,\n"
            "Langfuse :8070, Mission Control :3000, Flower :5555,\n"
            "Caddy :80/:443, PostgreSQL :5432, Redis :6379\n"
            "Bots: Gus (@FactoryLM_bot), RemoteMe (@JarvisMIO_bot), Ultron (@UltronVPS_bot)"
        ),
        "factorylm-hetzner": (
            "Hetzner cloud VPS (Tailscale: factorylm-hetzner) — Falkenstein DC\n"
            "Status: Fresh, pending setup\n"
            "No services running yet"
        ),
        "srv1078052": (
            "Legacy VPS (Tailscale: srv1078052) — NYC datacenter\n"
            "WAN: 72.60.175.144\n"
            "No services running — candidate for decommission"
        ),
        "pixel-9a": (
            "Mike's primary phone (Tailscale: pixel-9a)\n"
            "Android, Tailscale mobile client\n"
            "Used for remote cluster monitoring"
        ),
        "motorola-edge-2022": (
            "Retired phone (Tailscale: motorola-edge-2022)\n"
            "Offline 22+ days — DECOMMISSIONING\n"
            "TS IP: 100.100.161.45"
        ),
    }

    # Device definitions: (name, device_type, role, location, status, ts_hostname)
    device_defs = [
        ("alpha", "Mac Mini M4", "Boss Agent", loc_lw, active_id),
        ("bravo", "Mac Mini M4", "Server", loc_lw, active_id),
        # charlie already exists - update only
        # pi-factory already exists - update only
        # micro820-1 already exists - update only
        # gs10-vfd-1 already exists - update only
        # sg605-sw-1 already exists - update only
        ("plc-laptop", "ThinkPad", "PLC Laptop", loc_lw, active_id),
        ("travel-laptop", "ThinkPad", "Travel Laptop", loc_ts, active_id),
        ("factorylm-prod", "VPS", "Cloud Server", loc_do, active_id),
        ("factorylm-hetzner", "Hetzner Cloud", "Cloud Server", loc_hz, active_id),
        ("srv1078052", "VPS", "Cloud Server", loc_do, active_id),
        ("pixel-9a", "Pixel 9A", "Mobile Phone", loc_mob, offline_id),
        ("motorola-edge-2022", "Motorola Edge 2022", "Mobile Phone", loc_mob, decom_id),
    ]

    devices = {}

    # First, collect already-existing devices
    for name in ["charlie", "pi-factory", "micro820-1", "gs10-vfd-1", "sg605-sw-1"]:
        d = find_by_name("/dcim/devices/", name)
        if d:
            devices[name] = d
            print("  EXISTS (pre-seeded): {} -> {}".format(name, d["id"][:8]))
            # Update comments
            api("PATCH", "/dcim/devices/{}/".format(d["id"]),
                {"comments": comments.get(name, d.get("comments", ""))})
        else:
            print("  WARNING: expected device {} not found!".format(name))

    # Create new devices
    for dev_name, dt_model, role_name, location, status_id in device_defs:
        d = get_or_create(
            "/dcim/devices/", "name", dev_name,
            {"name": dev_name,
             "device_type": dtypes[dt_model]["id"],
             "role": roles[role_name]["id"],
             "location": location["id"],
             "status": status_id,
             "comments": comments.get(dev_name, "")})
        if d:
            devices[dev_name] = d
            # Ensure comments are up to date
            api("PATCH", "/dcim/devices/{}/".format(d["id"]),
                {"comments": comments.get(dev_name, "")})

    # ======== STEP 4: INTERFACES + IPS ========
    print("\n--- Step 4: Interfaces + IPs ---")

    # Helper to create interface + IP + assignment
    def ensure_interface(dev_name, intf_name, intf_type, ip_addr, namespace_id, description=""):
        if dev_name not in devices or not devices[dev_name]:
            print("  SKIP: device {} not found".format(dev_name))
            return
        dev_id = devices[dev_name]["id"]

        # Get or create interface
        existing = api("GET", "/dcim/interfaces/?device={}&name={}".format(dev_id, intf_name))
        if existing and existing.get("count", 0) > 0:
            intf = existing["results"][0]
            print("  EXISTS intf: {}/{} -> {}".format(dev_name, intf_name, intf["id"][:8]))
        else:
            intf = api("POST", "/dcim/interfaces/", {
                "device": dev_id,
                "name": intf_name,
                "type": intf_type,
                "status": active_id,
            })
            if intf:
                print("  CREATED intf: {}/{} -> {}".format(dev_name, intf_name, intf["id"][:8]))
            else:
                return

        if not ip_addr:
            return  # Interface-only, no IP (e.g. rs485)

        # Get or create IP address
        encoded_ip = ip_addr.replace("/", "%2F")
        ip_existing = api("GET", "/ipam/ip-addresses/?address={}&namespace={}".format(
            encoded_ip, namespace_id))
        if ip_existing and ip_existing.get("count", 0) > 0:
            ip_obj = ip_existing["results"][0]
            print("  EXISTS IP: {} -> {}".format(ip_addr, ip_obj["id"][:8]))
        else:
            ip_obj = api("POST", "/ipam/ip-addresses/", {
                "address": ip_addr,
                "namespace": namespace_id,
                "status": active_id,
                "description": description,
            })
            if ip_obj:
                print("  CREATED IP: {} -> {}".format(ip_addr, ip_obj["id"][:8]))
            else:
                return

        # Create IP-to-interface assignment
        # Check if already assigned
        all_assigns = api("GET", "/ipam/ip-address-to-interface/?ip_address={}&interface={}".format(
            ip_obj["id"], intf["id"]))
        if all_assigns and all_assigns.get("count", 0) > 0:
            print("  EXISTS assign: {} -> {}/{}".format(ip_addr, dev_name, intf_name))
        else:
            assign = api("POST", "/ipam/ip-address-to-interface/", {
                "ip_address": ip_obj["id"],
                "interface": intf["id"],
            })
            if assign:
                print("  ASSIGNED: {} -> {}/{}".format(ip_addr, dev_name, intf_name))

    # LAN interfaces (eth0) — Global namespace
    lan_interfaces = [
        ("charlie", "eth0", "1000base-t", "192.168.1.12/24", "CHARLIE LAN"),
        ("alpha", "eth0", "1000base-t", "192.168.1.10/24", "ALPHA LAN"),
        ("bravo", "eth0", "1000base-t", "192.168.1.11/24", "BRAVO LAN"),
        ("pi-factory", "eth0", "1000base-t", "192.168.1.30/24", "Pi-Factory LAN"),
        ("micro820-1", "eth0", "100base-tx", "192.168.1.100/24", "Micro820 PLC"),
        ("sg605-sw-1", "port1", "1000base-t", "192.168.1.1/24", "SG605 Switch"),
        ("plc-laptop", "eth0", "1000base-t", "192.168.1.20/24", "PLC Laptop LAN"),
    ]
    for dev_name, intf_name, intf_type, ip_addr, desc in lan_interfaces:
        ensure_interface(dev_name, intf_name, intf_type, ip_addr, ns_global["id"], desc)

    # Tailscale interfaces (tailscale0) — Tailscale namespace
    ts_interfaces = [
        ("alpha", "tailscale0", "virtual", "100.108.19.94/32", "macaroni"),
        ("bravo", "tailscale0", "virtual", "100.86.236.11/32", "factorylm-bravo"),
        ("charlie", "tailscale0", "virtual", "100.82.246.52/32", "charlienodes-mac-mini"),
        ("pi-factory", "tailscale0", "virtual", "100.66.216.6/32", "factorylm-edge-pi"),
        ("plc-laptop", "tailscale0", "virtual", "100.72.2.99/32", "laptop-0ka3c70h"),
        ("travel-laptop", "tailscale0", "virtual", "100.83.251.23/32", "miguelomaniac"),
        ("factorylm-prod", "tailscale0", "virtual", "100.68.120.99/32", "factorylm-prod"),
        ("factorylm-hetzner", "tailscale0", "virtual", "100.67.25.53/32", "factorylm-hetzner"),
        ("srv1078052", "tailscale0", "virtual", "100.102.30.102/32", "srv1078052"),
        ("pixel-9a", "tailscale0", "virtual", "100.73.197.64/32", "pixel-9a"),
        ("motorola-edge-2022", "tailscale0", "virtual", "100.100.161.45/32", "motorola-edge-2022"),
    ]
    for dev_name, intf_name, intf_type, ip_addr, desc in ts_interfaces:
        ensure_interface(dev_name, intf_name, intf_type, ip_addr, ns_ts["id"], desc)

    # Ensure existing switch ports still exist (ports 2-5, no IP)
    for port_num in range(2, 6):
        ensure_interface("sg605-sw-1", "port{}".format(port_num), "1000base-t", None, None)

    # ========================= SUMMARY =========================
    print("\n" + "=" * 60)
    print("SEED COMPLETE")
    dev_count = api("GET", "/dcim/devices/")
    ip_count = api("GET", "/ipam/ip-addresses/")
    intf_count = api("GET", "/dcim/interfaces/")
    print("  Devices:    {}".format(dev_count["count"] if dev_count else "?"))
    print("  Interfaces: {}".format(intf_count["count"] if intf_count else "?"))
    print("  IPs:        {}".format(ip_count["count"] if ip_count else "?"))
    print("=" * 60)


if __name__ == "__main__":
    main()
