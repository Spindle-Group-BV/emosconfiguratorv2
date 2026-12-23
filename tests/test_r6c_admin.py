import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from firmware.r6c import admin


class Maintenance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for key, path in dict(RUN="run", STATE="state", TEST="test/90-emos.yaml",
                              CONF="etc/90-emos.yaml", KEY="public.pem", LIB="lib", APP="app").items():
            folder = self.root / path
            (folder.parent if folder.suffix else folder).mkdir(exist_ok=True)
            ctx = patch.object(admin, key, folder)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.ports = {"eth0": {"address": "192.168.2.150/24", "gateway": "192.168.2.254"}, "eth1": {}}
        admin.CONF.write_text(admin.netplan({"eth0": {}, "eth1": {}}, self.ports))
        self.manager = admin.Admin()

    def test_bad_address(self):
        for addr in ("192.168.2.0/24", "not-an-address", "127.0.0.1/8", "192.168.2.5/24"):
            with self.assertRaises(ValueError):
                admin.netplan(dict(self.ports, eth1={"address": addr}), self.ports)

    @patch.object(admin.socket, "if_nameindex", return_value=[(1, "eth0"), (2, "eth1")])
    @patch.object(admin, "apply")
    def test_expiry_and_confirm(self, apply, interfaces):
        self.manager.prepare("ports", self.ports)()
        with self.assertRaises(ValueError):
            self.manager.prepare("confirm", {"trial": "stale"})
        self.manager.expires = 0
        self.manager.expire()
        self.assertFalse(admin.TEST.exists())
        self.assertEqual(apply.call_count, 2)
        self.assertFalse(admin.read_ports(admin.CONF)["eth0"])
        self.manager.prepare("ports", self.ports)()
        self.manager.prepare("confirm", {"trial": self.manager.trial})
        self.assertEqual(admin.read_ports(admin.CONF), self.ports)
        self.assertFalse(admin.TEST.exists())

    def test_signature(self):
        secret, blob = self.root/"private", self.root/"test.emos"
        subprocess.run(["openssl", "genrsa", "-out", secret, "2048"], check=True)
        subprocess.run(["openssl", "pkey", "-in", secret, "-pubout", "-out", admin.KEY], check=True)
        subprocess.run(["python3", "firmware/r6c/package.py", "2", secret, blob], check=True)
        data = json.loads(blob.read_bytes())
        self.assertEqual(admin.verify(data)["version"], 2)
        (admin.STATE/"version").write_text("2")
        with self.assertRaises(ValueError):
            admin.verify(data)
        with self.assertRaises(subprocess.CalledProcessError):
            admin.verify(dict(data, payload="YQ=="))

    @patch.object(admin.subprocess, "run")
    @patch.object(admin.time, "sleep")
    @patch.object(admin.http.client, "HTTPConnection")
    def test_recover(self, conn, sleep, systemctl):
        for name in admin.FILES:
            (admin.APP/name).parent.mkdir(exist_ok=True)
            (admin.APP/name).write_text("previous")
        new = dict(version=2, files=dict.fromkeys(admin.FILES, "next"))
        conn.return_value.getresponse.return_value.status = 503
        with self.assertRaises(RuntimeError):
            admin.install(new)
        self.assertEqual(admin.version(), 1)
        self.assertTrue(all((admin.APP/n).read_text() == "previous" for n in admin.FILES))
        conn.return_value.getresponse.return_value = Mock(status=200, read=lambda: b'{"profiles":{"1":{},"2":{},"3":{},"4":{}}}')
        admin.install(new)
        self.assertEqual(admin.version(), 2)
