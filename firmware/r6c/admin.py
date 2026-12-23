"""R6C-only privileged service. No shell, uploaded paths or arbitrary commands."""
import base64
import http.client
import ipaddress
import json
import logging
import os
from pathlib import Path
import pwd
import re
import secrets
import socket
import subprocess
import tempfile
import time

RUN = Path("/run/emos-admin")
STATE = Path("/var/lib/emos-admin")
CONF = Path("/etc/netplan/90-emos.yaml")
TEST = Path("/run/netplan/90-emos.yaml")
KEY = Path("/etc/emos/release.pem")
APP = Path("/opt/emos/app")
FILES = ("r6c_stream.py", "r6c_control.py", "r6c_discovery.py", "templates/r6c.html")
UNITS = ["emos-control.service"] + [f"emos-stream@{n}.service" for n in range(1, 5)]


def write(path, content, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as tmp:
        tmp.write(content)
        os.fchmod(tmp.fileno(), mode)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


LIB = Path("/lib/netplan")


def netplan(ports, names):
    allowed = {n for n in names if re.fullmatch(r"(eth|en)[A-Za-z0-9_-]{1,13}", n)}
    if not isinstance(ports, dict) or len(ports) != 2 or set(ports) != allowed:
        raise ValueError("Kies beide ethernetpoorten")
    networks, devices = [], {}
    gateway = False
    for name, cfg in ports.items():
        if not isinstance(cfg, dict) or set(cfg) - {"address", "gateway"}:
            raise ValueError("Onbekend veld")
        dev = devices[name] = {"dhcp4": not cfg, "optional": True}
        if not cfg:
            continue
        if "/" not in cfg.get("address", ""):
            raise ValueError("Geef een prefix op")
        addr = ipaddress.IPv4Interface(cfg["address"])
        net = addr.network
        if (addr.ip in (net.network_address, net.broadcast_address) or addr.ip.is_multicast
                or addr.ip.is_loopback or addr.ip.is_reserved or addr.ip.is_unspecified
                or any(net.overlaps(other) for other in networks)):
            raise ValueError("Ongeldig adres of overlappend subnet")
        networks.append(net)
        dev["addresses"] = [str(addr)]
        if cfg.get("gateway"):
            gw = ipaddress.IPv4Address(cfg["gateway"])
            if gateway or gw not in net or gw in (net.network_address, net.broadcast_address, addr.ip):
                raise ValueError("Ongeldige of dubbele gateway")
            gateway = True
            dev["routes"] = [{"to": "default", "via": str(gw)}]
    for metric, name in enumerate(sorted(devices), 200):
        if devices[name]["dhcp4"]:
            devices[name]["dhcp4-overrides"] = {"route-metric": metric}
    return json.dumps({"network": {"version": 2, "renderer": "networkd", "ethernets": devices}})


def read_ports(path):
    if not path.exists():
        return {}
    devices = json.loads(path.read_text())["network"]["ethernets"]
    return {n: {} if d["dhcp4"] else dict(address=d["addresses"][0],
            gateway=d.get("routes", [{}])[0].get("via", "")) for n, d in devices.items()}


def apply():
    for action in ("generate", "apply"):
        subprocess.run(["/usr/sbin/netplan", action], timeout=20, check=True)


def version():
    path = STATE / "version"
    return int(path.read_text()) if path.exists() else 1


def verify(data):
    payload = base64.b64decode(data["payload"], validate=True)
    with tempfile.NamedTemporaryFile() as sig:
        sig.write(base64.b64decode(data["signature"], validate=True))
        sig.flush()
        subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", str(KEY),
                        "-signature", sig.name], input=payload, timeout=4, check=True)
    package = json.loads(payload)
    if (package["target"] != "emos-r6c" or type(package["version"]) is not int
            or package["version"] <= version() or set(package["files"]) != set(FILES)):
        raise ValueError("Ongeldige versie of inhoud")
    for name in FILES:
        content = package["files"][name]
        if not isinstance(content, str) or not content:
            raise ValueError(name)
        if name.endswith(".py"):
            compile(content, name, "exec")
    return package


