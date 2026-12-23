"""Private temporary fixture for tests/r6c_ui.mjs. Never use a real box."""
import tempfile
from pathlib import Path
import uvicorn
from app import r6c_control as control

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        control.DATA = Path(d)
        control.TOKEN = control.DATA / "token"
        control.TOKEN.write_text("a" * 40)
        control.PROFILES = Path("firmware/r6c/streams.json")
        control.SNAPSHOT = control.DATA / "snapshot.json"
        control.interfaces = lambda: ["eth0"]
        uvicorn.run(control.app, host="127.0.0.1", port=18483)
