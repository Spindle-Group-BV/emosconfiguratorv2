"""Management API. Run standalone on the R6C, separate from legacy Pi admin routes."""
import subprocess
import threading
from fastapi import Request, Response
from starlette.concurrency import run_in_threadpool
import fcntl
import hmac
import json
import os
import platform
import re
import socket
import tempfile
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, StrictBool

from .r6c_stream import SNAPSHOT, PROFILES, age

DATA = Path("/var/lib/emos-control")
TOKEN = Path(os.getenv("CREDENTIALS_DIRECTORY", "/etc/emos")) / "admin-token"
router = APIRouter()


class Profile(BaseModel):
    enabled: StrictBool
    codec: Literal["h264", "h265", "mjpeg"]
    kbps: int = Field(ge=250, le=10000)
    fps: Literal[5, 10, 15, 20, 25, 30]
    decoder: Literal["jpegdec", "mppjpegdec"]
    resolution: Literal["source", "960x720", "640x480"] = "source"

    class Config:
        extra = "forbid"


class Settings(BaseModel):
    interface: str
    profiles: dict[str, Profile]

    class Config:
        extra = "forbid"


def interfaces():
    return sorted(name for _, name in socket.if_nameindex()
                  if name != "lo" and re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", name))


def authorize(header):
    try:
        secret = TOKEN.read_text().strip()
    except OSError:
        raise HTTPException(503, "Beheersleutel ontbreekt")
    if len(secret) < 32 or not hmac.compare_digest(header.encode(), ("Bearer " + secret).encode()):
        raise HTTPException(401, "Ongeldige beheersleutel")


def settings():
    path = DATA / "settings.json"
    if path.exists():
        return json.loads(path.read_text())
    return dict(interface=os.getenv("EMOS_CAMERA_IFACE", "eth0"),
                profiles=json.loads(PROFILES.read_text()), revision=0)


@router.get("/api/r6c/settings")
def read_settings():
    try:
        return {k: v for k, v in settings().items() if k != "epoch"}
    except (OSError, ValueError):
        raise HTTPException(503, "Geen leesbaar streamprofiel")


@router.put("/api/r6c/settings")
def save(body: Settings, revision: int, authorization: str = Header("")):
    authorize(authorization)
    return store(body, revision)


def store(body, revision, reset=False):
    if (not reset and body.interface not in interfaces()) or set(body.profiles) != set("1234"):
        raise HTTPException(422, "Kies een aanwezige interface en alle vier slots")
    with (DATA / "settings.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = settings()
        if current["revision"] != revision:
            raise HTTPException(409, "Deze configuratie is gewijzigd. Herlaad de pagina.")
        result = body.model_dump() if hasattr(body, "model_dump") else body.dict()
        result["revision"] = revision + 1
        result["epoch"] = revision + 1 if reset else current.get("epoch", 0)
        with tempfile.NamedTemporaryFile(dir=DATA, mode="w", delete=False) as out:
            json.dump(result, out)
            os.fchmod(out.fileno(), 0o644)
            out.flush()
            os.fsync(out.fileno())
        os.replace(out.name, DATA / "settings.json")
        (DATA / "scan.request").touch()
        result.pop("epoch")
        return result


@router.post("/api/r6c/scan", status_code=202)
def request_scan(authorization: str = Header("")):
    authorize(authorization)
    (DATA / "scan.request").touch()
    return {"requested": True}


@router.get("/api/r6c/slots")
def r6c_slots():
    try:
        return json.loads(SNAPSHOT.read_text())
    except FileNotFoundError:
        return {"scanned_at": None, "slots": [], "overflow": []}
    except (OSError, ValueError):
        raise HTTPException(503, "Camerastatus onleesbaar")


ADMIN = Path("/run/emos-admin")
preview_slots = threading.BoundedSemaphore(4)


@router.get("/api/r6c/preview/{slot}")
def preview(slot: int, authorization: str = Header("")):
    authorize(authorization)
    if slot not in range(1, 5):
        raise HTTPException(404, "Onbekend slot")
    if not preview_slots.acquire(False):
        raise HTTPException(429, "Te veel gelijktijdige beelden")
    try:
        result = subprocess.run([
            "/usr/bin/ffmpeg", "-nostdin", "-loglevel", "error", "-rtsp_transport", "tcp",
            "-i", f"rtsp://127.0.0.1:8554/slot{slot}", "-frames:v", "1",
            "-vf", "scale=640:-2", "-c:v", "mjpeg", "-threads", "1", "-f", "image2pipe", "pipe:1"
        ], capture_output=True, timeout=6, check=True)
        if not result.stdout.startswith(b"\xff\xd8"):
            raise ValueError()
        return Response(result.stdout, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except (ValueError, OSError, subprocess.SubprocessError):
        raise HTTPException(503, "Geen camerabeeld")
    finally:
        preview_slots.release()


@router.post("/api/r6c/reset")
def reset(revision: int, authorization: str = Header("")):
    authorize(authorization)
    defaults = Settings(interface=read_settings()["interface"], profiles=json.loads(PROFILES.read_text()))
    return store(defaults, revision, reset=True)


def admin(op, data):
    try:
        with socket.socket(socket.AF_UNIX) as channel:
            channel.settimeout(8)
            channel.connect(str(ADMIN / "control"))
            channel.sendall(json.dumps([op, data]).encode())
            channel.shutdown(socket.SHUT_WR)
            with channel.makefile("rb") as reader:
                result = json.loads(reader.read(4096))
    except (OSError, ValueError):
        raise HTTPException(503, "Beheerservice niet bereikbaar. Controleer de apparaatstatus.")
    if "error" in result:
        raise HTTPException(409, result["error"])
    return result


@router.post("/api/r6c/ports", status_code=202)
def network(data: dict, authorization: str = Header("")):
    authorize(authorization)
    return admin("ports", data)


@router.post("/api/r6c/confirm")
def confirm(data: dict, authorization: str = Header("")):
    authorize(authorization)
    return admin("confirm", data)


@router.post("/api/r6c/update", status_code=202)
async def update(request: Request, authorization: str = Header("")):
    authorize(authorization)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1048576:
            raise HTTPException(413, "Bestand te groot")
        raw.extend(chunk)
    try:
        data = json.loads(raw)
    except ValueError:
        raise HTTPException(422, "Ongeldig pakket")
    return await run_in_threadpool(admin, "update", data)


def system_info():
    result = dict(host=socket.gethostname(), kernel=platform.release(),
                  load=round(os.getloadavg()[0], 2), temperature=None, ram=None)
    try:
        mem = {s.split(":")[0]: int(s.split()[1]) for s in
               Path("/proc/meminfo").read_text().splitlines() if s.startswith(("MemTotal:", "MemAvailable:"))}
        result["ram"] = round(100 * (1 - mem["MemAvailable"] / mem["MemTotal"]))
    except (OSError, KeyError, ValueError, ZeroDivisionError):
        pass
    for path in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
        try:
            if re.search("soc|cpu", (path / "type").read_text(), re.I):
                result["temperature"] = round(int((path / "temp").read_text()) / 1000, 1)
                break
        except (OSError, ValueError):
            continue
    return result


@router.get("/api/r6c/status")
def r6c_status():
    snapshot = r6c_slots()
    stamp = snapshot["scanned_at"]
    fresh = bool(stamp and 0 <= age(stamp) <= 45)
    workers = {}
    for slot in range(1, 5):
        try:
            data = json.loads(Path(f"/run/emos-stream-{slot}/status.json").read_text())
            status = data["status"] if 0 <= time.time() - data["checked_at"] <= 25 else "stale"
        except (OSError, ValueError, KeyError, TypeError):
            status = "unknown"
        workers[slot] = status
    try:
        info = json.loads((ADMIN / "status.json").read_text())
    except (ValueError, OSError):
        info = {}
    return dict(snapshot, admin=bool(info), trial=info.get("trial"), ports=info.get("ports", {}),
                version=info.get("version"), managed=info.get("managed", False),
                remaining=max(0, int(info.get("expires", 0) - time.monotonic())), fresh=fresh, workers=workers, interfaces=interfaces(), system=system_info())


@router.get("/r6c", response_class=HTMLResponse)
def dashboard():
    return (Path(__file__).parent / "templates" / "r6c.html").read_text()


app = FastAPI(title="Spindle EMOS R6C")
app.include_router(router)
app.add_api_route("/", dashboard, response_class=HTMLResponse)
