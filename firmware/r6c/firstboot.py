"""Run once on the target. Never supply fleet-wide credentials."""
import os
import re
import secrets
import socket
import subprocess
from pathlib import Path


def provision(root, sethost, keygen):
    marker = root / "var/lib/spindle/provisioned"
    if marker.exists():
        return
    machine = (root / "etc/machine-id").read_text().strip()
    if not re.fullmatch("[0-9a-f]{32}", machine) or not int(machine, 16):
        raise ValueError("Missing machine identity")
    token = root / "etc/emos/admin-token"
    if not token.exists():
        tmp = token.with_suffix(".new")
        tmp.write_text(secrets.token_urlsafe(32) + "\n")
        tmp.chmod(0o600)
        os.replace(tmp, token)
    if len(token.read_text().strip()) < 32:
        raise ValueError("Invalid management token")
    hostname = "spindle-emos-" + machine[-10:]
    (root / "etc/hostname").write_text(hostname + "\n")
    sethost(hostname.encode())
    keygen(["ssh-keygen", "-A"], check=True)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()


if __name__ == "__main__":
    os.umask(0o077)
    provision(Path("/"), socket.sethostname, subprocess.run)
