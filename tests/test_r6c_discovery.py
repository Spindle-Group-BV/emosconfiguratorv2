import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.r6c_discovery import parse, assign, scan

# Header samples from the two EMOS captures, with JPEG data omitted.
A = bytes.fromhex("ffffffffffff dc3643c05f14 0800 450005c8000040004011aee4 c0a8025a c0a80296 c354c35405b40000 801a305e00478b13454d4f53 0001cab0015ea078")
B = bytes.fromhex("ffffffffffff dc3643c05f1f 0800 450005c80000400040118222 c0a8025b efffffff c354c35605b40000 801a76a20ba3a838454d4f53 00017130015ea078")


class Discovery(unittest.TestCase):
    def test_ports(self):
        a, b = map(parse, (A, B))
        self.assertEqual((a["ip"], a["mode"], a["udp_dport"]), ("192.168.2.90", "unicast", 50004))
        self.assertEqual((b["ip"], b["destination"], b["udp_dport"]),
                         ("192.168.2.91", "239.255.255.255", 50006))
        self.assertEqual(b["mac"], "dc:36:43:c0:5f:1f")

    def test_vlan_and_marker(self):
        tagged = B[:12] + bytes.fromhex("81000001") + B[12:]
        self.assertEqual(parse(tagged.replace(b"\x80\x1a", b"\x80\x9a")), parse(B))

    def test_noise(self):
        for frame in [B[:i] for i in range(len(B))] + [
                B.replace(b"EMOS", b"NOPE"), B.replace(b"\x80\x1a", b"\x80\x60"),
                B.replace(b"\xc3\x56", b"\xc3\x57")]:
            self.assertIsNone(parse(frame))

    def test_mac_survives_port_change_and_absence(self):
        a, b = map(parse, (A, B))
        old = assign([], {b["mac"]: b, a["mac"]: a}, "first")["slots"]
        rows = assign(old, {b["mac"]: dict(b, udp_dport=50004)}, "second")["slots"]
        self.assertFalse(rows[0]["detected"])
        self.assertEqual(rows[0]["last_seen"], "first")
        self.assertEqual(rows[1]["slot"], 2)
        self.assertEqual(rows[1]["udp_dport"], 50004)

    def test_collision(self):
        with self.assertRaises(ValueError):
            assign([], {"a": parse(B), "b": parse(B)}, "now")

    def test_full(self):
        old = [dict(slot=i, mac=str(i)) for i in range(1, 5)]
        self.assertEqual(assign(old, {"extra": parse(B)}, "now")["overflow"], ["extra"])

    def test_scan_failure_preserves_snapshot(self):
        with tempfile.TemporaryDirectory() as d, patch("app.r6c_discovery.capture") as capture:
            path = Path(d) / "state.json"
            capture.return_value = {parse(B)["mac"]: parse(B)}
            scan(path, "eth0")
            before = path.read_bytes()
            capture.side_effect = PermissionError()
            with self.assertRaises(PermissionError):
                scan(path, "eth0")
            self.assertEqual(before, path.read_bytes())

    def test_reset_discards_old_assignment(self):
        with tempfile.TemporaryDirectory() as d, patch("app.r6c_discovery.capture") as capture:
            path = Path(d) / "state.json"
            capture.return_value = {parse(B)["mac"]: parse(B)}
            scan(path, "eth0")
            capture.return_value = {}
            self.assertEqual(len(scan(path, "eth0")["slots"]), 1)
            self.assertEqual(scan(path, "eth0", 1)["slots"], [])
