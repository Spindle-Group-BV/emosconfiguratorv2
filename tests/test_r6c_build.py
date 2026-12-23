from pathlib import Path
import tempfile
import subprocess
import unittest


class Build(unittest.TestCase):
    def test_check_arm64_fixture(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            base = root / "base"
            vendor = root / "sd-fuse"
            work = root / "output"

            def put(path, data=b"fixture"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                path.chmod(0o755)

            for file in ("build-rootfs-img.sh", "mk-emmc-image.sh", "eflasher/parameter.txt",
                         "ubuntu-noble-minimal-arm64/parameter.txt"):
                put(vendor / file)
            for mod in ("fastapi", "uvicorn"):
                put(base / "usr/lib/python3/dist-packages" / mod / "__init__.py")
            put(base / "usr/lib/os-release", b'VERSION_ID="24.04"\n')
            for name in ("libgstrtspclientsink.so", "libgstrtp.so", "libgstudp.so"):
                put(base / "usr/lib/aarch64-linux-gnu/gstreamer-1.0" / name)
            # Minimal non-runnable AArch64 ELF header to exercise the 'file' check.
            elf = b"\x7fELF\x02\x01\x01" + bytes(9) + b"\x02\x00\xb7\x00\x01" + bytes(43)
            for filename in ("bin/ffmpeg", "bin/openssl", "sbin/netplan", "bin/ssh-keygen", "bin/ffprobe", "bin/gst-launch-1.0",
                             "bin/gst-inspect-1.0", "local/bin/mediamtx", "bin/python3"):
                put(base / "usr" / filename, elf)
            cmd = ["bash", "firmware/r6c/build-emmc.sh", vendor, base, work]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertFalse(work.exists())
            put(base / "etc/emos/admin-token")
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertFalse(work.exists())
