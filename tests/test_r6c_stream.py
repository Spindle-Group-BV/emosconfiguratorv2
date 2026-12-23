import json
import subprocess
import unittest
from unittest.mock import patch
from pathlib import Path
from datetime import datetime, timezone

from app.r6c_stream import pipeline, probe


class Streaming(unittest.TestCase):
    def setUp(self):
        self.camera = dict(slot=2, detected=True, destination="239.255.255.255", udp_dport=50006)
        self.snapshot = dict(interface="eth0", slots=[self.camera],
                             scanned_at=datetime.now(timezone.utc).isoformat())
        self.profile = dict(enabled=True, codec="h264")

    def args(self):
        return pipeline(2, self.snapshot, self.profile)

    def test_multicast_h264(self):
        args = self.args()
        for value in ["multicast-iface=eth0", "address=239.255.255.255", "port=50006",
                      "mpph264enc", "bps=1500000", "location=rtsp://127.0.0.1:8554/slot2"]:
            self.assertIn(value, args)

    def test_unicast_passthrough(self):
        self.camera["destination"] = "192.168.2.150"
        self.profile["codec"] = "mjpeg"
        self.assertNotIn("multicast-iface=eth0", self.args())
        self.assertNotIn("videoconvert", self.args())

    def test_h265(self):
        self.profile.update(codec="h265", fps=15, kbps=800)
        self.assertIn("mpph265enc", self.args())
        self.assertIn("bps=800000", self.args())

    def test_bad_profile(self):
        for key, value in [("kbps", -1), ("decoder", "invalid"), ("fps", 75)]:
            with self.assertRaises(ValueError):
                pipeline(2, self.snapshot, dict(self.profile, **{key: value}))

    def test_absence_or_stale(self):
        self.camera["detected"] = False
        self.assertIsNone(self.args())
        self.camera["detected"] = True
        self.snapshot["scanned_at"] = "2024-01-01T00:00:00+00:00"
        self.assertIsNone(self.args())

    def test_opt_in(self):
        profiles = json.loads(Path("firmware/r6c/streams.json").read_text())
        self.assertEqual(list(profiles), list("1234"))
        self.assertIsNone(pipeline(2, self.snapshot, profiles["2"]))

    @patch("app.r6c_stream.subprocess.run")
    def test_health(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = "h264\n"
        self.assertFalse(probe(2))
        run.return_value.stdout = "1200\n900\n"
        self.assertTrue(probe(2))
        self.assertNotIn("-timeout", run.call_args.args[0])
        run.side_effect = subprocess.TimeoutExpired("ffprobe", 6)
        self.assertFalse(probe(2))
