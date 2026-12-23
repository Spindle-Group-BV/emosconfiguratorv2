"""Bounded passive discovery on the dedicated EMOS Ethernet interface."""
import fcntl
import json
import os
import socket
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

PORTS = (50004, 50006, 50008, 50010)


def parse(frame):
    """Read only Ethernet and IPv4/UDP/RTP headers from a truncated capture."""
    if len(frame) < 14 or frame[6:9] != bytes.fromhex("dc3643"):
        return
    offset = 14
    while frame[offset-2:offset] in (b"\x81\x00", b"\x88\xa8"):
        offset += 4
    if frame[offset-2:offset] != b"\x08\x00":
        return
    ip = frame[offset:]
    if len(ip) < 20 or ip[0] >> 4 != 4 or ip[9] != 17:
        return
    ihl = (ip[0] & 15) * 4
    if ihl < 20 or int.from_bytes(ip[6:8], "big") & 0x3fff:
        return
    udp = ip[ihl:]
    size = int.from_bytes(udp[4:6], "big")
    if len(udp) < 28 or size < 28 or size + ihl > int.from_bytes(ip[2:4], "big"):
        return
    port = int.from_bytes(udp[2:4], "big")
    rtp = udp[8:]
    if port not in PORTS or rtp[0] >> 6 != 2 or rtp[1] & 127 != 26:
        return
    if rtp[8:12] != b"EMOS":
        return
    return dict(mac=frame[6:12].hex(":"), ip=socket.inet_ntoa(ip[12:16]),
                destination=socket.inet_ntoa(ip[16:20]), udp_dport=port,
                mode="multicast" if 224 <= ip[16] <= 239 else "unicast")


def capture(interface, seconds=3):
    seen = {}
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)) as sock:
        sock.bind((interface, 0))
        sock.settimeout(0.2)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                frame, address = sock.recvfrom(128)
            except TimeoutError:
                continue
            if address[2] == socket.PACKET_OUTGOING:
                continue
            cam = parse(frame)
            if cam:
                seen[cam["mac"]] = cam
    return seen


def assign(previous, seen, now):
    slots = {row["slot"]: dict(row, detected=False) for row in previous}
    by_mac = {row["mac"]: slot for slot, row in slots.items()}
    if (len(previous) != len(slots) or len(by_mac) != len(slots)
            or not set(slots) <= {1, 2, 3, 4}):
        raise ValueError("Invalid persisted slot mapping")
    overflow = []
    destinations = set()
    for mac, cam in sorted(seen.items(), key=lambda item: (item[1]["udp_dport"], item[0])):
        endpoint = cam["destination"], cam["udp_dport"]
        if endpoint in destinations:
            raise ValueError("Multiple cameras on the same RTP destination")
        destinations.add(endpoint)
        slot = by_mac.get(mac)
        if slot is None:
            free = [i for i in range(1, 5) if i not in slots]
            if not free:
                overflow.append(mac)
                continue
            preferred = PORTS.index(cam["udp_dport"]) + 1
            slot = preferred if preferred in free else free[0]
        slots[slot] = dict(cam, slot=slot, detected=True, last_seen=now)
    return dict(scanned_at=now, slots=[slots[i] for i in sorted(slots)], overflow=overflow)


def scan(path, interface, epoch=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        snapshot = json.loads(path.read_text()) if path.exists() else {}
        old = snapshot.get("slots", []) if snapshot.get("epoch", 0) == epoch else []
        result = assign(old, capture(interface), datetime.now(timezone.utc).isoformat())
        result["interface"] = interface
        result["epoch"] = epoch
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as out:
            json.dump(result, out, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(out.name, 0o644)
        os.replace(out.name, path)
        return result


if __name__ == "__main__":
    settings = Path("/var/lib/emos-control/settings.json")
    interface = os.getenv("EMOS_CAMERA_IFACE", "eth0")
    epoch = 0
    if settings.exists():
        data = json.loads(settings.read_text())
        interface, epoch = data["interface"], data.get("epoch", 0)
    print(json.dumps(scan(Path("/var/lib/emos-r6c/discovery.json"), interface, epoch)))
