import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app import r6c_control as control
from app.r6c_stream import pipeline
from firmware.r6c.firstboot import provision


class Control(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        token = self.root / "key"
        token.write_text("a" * 40)
        self.auth = {"Authorization": "Bearer " + token.read_text()}
        for name, value in dict(DATA=self.root, TOKEN=token,
                                SNAPSHOT=self.root / "scan.json",
                                PROFILES=Path("firmware/r6c/streams.json"),
                                interfaces=lambda: ["eth0", "eth1"]).items():
            obj = patch.object(control, name, value)
            obj.start()
            self.addCleanup(obj.stop)
        self.api = TestClient(control.app)
        self.base = "/api/r6c/"
        self.url = self.base + "settings?revision=0"
        self.data = self.api.get(self.base + "settings").json()
        self.data.pop("revision")
        self.data["interface"] = "eth0"

    def test_dashboard(self):
        self.assertIn("Cameraoverzicht", self.api.get("/").text)
        self.assertFalse(self.api.get(self.base + "status").json()["fresh"])
        self.assertEqual(self.api.get("/business").status_code, 404)

    def test_auth(self):
        self.assertEqual(self.api.put(self.url, json=self.data).status_code, 401)
        self.assertEqual(self.api.post(self.base + "scan").status_code, 401)
        self.assertFalse((self.root / "scan.request").exists())

    def test_scan(self):
        self.assertEqual(self.api.post(self.base+"scan", headers=self.auth).status_code, 202)
        self.assertTrue((self.root / "scan.request").exists())

    def test_validate(self):
        for bad in (dict(kbps=0), dict(fps=60), dict(codec="raw"), dict(resolution="16x9"),
                    dict(decoder="arbitrary"), dict(enabled="yes"), dict(extra=True)):
            data = json.loads(json.dumps(self.data))
            data["profiles"]["2"].update(bad)
            self.assertEqual(self.api.put(self.url, json=data, headers=self.auth).status_code, 422)
        self.data["interface"] = "bad"
        self.assertEqual(self.api.put(self.url, json=self.data, headers=self.auth).status_code, 422)
        self.assertFalse((self.root / "settings.json").exists())

    def test_save(self):
        self.data["interface"] = "eth1"
        self.data["profiles"]["1"].update(enabled=True, codec="h265", resolution="960x720")
        response = self.api.put(self.url, json=self.data, headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.api.put(self.url, json=self.data, headers=self.auth).status_code, 409)
        stored = self.api.get(self.base+"settings").json()
        self.assertEqual(stored["revision"], 1)
        self.assertEqual(stored["interface"], "eth1")
        with patch("app.r6c_stream.age", return_value=2):
            args = pipeline(1, dict(scanned_at="now", interface="eth1", slots=[
                dict(detected=True, slot=1, udp_dport=50004, destination="239.255.255.255")]),
                stored["profiles"]["1"])
        self.assertIn("video/x-raw,format=NV12,width=960,height=720", args)
        self.assertIn("mpph265enc", args)

    def test_assembly(self):
        for _ in range(2):
            subprocess.run(["bash", "firmware/r6c/stage-control.sh", str(self.root)], check=True)
        links = list((self.root/"etc/systemd/system").glob("*.wants/*"))
        self.assertEqual(len(links), 10)
        self.assertTrue(all(link.is_file() for link in links))
        self.assertFalse((self.root/"etc/emos/admin-token").exists())
        self.assertTrue((self.root/"opt/emos/app/templates/r6c.html").is_file())

    def test_first_boot(self):
        (self.root/"etc/emos").mkdir(parents=True)
        machine = self.root/"etc/machine-id"
        machine.write_text("0"*32)
        host, keys = Mock(), Mock()
        with self.assertRaises(ValueError):
            provision(self.root, host, keys)
        machine.write_text("b"*32)
        keys.side_effect = OSError()
        with self.assertRaises(OSError):
            provision(self.root, host, keys)
        self.assertFalse((self.root/"var/lib/spindle/provisioned").exists())
        token = self.root/"etc/emos/admin-token"
        before = token.read_text()
        keys.side_effect = None
        provision(self.root, host, keys)
        provision(self.root, host, keys)
        self.assertEqual(keys.call_count, 2)
        self.assertEqual(token.read_text(), before)
        self.assertEqual(token.stat().st_mode & 0o777, 0o600)

    def test_reset(self):
        url = self.base + "reset?revision=0"
        self.assertEqual(self.api.post(url).status_code, 401)
        self.assertEqual(self.api.post(url, headers=self.auth).status_code, 200)
        self.assertEqual(self.api.post(url, headers=self.auth).status_code, 409)
        self.assertEqual(json.loads((self.root/"settings.json").read_text())["epoch"], 1)
        self.assertNotIn("epoch", self.api.get(self.base+"settings").json())

    @patch("app.r6c_control.subprocess.run")
    def test_frame(self, run):
        url = self.base + "preview/"
        self.assertEqual(self.api.get(url+"1").status_code, 401)
        self.assertEqual(self.api.get(url+"5", headers=self.auth).status_code, 404)
        run.assert_not_called()
        run.return_value.stdout = b"\xff\xd8test"
        result = self.api.get(url+"2", headers=self.auth)
        self.assertEqual(result.content, run.return_value.stdout)
        self.assertIn("rtsp://127.0.0.1:8554/slot2", run.call_args.args[0])

    def test_permissions(self):
        for path in ("ports", "confirm", "update"):
            self.assertEqual(self.api.post(self.base+path, json={}).status_code, 401)
