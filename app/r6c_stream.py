"""One independent systemd worker per slot. No shell or web privileges."""
import argparse
import ipaddress
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from .r6c_discovery import PORTS

SNAPSHOT = Path("/var/lib/emos-r6c/discovery.json")
PROFILES = Path("/etc/emos/streams.json")
SETTINGS = Path("/var/lib/emos-control/settings.json")
BASE = "rtsp://127.0.0.1:8554"


def age(iso):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds()


def pipeline(slot, snapshot, profile):
    if slot not in range(1, 5):
        raise ValueError("Invalid slot")
    if not profile.get("enabled", False):
        return None
    if profile["enabled"] is not True:
        raise ValueError("enabled must be boolean")
    if not 0 <= age(snapshot["scanned_at"]) <= 45:
        return None
    cam = next((c for c in snapshot["slots"] if c["slot"] == slot), None)
    if not cam or not cam["detected"]:
        return None
    port = cam["udp_dport"]
    address = ipaddress.IPv4Address(cam["destination"])
    iface = snapshot["interface"]
    if port not in PORTS or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", iface):
        raise ValueError("Invalid UDP destination port or interface")
    args = ["gst-launch-1.0", "-q", "udpsrc", f"port={port}", f"address={address}",
            "buffer-size=2097152"]
    if address.is_multicast:
        args += ["auto-multicast=true", f"multicast-iface={iface}"]
    args += ["!", "application/x-rtp,media=video,payload=26,encoding-name=JPEG,clock-rate=90000",
             "!", "rtpjitterbuffer", "latency=60", "drop-on-latency=true",
             "!", "rtpjpegdepay", "!", "queue", "leaky=downstream", "max-size-buffers=3"]
    codec = profile["codec"]
    if codec in ("h264", "h265"):
        rate = profile.get("kbps", 1500)
        fps = profile.get("fps", 25)
        if type(rate) is not int or not 250 <= rate <= 10000 or fps not in (5, 10, 15, 20, 25, 30) or type(fps) is not int:
            raise ValueError("Invalid bitrate or frame rate")
        decoder = profile.get("decoder", "mppjpegdec")
        if decoder not in ("jpegdec", "mppjpegdec"):
            raise ValueError("Unsupported decoder")
        resolution = profile.get("resolution", "source")
        if resolution not in ("source", "960x720", "640x480"):
            raise ValueError("Invalid resolution")
        args += ["!", decoder, "!", "videorate", "drop-only=true", f"max-rate={fps}",
                 "!", "videoconvert"]
        caps = "video/x-raw,format=NV12"
        if resolution != "source":
            width, height = resolution.split("x")
            args += ["!", "videoscale"]
            caps += f",width={width},height={height}"
        args += ["!", caps,
                 "!", f"mpp{codec}enc", "rc-mode=cbr", f"bps={rate * 1000}", f"gop={fps}",
                 "!", f"{codec}parse", "config-interval=-1"]
    elif codec != "mjpeg":
        raise ValueError("Unknown codec")
    return args + ["!", "rtspclientsink", f"location={BASE}/slot{slot}", "protocols=tcp"]


def probe(slot):
    """Require two received video packets, independent of SDP metadata."""
    try:
        result = subprocess.run([
            "ffprobe", "-v", "error", "-rtsp_transport", "tcp", "-select_streams", "v:0",
            "-read_intervals", "%+#2", "-show_entries", "packet=size", "-of", "csv=p=0",
            f"{BASE}/slot{slot}"], capture_output=True, text=True, timeout=6)
    except subprocess.TimeoutExpired:
        return False
    sizes = [s for s in result.stdout.splitlines() if s.isdigit() and int(s)]
    return result.returncode == 0 and len(sizes) >= 2


def report(slot, status):
    path = Path(f"/run/emos-stream-{slot}/status.json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(status=status, checked_at=time.time())))
    os.replace(tmp, path)


def stop(child):
    if child and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def run(slot):
    child = current = None
    failures = 0
    check_at = 0
    try:
        while True:
            snapshot = json.loads(SNAPSHOT.read_text()) if SNAPSHOT.exists() else None
            if SETTINGS.exists():
                settings = json.loads(SETTINGS.read_text())
                profile = settings["profiles"][str(slot)]
                if snapshot and (snapshot["interface"] != settings["interface"] or snapshot.get("epoch", 0) != settings.get("epoch", 0)):
                    snapshot = None
            else:
                profile = json.loads(PROFILES.read_text()).get(str(slot), {})
            args = pipeline(slot, snapshot, profile) if snapshot else None
            if args != current:
                stop(child)
                child = None
                current = args
                if args:
                    report(slot, "starting")
                    child = subprocess.Popen(args)
                    check_at = time.monotonic() + 4
                    failures = 0
            if not child:
                report(slot, "waiting" if profile.get("enabled") else "disabled")
            elif child.poll() is not None:
                raise RuntimeError(f"GStreamer exited with status {child.returncode}")
            elif time.monotonic() >= check_at:
                ok = probe(slot)
                report(slot, "receiving" if ok else "down")
                failures = 0 if ok else failures + 1
                if failures >= 3:
                    raise RuntimeError("Three consecutive MediaMTX probe failures")
                check_at = time.monotonic() + 10
            time.sleep(2)
    finally:
        stop(child)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("slot", type=int, choices=range(1, 5))
    number = parser.parse_args().slot
    try:
        run(number)
    except Exception:
        report(number, "error")
        raise