def activate(package):
    for name in FILES:
        write(APP / name, package["files"][name], 0o644)
    write(STATE / "version", str(package["version"]))
    subprocess.run(["systemctl", "restart", *UNITS], timeout=45, check=True)


def recover():
    backup = STATE / "pending.json"
    if backup.exists():
        activate(json.loads(backup.read_text()))
        backup.unlink()


def install(package):
    backup = STATE / "pending.json"
    write(backup, json.dumps(dict(version=version(), files={n: (APP / n).read_text() for n in FILES})))
    try:
        activate(package)
        for _ in range(15):
            time.sleep(1)
            conn = http.client.HTTPConnection("127.0.0.1", 8080, timeout=2)
            try:
                conn.request("GET", "/api/r6c/settings")
                res = conn.getresponse()
                if res.status == 200 and set(json.loads(res.read())["profiles"]) == set("1234"):
                    backup.unlink()
                    return
            except (OSError, http.client.HTTPException):
                pass
            finally:
                conn.close()
        raise RuntimeError("API health check failed")
    finally:
        recover()


class Admin:
    trial = None
    expires = 0

    def publish(self):
        write(RUN / "status.json", json.dumps(dict(trial=self.trial, version=version(),
              expires=self.expires, managed=CONF.is_file(), ports=read_ports(TEST if self.trial else CONF))), 0o644)

    def rollback(self):
        self.trial = None
        TEST.unlink(missing_ok=True)
        self.publish()
        apply()

    def expire(self):
        if self.trial and time.monotonic() >= self.expires:
            self.rollback()

    def prepare(self, op, data):
        self.expire()
        if op == "confirm":
            if not self.trial or data["trial"] != self.trial:
                raise ValueError("Expired")
            write(CONF, TEST.read_text())
            TEST.unlink()
            self.trial = None
            self.publish()
            return
        if self.trial:
            raise ValueError("Trial in progress")
        if op == "ports":
            if not CONF.is_file():
                raise ValueError("Managed network required")
            text = netplan(data, [name for _, name in socket.if_nameindex()])
            for folder in (CONF.parent, TEST.parent, LIB):
                if any(p not in (CONF, TEST) for p in folder.glob("*.yaml")):
                    raise ValueError("Unmanaged netplan files")
            TEST.parent.mkdir(exist_ok=True)
            write(TEST, text)
            return self.start_trial
        if op == "update":
            package = verify(data)
            return lambda: install(package)
        raise ValueError("Invalid request")

    def start_trial(self):
        try:
            apply()
            self.trial = secrets.token_hex(16)
            self.expires = time.monotonic() + 90
            self.publish()
        except Exception:
            self.rollback()
            raise


def main():
    admin = Admin()
    recover()
    if TEST.exists():
        admin.rollback()
    admin.publish()
    path = RUN / "control"
    path.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        path.chmod(0o600)
        os.chown(path, pwd.getpwnam("emos-control").pw_uid, -1)
        server.listen(4)
        server.settimeout(1)
        while True:
            admin.expire()
            try:
                client, _ = server.accept()
            except socket.timeout:
                continue
            with client:
                client.settimeout(2)
                try:
                    with client.makefile("rb") as stream:
                        raw = stream.read(1100000)
                    if len(raw) >= 1100000:
                        raise ValueError("Request too large")
                    op, data = json.loads(raw)
                    action = admin.prepare(op, data)
                except Exception:
                    logging.exception("Request rejected")
                    try:
                        client.sendall(b'{"error":"Controleer netwerk, bevestiging of pakket. Zie emos-admin.service."}')
                    except OSError:
                        pass
                    continue
                try:
                    client.sendall(b'{"accepted":true}')
                except OSError:
                    pass
            if action:
                time.sleep(1)
                action()
                admin.publish()


if __name__ == "__main__":
    main()
