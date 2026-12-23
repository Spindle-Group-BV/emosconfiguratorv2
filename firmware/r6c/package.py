"""Sign offline with a release key that never enters the firmware."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
from admin import FILES

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version", type=int)
    parser.add_argument("key", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2] / "app"
    body = json.dumps(dict(target="emos-r6c", version=args.version,
                           files={name: (root / name).read_text() for name in FILES})).encode()
    signed = subprocess.check_output(["openssl", "dgst", "-sha256", "-sign", args.key], input=body)
    blob = json.dumps(dict(payload=base64.b64encode(body).decode(), signature=base64.b64encode(signed).decode()))
    if len(blob) > 1048576:
        parser.error("Package too large")
    with args.output.open("x") as dest:
        dest.write(blob)
