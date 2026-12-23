"""Create a dedicated two-interface configuration in a clean staging tree."""
from pathlib import Path
import sys
from admin import netplan, write

base = Path(sys.argv[1]).resolve(strict=True)
names = sys.argv[2:]
if base == Path("/") or len(names) != 2 or any(
        list((base / folder).glob("*.yaml")) for folder in ("etc/netplan", "lib/netplan", "run/netplan")):
    raise SystemExit("Require two NIC names and a dedicated offline base without unmanaged Netplan YAML")
dest = base / "etc/netplan/90-emos.yaml"
dest.parent.mkdir(exist_ok=True, parents=True)
write(dest, netplan(dict.fromkeys(names, {}), names))
write(base / "etc/emos/r6c.conf", "EMOS_CAMERA_IFACE=" + names[0] + "\n", 0o644)
