"""Local web application for AI Video Clipper.

Run with: python -m uvicorn app:app --host 127.0.0.1 --port 8765
The server intentionally binds to localhost by default; this app has no login.
"""
from __future__ import annotations

import atexit
import contextlib
import copy
import hashlib
import hmac
import importlib.util
import io
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import traceback
import urllib.request
import uuid
import gc
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import clipper

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
PREVIEW_DIR = OUTPUT_DIR / "source_previews"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
_PREVIEW_ANALYSIS_CACHE: dict[str, tuple[float, list[dict[str, Any]], str, str, dict[str, Any]]] = {}
_PREVIEW_ANALYSIS_LOCK = threading.RLock()
CONFIG_PATH = BASE_DIR / "config.json"
AUTH_PATH = BASE_DIR / ".clipforge_auth.json"
HISTORY_PATH = BASE_DIR / "history.json"
WEB_DIR = BASE_DIR / "web"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

_AUTH_LOCK = threading.RLock()
_LOGIN_FAILURES: dict[str, tuple[int, float]] = {}
_TRYCLOUDFLARE_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.IGNORECASE)
_LHR_RE = re.compile(r"https://[a-z0-9.-]+\.lhr\.life", re.IGNORECASE)


def _load_or_create_auth() -> dict[str, Any]:
    with _AUTH_LOCK:
        data: dict[str, Any] = {}
        if AUTH_PATH.exists():
            try:
                loaded = json.loads(AUTH_PATH.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, json.JSONDecodeError):
                data = {}
        changed = False
        env_pin = re.sub(r"\s+", "", str(os.environ.get("CLIPFORGE_PIN") or ""))
        if not str(data.get("pin") or "").strip():
            data["pin"] = env_pin if 4 <= len(env_pin) <= 16 else f"{secrets.randbelow(900000) + 100000}"
            changed = True
        elif env_pin and 4 <= len(env_pin) <= 16 and not AUTH_PATH.exists():
            data["pin"] = env_pin
            changed = True
        if not str(data.get("secret") or "").strip():
            data["secret"] = secrets.token_hex(32)
            changed = True
        if "require_pin_remotely" not in data:
            data["require_pin_remotely"] = True
            changed = True
        if changed:
            tmp = AUTH_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            tmp.replace(AUTH_PATH)
        return data


def _save_auth(updates: dict[str, Any]) -> dict[str, Any]:
    with _AUTH_LOCK:
        data = _load_or_create_auth()
        data.update(updates)
        tmp = AUTH_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(AUTH_PATH)
        return data


def _sign_session(secret: str, pin: str, expires_at: int) -> str:
    payload = f"{expires_at}:{hashlib.sha256(pin.encode('utf-8')).hexdigest()[:16]}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verify_session(token: str | None, auth: dict[str, Any]) -> bool:
    if not token or "." not in token:
        return False
    payload, sig = token.rsplit(".", 1)
    parts = payload.split(":", 1)
    if len(parts) != 2:
        return False
    try:
        expires_at = int(parts[0])
    except ValueError:
        return False
    if expires_at < int(time.time()):
        return False
    expected = _sign_session(str(auth["secret"]), str(auth["pin"]), expires_at)
    return hmac.compare_digest(token, expected)


def _is_local_direct_request(request: Request) -> bool:
    """Return True only when accessed directly from localhost without any proxy/tunnel headers."""
    client_ip = (request.client.host if request.client else "") or ""
    if client_ip not in {"127.0.0.1", "::1"}:
        return False
    for hdr in ("cf-connecting-ip", "cf-ray", "x-forwarded-for", "x-forwarded-host", "forwarded"):
        if request.headers.get(hdr):
            return False
    host_hdr = (request.headers.get("host") or "").split(":", 1)[0].strip("[]").lower()
    return host_hdr in {"127.0.0.1", "localhost", "::1"}


def _is_authorized(request: Request) -> bool:
    if _is_local_direct_request(request):
        return True
    auth = _load_or_create_auth()
    if not auth.get("require_pin_remotely", True):
        return True
    return _verify_session(request.cookies.get("clipforge_session"), auth)


def _get_lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.5)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return ""


def _find_cloudflared() -> str | None:
    candidates = [
        str(BASE_DIR / "tools" / "cloudflared.exe"),
        str(BASE_DIR / "tools" / "cloudflared"),
        r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
        r"C:\Program Files\cloudflared\cloudflared.exe",
    ]
    for cand in candidates:
        if os.path.isfile(cand) and os.path.getsize(cand) > 100_000:
            return cand
    found = shutil.which("cloudflared")
    return found


def _build_qr_svg(url: str) -> str:
    if not url:
        return ""
    try:
        import qrcode
        import qrcode.image.svg

        qr = qrcode.QRCode(border=2, box_size=8)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        svg = buf.getvalue().decode("utf-8", errors="replace")
        return re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", svg).strip()
    except Exception:
        return ""


def _hostname_resolves(url: str) -> bool:
    try:
        host = urlparse(url).hostname
        if not host:
            return False
        socket.getaddrinfo(host, 443)
        return True
    except OSError:
        return False


def _find_ssh() -> str | None:
    return shutil.which("ssh") or (r"C:\Windows\System32\OpenSSH\ssh.exe" if os.path.isfile(r"C:\Windows\System32\OpenSSH\ssh.exe") else None)


def _find_tailscale() -> str | None:
    for cand in (r"C:\Program Files\Tailscale\tailscale.exe", r"C:\Program Files (x86)\Tailscale\tailscale.exe"):
        if os.path.isfile(cand):
            return cand
    return shutil.which("tailscale")


_TS_CACHE: tuple[float, str] = (0.0, "")


def _detect_tailscale_funnel_url(ttl_seconds: float = 10.0) -> str:
    global _TS_CACHE
    now = time.monotonic()
    if (now - _TS_CACHE[0]) < ttl_seconds:
        return _TS_CACHE[1]
    exe = _find_tailscale()
    if not exe:
        _TS_CACHE = (now, "")
        return ""
    url = ""
    try:
        res = subprocess.run([exe, "funnel", "status", "--json"], capture_output=True, text=True, timeout=3)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            allow = data.get("AllowFunnel") or {}
            web = data.get("Web") or {}
            for host_port, enabled in allow.items():
                if not enabled:
                    continue
                handlers = (web.get(host_port) or {}).get("Handlers") or {}
                proxies_clipforge = any("8765" in str((h or {}).get("Proxy") or "") for h in handlers.values())
                if proxies_clipforge or not handlers:
                    host, _, port = str(host_port).partition(":")
                    url = f"https://{host}" if (not port or port == "443") else f"https://{host}:{port}"
                    break
    except Exception:
        url = ""
    _TS_CACHE = (now, url)
    return url


class TunnelManager:
    def __init__(self):
        self._lock = threading.RLock()
        self._proc: subprocess.Popen[str] | None = None
        self._status = "stopped"
        self._public_url = ""
        self._provider = ""
        self._error = ""
        self._started_at: float = 0.0
        self._generation = 0

    def status_dict(self) -> dict[str, Any]:
        with self._lock:
            ts_url = _detect_tailscale_funnel_url()
            if ts_url:
                lan_ip = _get_lan_ip()
                lan_url = f"http://{lan_ip}:8765" if lan_ip else ""
                return {
                    "cloudflared_installed": True,
                    "tunnel_status": "running",
                    "tunnel_provider": "tailscale-funnel",
                    "public_url": ts_url,
                    "lan_url": lan_url,
                    "tunnel_error": "",
                    "qr_svg": _build_qr_svg(ts_url),
                }
            has_cf = bool(_find_cloudflared())
            has_ssh = bool(_find_ssh())
            if self._proc and self._proc.poll() is not None:
                if self._status in {"starting", "running"}:
                    self._status = "stopped"
                    if not self._error:
                        self._error = f"Tunnel process exited (code {self._proc.returncode})."
                self._proc = None
            lan_ip = _get_lan_ip()
            lan_url = f"http://{lan_ip}:8765" if lan_ip else ""
            target_for_qr = self._public_url or lan_url
            return {
                "cloudflared_installed": has_cf or has_ssh,
                "tunnel_status": self._status if (has_cf or has_ssh) else "unavailable",
                "tunnel_provider": self._provider,
                "public_url": self._public_url,
                "lan_url": lan_url,
                "tunnel_error": self._error,
                "qr_svg": _build_qr_svg(target_for_qr),
            }

    def start(self, restart: bool = False) -> dict[str, Any]:
        with self._lock:
            ts_url = _detect_tailscale_funnel_url(ttl_seconds=0.0)
            if ts_url:
                self.stop()
                self._status = "running"
                self._provider = "tailscale-funnel"
                self._public_url = ts_url
                self._error = ""
                print(f"[ClipForge Phone] Permanent Tailscale Funnel URL: {ts_url}")
                return self.status_dict()
            exe = _find_cloudflared()
            ssh_exe = _find_ssh()
            if not exe and not ssh_exe:
                self._status = "unavailable"
                self._error = "Neither cloudflared.exe nor ssh.exe was found."
                return self.status_dict()
            if self._proc and self._proc.poll() is None:
                if not restart:
                    return self.status_dict()
                self.stop()

            self._generation += 1
            gen = self._generation
            self._public_url = ""
            self._error = ""
            self._status = "starting"
            self._started_at = time.time()
            threading.Thread(target=self._run_with_fallback, args=(gen,), daemon=True).start()
            return self.status_dict()

    def _run_with_fallback(self, gen: int) -> None:
        exe = _find_cloudflared()
        ssh_exe = _find_ssh()
        if exe:
            ok = self._launch_and_verify(
                gen,
                "cloudflare",
                [exe, "tunnel", "--url", "http://127.0.0.1:8765", "--no-autoupdate", "--protocol", "http2"],
                _TRYCLOUDFLARE_RE,
                require_registered=True,
                verify_dns_seconds=10.0,
            )
            if ok:
                return
        with self._lock:
            if gen != self._generation or self._status == "stopped":
                return
        if ssh_exe:
            print("[ClipForge Phone] Cloudflare quick-tunnel DNS unavailable — switching to localhost.run HTTPS tunnel...")
            self._launch_and_verify(
                gen,
                "localhost.run",
                [
                    ssh_exe, "-T",
                    "-o", "StrictHostKeyChecking=no",
                    "-o", "BatchMode=yes",
                    "-o", "ExitOnForwardFailure=yes",
                    "-o", "ServerAliveInterval=30",
                    "-o", "ServerAliveCountMax=3",
                    "-R", "80:127.0.0.1:8765",
                    "nokey@localhost.run",
                ],
                _LHR_RE,
                require_registered=False,
                verify_dns_seconds=12.0,
            )

    def _launch_and_verify(
        self,
        gen: int,
        provider: str,
        cmd: list[str],
        url_regex: re.Pattern[str],
        require_registered: bool,
        verify_dns_seconds: float,
    ) -> bool:
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except OSError as exc:
            with self._lock:
                if gen == self._generation:
                    self._error = str(exc)
            return False

        with self._lock:
            if gen != self._generation:
                proc.terminate()
                return False
            self._proc = proc
            self._provider = provider
            self._public_url = ""

        found_url: list[str] = []
        registered_ev = threading.Event()
        if not require_registered:
            registered_ev.set()

        def reader():
            if not proc.stdout:
                return
            try:
                for raw in proc.stdout:
                    text = raw.strip()
                    if not text:
                        continue
                    m = url_regex.search(text)
                    if m:
                        new_url = m.group(0)
                        if not found_url:
                            found_url.append(new_url)
                        else:
                            with self._lock:
                                if gen == self._generation and self._proc is proc and self._status == "running" and new_url != self._public_url:
                                    self._public_url = new_url
                                    print(f"\n[ClipForge Phone] Tunnel rotated URL ({provider}): {new_url}")
                    if require_registered and "Registered tunnel connection" in text:
                        registered_ev.set()
            except Exception:
                pass

        threading.Thread(target=reader, daemon=True).start()

        deadline = time.time() + 18.0
        while time.time() < deadline:
            with self._lock:
                if gen != self._generation or self._proc is not proc:
                    return False
            if proc.poll() is not None:
                return False
            if found_url and registered_ev.is_set():
                break
            time.sleep(0.35)

        if not found_url or not registered_ev.is_set():
            self._terminate_proc(proc)
            return False

        candidate_url = found_url[0]
        dns_deadline = time.time() + verify_dns_seconds
        resolved = False
        while time.time() < dns_deadline:
            with self._lock:
                if gen != self._generation or self._proc is not proc:
                    return False
            if _hostname_resolves(candidate_url):
                resolved = True
                break
            time.sleep(1.5)

        if not resolved:
            self._terminate_proc(proc)
            return False

        with self._lock:
            if gen != self._generation or self._proc is not proc:
                return False
            self._public_url = candidate_url
            self._status = "running"
            self._error = ""
            auth = _load_or_create_auth()
            print(f"\n[ClipForge Phone] Free Public URL ({provider}): {self._public_url}")
            print(f"[ClipForge Phone] Access PIN: {auth['pin']}\n")
        threading.Thread(target=self._watchdog, args=(gen, proc), daemon=True).start()
        return True

    def _watchdog(self, gen: int, proc: subprocess.Popen[str]) -> None:
        """Verify the public URL stays reachable and auto-reconnect if a free tunnel drops."""
        consecutive_failures = 0
        while True:
            time.sleep(25)
            with self._lock:
                if gen != self._generation or self._proc is not proc or self._status != "running":
                    return
                url = self._public_url
            if proc.poll() is not None:
                print("[ClipForge Phone] Tunnel process exited — auto-reconnecting...")
                self.start(restart=True)
                return
            healthy = False
            if url:
                try:
                    with urllib.request.urlopen(f"{url}/api/health", timeout=7) as resp:
                        if resp.status == 200 and '"ok":true' in resp.read(256).decode("utf-8", errors="ignore").replace(" ", ""):
                            healthy = True
                except Exception:
                    healthy = False
            if healthy:
                consecutive_failures = 0
            else:
                consecutive_failures += 1
                if consecutive_failures >= 2:
                    print(f"[ClipForge Phone] Public tunnel ({url}) stopped responding — auto-reconnecting...")
                    self.start(restart=True)
                    return

    def _terminate_proc(self, proc: subprocess.Popen[str] | None) -> None:
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._generation += 1
            proc = self._proc
            self._proc = None
            self._status = "stopped"
            self._public_url = ""
            self._provider = ""
        self._terminate_proc(proc)
        return self.status_dict()


tunnel_manager = TunnelManager()
atexit.register(tunnel_manager.stop)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    auth = _load_or_create_auth()
    cfg = read_config()
    is_cloud = bool(os.environ.get("RENDER") or os.environ.get("CLIPFORGE_CLOUD"))
    if not is_cloud and cfg.get("phone_tunnel_autostart", True) and (_find_cloudflared() or _find_ssh()):
        tunnel_manager.start()
        print(f"[ClipForge Phone] PIN lock active for remote connections (PIN: {auth['pin']})")
    yield
    tunnel_manager.stop()


app = FastAPI(
    title="ClipForge AI",
    description="Local AI-assisted video clipping and short-form video rendering.",
    version="2.3.0",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def remote_pin_middleware(request: Request, call_next):
    path = request.url.path
    public_paths = {
        "/",
        "/favicon.ico",
        "/manifest.webmanifest",
        "/api/health",
        "/api/auth/status",
        "/api/auth/login",
        "/api/auth/logout",
    }
    if path in public_paths or path.startswith("/static/"):
        return await call_next(request)
    if not _is_authorized(request):
        return JSONResponse(status_code=401, content={"detail": "Phone access PIN required."})
    return await call_next(request)


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


def _default_config() -> dict[str, Any]:
    return {
        "url": "",
        "urls": [],
        "creator": "auto",
        "num_clips": 2,
        "clip_duration_seconds": 35,
        "layout_template": "auto",
        "layout_settings": {
            "crop_top_pct": 0,
            "crop_bottom_pct": 0,
            "crop_left_pct": 0,
            "crop_right_pct": 0,
            "focus_x": 50,
            "focus_y": 50,
            "top_region": {"x": 0.28, "y": 0.02, "w": 0.44, "h": 0.45},
            "bottom_region": {"x": 0.22, "y": 0.05, "w": 0.56, "h": 0.90},
            "split_ratio_pct": 50,
        },
        "platforms": {
            "youtube_shorts": True,
            "youtube_shorts_fullblur": False,
            "instagram_reels": False,
            "tiktok": False,
            "youtube_widescreen": False,
        },
        "audio_language": "hi",
        "captions": {
            "enabled": True,
            "position": "between_split",
            "font_size": 56,
            "language": "auto",
            "model": "small",
            "device": "cpu",
            "compute_type": "int8",
            "beam_size": 1,
            "word_level": True,
            "words_per_line": 3,
            "export_srt": True,
            "auto_emojis": False,
        },
        "silence_removal": {
            "enabled": False,
            "threshold_db": -32,
            "min_duration": 0.8,
        },
        "progress_bar": {"enabled": True, "height_pixels": 12},
        "styling": {"header_title": "", "sub_header": ""},
        "watermark": {
            "enabled": False,
            "youtube_channel": "",
            "instagram_id": "",
            "position": "bottom_right",
            "appear_at_second": 2,
            "disappear_at_second": -3,
            "font_size": 28,
            "opacity": 0.85,
        },
        "thumbnail": {"enabled": True, "at_second": 5},
        "color_grading": {"enabled": False, "preset": "vibrant"},
        "zoom_effect": {"enabled": False, "intensity": 1.05},
        "subscribe_outro": {
            "enabled": False,
            "duration_seconds": 2,
            "text": "SUBSCRIBE FOR MORE!",
            "color": "#FF1744",
        },
        "background_music": {
            "enabled": False,
            "file": "music/background.mp3",
            "volume": 0.15,
        },
        "audio_normalize": {"enabled": True},
        "studio_voice": {"enabled": True},
        "audio_sync": {"enabled": False, "offset_ms": 0},
        "speed_ramp": {
            "enabled": False,
            "slow_factor": 0.75,
            "slow_duration_seconds": 3,
        },
        "preview_gif": {"enabled": True, "duration_seconds": 4, "fps": 12},
        "video_outro": {"enabled": True, "duration_seconds": 5.4},
        "branding": {
            "enabled": True,
            "logo_path": "assets/logo.png",
        },
        "smart_hook": {
            "enabled": True,
            "text": "🔥 WAIT FOR THIS...",
            "duration_seconds": 2.5,
        },
        "youtube_auth": {
            "mode": "none",
            "cookies_file": "cookies.txt",
            "browser": "firefox",
        },
        "clip_history": {"enabled": True},
        "phone_tunnel_autostart": True,
    }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def read_config() -> dict[str, Any]:
    config = _default_config()
    if CONFIG_PATH.exists():
        try:
            stored = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                config = _deep_merge(config, stored)
        except (OSError, json.JSONDecodeError):
            pass
    return config


def write_config(config: dict[str, Any]) -> None:
    current = read_config()
    merged = _deep_merge(current, config)
    temp_path = CONFIG_PATH.with_suffix(".json.tmp")
    temp_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    temp_path.replace(CONFIG_PATH)


def _valid_video_source(url_or_path: str) -> bool:
    src = (url_or_path or "").strip()
    if not src:
        return False
    if os.path.isfile(src) and Path(src).suffix.lower() in {".mp4", ".mkv", ".mov", ".avi", ".webm", ".ts"}:
        return True
    try:
        parsed = urlparse(src)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"}:
            return False
        return host == "youtu.be" or host.endswith(".youtube.com") or host == "youtube.com"
    except ValueError:
        return False

# Backward compatibility alias
_valid_youtube_url = _valid_video_source


def _file_kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".mp4":
        return "video"
    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        return "image"
    if suffix == ".gif":
        return "gif"
    if suffix in {".txt", ".srt", ".ass", ".vtt"}:
        return "text"
    return "file"


def list_outputs() -> list[dict[str, Any]]:
    files = []
    excluded_prefixes = ("temp_", "captions_")
    for path in OUTPUT_DIR.iterdir():
        if not path.is_file() or path.name.startswith(excluded_prefixes):
            continue
        if path.suffix.lower() not in {".mp4", ".jpg", ".jpeg", ".png", ".gif", ".txt", ".srt"}:
            continue
        stat = path.stat()
        item = {
            "name": path.name,
            "kind": _file_kind(path),
            "size": stat.st_size,
            "size_label": _format_size(stat.st_size),
            "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            "url": f"/outputs/{path.name}",
        }
        if item["kind"] == "video":
            meta_name = path.stem + "_metadata.txt"
            meta_path = path.with_name(meta_name)
            if not meta_path.exists():
                stem_base = re.sub(r'_(YouTube_Shorts|Shorts_Full_Blur|Instagram_Reels|TikTok|Wide_16x9)$', '', path.stem)
                meta_path = path.with_name(f"{stem_base}_metadata.txt")
            if meta_path.exists():
                try:
                    content = meta_path.read_text(encoding="utf-8", errors="replace")
                    lines = [ln.strip() for ln in content.splitlines()]
                    title_val = ""
                    tags_val = ""
                    for i, ln in enumerate(lines):
                        if "TITLE / CAPTION:" in ln and i + 1 < len(lines):
                            title_val = lines[i+1]
                        elif "HASHTAGS:" in ln and i + 1 < len(lines):
                            tags_val = lines[i+1]
                    if title_val or tags_val:
                        item["meta"] = {
                            "title": title_val,
                            "hashtags": tags_val,
                            "score": "95/100 🔥",
                            "copy_text": f"{title_val}\n\n{tags_val}".strip()
                        }
                except Exception:
                    pass
        files.append(item)
    return sorted(files, key=lambda item: item["modified"], reverse=True)


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


class _BinaryLogStream:
    def __init__(self, text_stream: "JobLogStream"):
        self._text_stream = text_stream

    def write(self, data: bytes | str) -> int:
        if isinstance(data, bytes):
            text = data.decode("utf-8", errors="replace")
        else:
            text = str(data)
        return self._text_stream.write(text)

    def flush(self) -> None:
        self._text_stream.flush()


class JobLogStream(io.TextIOBase):
    encoding = "utf-8"

    def __init__(self, store: "JobStore", job_id: str):
        self.store = store
        self.job_id = job_id
        self._line_buffer = ""
        self.buffer = _BinaryLogStream(self)

    def write(self, text: str | bytes) -> int:
        if not text:
            return 0
        if isinstance(text, bytes):
            text = text.decode("utf-8", errors="replace")
        self._line_buffer += text
        while "\n" in self._line_buffer:
            line, self._line_buffer = self._line_buffer.split("\n", 1)
            self.store.add_log(self.job_id, line.rstrip())
        return len(text)

    def flush(self) -> None:
        if self._line_buffer.strip():
            self.store.add_log(self.job_id, self._line_buffer.rstrip())
            self._line_buffer = ""


class JobStore:
    def __init__(self):
        self.lock = threading.RLock()
        self.jobs: dict[str, dict[str, Any]] = {}
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clipforge")

    def create(self, urls: list[str], config: dict[str, Any]) -> dict[str, Any]:
        seen = set()
        deduped_urls = []
        for u in urls:
            u_clean = (u or "").strip()
            if u_clean and u_clean not in seen:
                seen.add(u_clean)
                deduped_urls.append(u_clean)
        urls = deduped_urls or urls

        job_id = uuid.uuid4().hex[:12]
        job = {
            "id": job_id,
            "status": "queued",
            "progress": 0,
            "stage": "Waiting in queue",
            "urls": urls,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "started_at": None,
            "finished_at": None,
            "logs": ["Job added to processing queue."],
            "outputs": [],
            "error": None,
        }
        with self.lock:
            self.jobs[job_id] = job
        self.executor.submit(self._run, job_id, urls, config)
        return self.public(job_id)

    def cancel_job(self, job_id: str) -> bool:
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return False
            if job["status"] in ("queued", "running"):
                job["status"] = "cancelled"
                job["stage"] = "Cancelled by user"
                job["finished_at"] = datetime.now(timezone.utc).isoformat()
                job["logs"].append("Job cancelled by user.")
                return True
            return False

    def clear_queue(self) -> int:
        count = 0
        with self.lock:
            for job in self.jobs.values():
                if job["status"] == "queued":
                    job["status"] = "cancelled"
                    job["stage"] = "Cancelled (Queue cleared)"
                    job["finished_at"] = datetime.now(timezone.utc).isoformat()
                    job["logs"].append("Queue cleared by user.")
                    count += 1
        return count

    def get_active(self) -> dict[str, Any] | None:
        with self.lock:
            for job in self.jobs.values():
                if job["status"] == "running":
                    return copy.deepcopy(job)
            for job in self.jobs.values():
                if job["status"] == "queued":
                    return copy.deepcopy(job)
            if self.jobs:
                sorted_jobs = sorted(self.jobs.values(), key=lambda x: x["created_at"], reverse=True)
                return copy.deepcopy(sorted_jobs[0])
            return None

    def public(self, job_id: str) -> dict[str, Any]:
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                raise KeyError(job_id)
            return copy.deepcopy(job)

    def add_log(self, job_id: str, message: str) -> None:
        if not message.strip():
            return
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return
            job["logs"].append(message[:1200])
            job["logs"] = job["logs"][-350:]
            low = message.lower()
            if "analyzing video" in low:
                job["stage"] = "Analyzing source video"
                job["progress"] = max(job["progress"], 8)
            elif "title:" in low:
                job["stage"] = "Reading source details"
                job["progress"] = max(job["progress"], 14)
            elif "selected top" in low or "manual timestamp selected" in low:
                job["stage"] = "Highlights selected"
                job["progress"] = max(job["progress"], 22)
            elif "downloading section" in low:
                job["stage"] = "Downloading selected moment"
                job["progress"] = max(job["progress"], 30)
            elif "processing moment" in low:
                job["stage"] = "Preparing clip"
                job["progress"] = max(job["progress"], 38)
            elif "rendering" in low:
                job["stage"] = "Rendering platform version"
                job["progress"] = min(94, max(job["progress"], job["progress"] + 6))
            elif "caption language" in low or "captions written" in low:
                job["stage"] = "Transcribing and timing captions"
                job["progress"] = max(job["progress"], 52)
            elif "all done" in low:
                job["stage"] = "Finishing outputs"
                job["progress"] = max(job["progress"], 97)

    def _run(self, job_id: str, urls: list[str], config: dict[str, Any]) -> None:
        with self.lock:
            job = self.jobs.get(job_id)
            if not job or job.get("status") == "cancelled":
                return
            job["status"] = "running"
            job["started_at"] = datetime.now(timezone.utc).isoformat()
            job["stage"] = "Starting pipeline"
            job["progress"] = 3

        all_outputs: list[str] = []
        stream = JobLogStream(self, job_id)
        try:
            config = copy.deepcopy(config)
            config.setdefault("naming", {})["job_id"] = job_id[:6]
            # Only one worker is used, so the existing print-based renderer can
            # stream progress to this job without cross-job log contamination.
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                for index, url in enumerate(urls, 1):
                    self.add_log(job_id, f"\n--- Source {index}/{len(urls)} ---")
                    result = clipper.process_url(url, config)
                    all_outputs.extend(str(Path(item).resolve()) for item in result)
            stream.flush()
            with self.lock:
                job = self.jobs[job_id]
                job["status"] = "completed"
                job["progress"] = 100
                job["stage"] = "Completed"
                job["finished_at"] = datetime.now(timezone.utc).isoformat()
                output_names = {Path(item).name for item in all_outputs if Path(item).exists()}
                job["outputs"] = [item for item in list_outputs() if item["name"] in output_names]
                job["logs"].append(f"Finished successfully. {len(job['outputs'])} output file(s) created.")
        except Exception as exc:
            stream.flush()
            with self.lock:
                job = self.jobs[job_id]
                job["status"] = "failed"
                job["stage"] = "Needs attention"
                job["finished_at"] = datetime.now(timezone.utc).isoformat()
                job["error"] = str(exc)
                job["logs"].append(f"ERROR: {exc}")
                job["logs"].extend(traceback.format_exc().splitlines()[-10:])


jobs = JobStore()


class CreateJobRequest(BaseModel):
    url: str | None = None
    urls: list[str] = Field(default_factory=list)
    settings: dict[str, Any] = Field(default_factory=dict)


class ConfigRequest(BaseModel):
    config: dict[str, Any]


class SourcePreviewRequest(BaseModel):
    url: str
    sample_index: int = 0


class CookiesUploadRequest(BaseModel):
    content: str


class PinLoginRequest(BaseModel):
    pin: str


class PinUpdateRequest(BaseModel):
    pin: str | None = None
    regenerate: bool = False


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    page = WEB_DIR / "index.html"
    if not page.exists():
        raise HTTPException(status_code=404, detail="Frontend is missing.")
    html = page.read_text(encoding="utf-8")
    if not _is_authorized(request):
        html = html.replace('</head>', '<style id="auth-boot-hide">.app-shell{display:none!important}</style></head>', 1)
        html = html.replace('class="auth-gate hidden" id="auth-gate"', 'class="auth-gate" id="auth-gate"', 1)
    return html


@app.get("/manifest.webmanifest")
def manifest():
    data = {
        "name": "ClipForge AI",
        "short_name": "ClipForge",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0d1119",
        "theme_color": "#0c1018",
        "icons": [
            {
                "src": "/static/icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any maskable",
            }
        ],
    }
    return JSONResponse(data, media_type="application/manifest+json")


@app.get("/api/health")
def health():
    return {"ok": True, "app": "ClipForge AI", "version": app.version}


@app.get("/api/auth/status")
def auth_status(request: Request):
    local = _is_local_direct_request(request)
    auth = _load_or_create_auth()
    return {
        "authenticated": _is_authorized(request),
        "local": local,
        "pin_required": bool(auth.get("require_pin_remotely", True)),
    }


@app.post("/api/auth/login")
def auth_login(payload: PinLoginRequest, request: Request):
    client_key = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")
    now = time.time()
    with _AUTH_LOCK:
        fails, blocked_until = _LOGIN_FAILURES.get(client_key, (0, 0.0))
        if blocked_until > now:
            wait_s = int(blocked_until - now) + 1
            raise HTTPException(status_code=429, detail=f"Too many wrong PIN attempts. Wait {wait_s}s.")
        auth = _load_or_create_auth()
        entered = (payload.pin or "").strip()
        if not entered or not hmac.compare_digest(entered, str(auth["pin"])):
            fails += 1
            lock_until = (now + 20.0) if fails >= 5 else 0.0
            _LOGIN_FAILURES[client_key] = (0 if fails >= 5 else fails, lock_until)
            raise HTTPException(status_code=401, detail="Wrong PIN. Check the PIN shown on your PC ClipForge screen.")
        _LOGIN_FAILURES.pop(client_key, None)

    expires_at = int(now) + 30 * 86400
    token = _sign_session(str(auth["secret"]), str(auth["pin"]), expires_at)
    response = JSONResponse({"ok": True})
    is_https = (
        request.url.scheme == "https"
        or (request.headers.get("x-forwarded-proto") or "").lower() == "https"
    )
    response.set_cookie(
        key="clipforge_session",
        value=token,
        max_age=30 * 86400,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )
    return response


@app.post("/api/auth/logout")
def auth_logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie("clipforge_session", path="/")
    return response


@app.post("/api/auth/pin")
def auth_update_pin(payload: PinUpdateRequest):
    if payload.regenerate:
        new_pin = f"{secrets.randbelow(900000) + 100000}"
    else:
        new_pin = re.sub(r"\s+", "", str(payload.pin or ""))
        if not 4 <= len(new_pin) <= 16:
            raise HTTPException(status_code=422, detail="PIN must be 4 to 16 characters.")
    _save_auth({"pin": new_pin})
    return {"ok": True, "pin": new_pin}


@app.get("/api/phone-access")
def get_phone_access(request: Request):
    info = tunnel_manager.status_dict()
    auth = _load_or_create_auth()
    info["pin"] = str(auth["pin"])
    info["local"] = _is_local_direct_request(request)
    info["autostart"] = bool(read_config().get("phone_tunnel_autostart", True))
    return info


@app.post("/api/phone-access/start")
def start_phone_tunnel():
    info = tunnel_manager.start(restart=True)
    # Give cloudflared up to ~4s to print its quick-tunnel URL immediately
    deadline = time.time() + 4.5
    while time.time() < deadline:
        info = tunnel_manager.status_dict()
        if info.get("public_url") or info.get("tunnel_status") in {"stopped", "unavailable"}:
            break
        time.sleep(0.35)
    auth = _load_or_create_auth()
    info["pin"] = str(auth["pin"])
    return info


@app.post("/api/phone-access/stop")
def stop_phone_tunnel():
    info = tunnel_manager.stop()
    auth = _load_or_create_auth()
    info["pin"] = str(auth["pin"])
    return info


@app.get("/api/system")
def system_status():
    def command_version(command: list[str]) -> dict[str, Any]:
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=8)
            first_line = (result.stdout or result.stderr or "").splitlines()
            return {"available": result.returncode == 0, "version": first_line[0][:160] if first_line else "Available"}
        except Exception as exc:
            return {"available": False, "version": str(exc)[:160]}

    ffmpeg = command_version([clipper.FFMPEG, "-version"])
    ffprobe = command_version([clipper.FFPROBE, "-version"])
    ytdlp_available = importlib.util.find_spec("yt_dlp") is not None or clipper.YTDLP_COMMAND[0] != os.sys.executable
    whisper_available = importlib.util.find_spec("faster_whisper") is not None
    romanization_available = importlib.util.find_spec("indic_transliteration") is not None
    return {
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "yt_dlp": {"available": ytdlp_available, "version": "Python package or executable" if ytdlp_available else "Not installed"},
        "whisper": {"available": whisper_available, "version": "faster-whisper" if whisper_available else "Not installed"},
        "indic_transliteration": {"available": romanization_available, "version": "indic-transliteration" if romanization_available else "Not installed"},
        "output_directory": str(OUTPUT_DIR),
    }


@app.get("/api/config")
def get_config():
    cfg = read_config()
    cookies_path = BASE_DIR / "cookies.txt"
    cfg.setdefault("youtube_auth", {})["cookies_file_exists"] = cookies_path.is_file() and cookies_path.stat().st_size > 0
    return cfg


@app.put("/api/config")
def save_config(request: ConfigRequest):
    write_config(request.config)
    with _PREVIEW_ANALYSIS_LOCK:
        _PREVIEW_ANALYSIS_CACHE.clear()
    return {"saved": True, "config": get_config()}


@app.post("/api/youtube-cookies")
def upload_youtube_cookies(request: CookiesUploadRequest):
    content = (request.content or "").strip()
    if not content or ("youtube.com" not in content and "google.com" not in content and "# Netscape HTTP Cookie File" not in content):
        raise HTTPException(status_code=422, detail="Please upload a valid Netscape cookies.txt file exported from your signed-in YouTube browser session.")
    cookies_path = BASE_DIR / "cookies.txt"
    cookies_path.write_text(content + "\n", encoding="utf-8")
    write_config({"youtube_auth": {"mode": "cookies_file", "cookies_file": "cookies.txt"}})
    with _PREVIEW_ANALYSIS_LOCK:
        _PREVIEW_ANALYSIS_CACHE.clear()
    return {"saved": True, "cookies_file_exists": True, "config": get_config()}


@app.delete("/api/youtube-cookies")
def clear_youtube_cookies():
    cookies_path = BASE_DIR / "cookies.txt"
    if cookies_path.exists():
        cookies_path.unlink()
    write_config({"youtube_auth": {"mode": "none"}})
    with _PREVIEW_ANALYSIS_LOCK:
        _PREVIEW_ANALYSIS_CACHE.clear()
    return {"deleted": True, "cookies_file_exists": False, "config": get_config()}


@app.post("/api/source-preview")
def create_source_preview(request: SourcePreviewRequest):
    # Keep the dedicated preview cache small; previews can be regenerated from the URL.
    cutoff = time.time() - 24 * 60 * 60
    for old_preview in PREVIEW_DIR.glob("source_preview_*.mp4"):
        try:
            if old_preview.stat().st_mtime < cutoff:
                old_preview.unlink()
        except OSError:
            pass
    url = (request.url or "").strip()
    if not _valid_youtube_url(url):
        raise HTTPException(status_code=422, detail="Paste a valid public YouTube URL to build a source preview.")

    # Reuse highlight analysis while the user cycles through alternate 10-second samples.
    config = read_config()
    now = time.monotonic()
    with _PREVIEW_ANALYSIS_LOCK:
        cached = _PREVIEW_ANALYSIS_CACHE.get(url)
        if not cached or (now - cached[0]) > 1800:
            try:
                moments, title, uploader, info = clipper.find_top_viral_moments(
                    url, num_clips=3, clip_duration=35, return_info=True, config=config
                )
            except Exception as exc:
                msg = str(exc)
                low = msg.lower()
                if "not a bot" in low:
                    msg = (
                        f"{msg} — YouTube blocked this cloud server IP with a bot check. "
                        "Open Studio Settings → YouTube Sign-In and upload a cookies.txt exported from your browser "
                        "(Browser mode does not work on cloud servers), or run ClipForge on your home PC."
                    )
                elif "confirm your age" in low or "sign in" in low:
                    msg = f"{msg} — This video is age-restricted by YouTube. Open Studio Settings → YouTube Sign-In (Cookies) to upload your cookies.txt or choose a signed-in browser, or use a public non-age-restricted video / local file."
                raise HTTPException(status_code=502, detail=f"Could not analyse this YouTube video: {msg}") from exc
            cached = (now, moments, title, uploader, info)
            _PREVIEW_ANALYSIS_CACHE[url] = cached

    _, moments, title, uploader, info = cached
    if not moments:
        raise HTTPException(status_code=502, detail="No usable preview moments could be found in this video.")
    sample_index = int(request.sample_index or 0) % len(moments)
    selected = moments[sample_index]
    duration = float((info or {}).get("duration") or 0)
    preview_name = f"source_preview_{uuid.uuid4().hex[:14]}.mp4"
    preview_path = PREVIEW_DIR / preview_name
    try:
        preview = clipper.create_source_preview(
            url=url,
            moment_seconds=selected.get("seconds", 0),
            video_duration=duration,
            output_path=str(preview_path),
            preview_seconds=10,
            config=config,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not download the 10-second source preview: {exc}") from exc

    return {
        "ok": True,
        "title": title,
        "uploader": uploader,
        "preview_url": f"/source-previews/{preview_name}",
        "start_seconds": preview["start_seconds"],
        "end_seconds": preview["end_seconds"],
        "duration_seconds": preview["duration_seconds"],
        "highlight_timestamp": selected.get("timestamp", ""),
        "highlight_note": selected.get("note", "Detected highlight"),
        "sample_index": sample_index,
        "sample_count": len(moments),
    }


class FaceDetectRequest(BaseModel):
    preview_url: str = ""


@app.get("/source-previews/{filename}")
def source_preview_file(filename: str):
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.startswith("source_preview_") or not safe_name.endswith(".mp4"):
        raise HTTPException(status_code=404, detail="Preview file not found.")
    candidate = (PREVIEW_DIR / safe_name).resolve()
    if candidate.parent != PREVIEW_DIR.resolve() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Preview file not found.")
    return FileResponse(candidate, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@app.post("/api/auto-face-detect")
def auto_face_detect(request: FaceDetectRequest):
    purl = (request.preview_url or "").strip()
    media_path = ""
    if purl.startswith("/source-previews/"):
        filename = Path(purl.split("?")[0]).name
        cand = (PREVIEW_DIR / filename).resolve()
        if cand.is_file():
            media_path = str(cand)
    if not media_path:
        previews = sorted(PREVIEW_DIR.glob("source_preview_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        if previews:
            media_path = str(previews[0])
    if not media_path:
        raise HTTPException(status_code=400, detail="No source preview available for face detection.")

    crop = clipper.detect_face_crop_region(media_path)
    return {"ok": True, "top_region": crop, "detected": crop.get("detected", False)}


@app.post("/api/jobs", status_code=202)
def create_job(request: CreateJobRequest):
    urls = [item.strip() for item in request.urls if item and item.strip()]
    if request.url and request.url.strip():
        urls.insert(0, request.url.strip())
    # Preserve order but remove duplicates.
    urls = list(dict.fromkeys(urls))
    if not urls:
        raise HTTPException(status_code=422, detail="Paste at least one YouTube URL or local video file path.")
    if len(urls) > 20:
        raise HTTPException(status_code=422, detail="A batch can contain up to 20 URLs.")
    invalid = [url for url in urls if not _valid_video_source(url)]
    if invalid:
        raise HTTPException(status_code=422, detail=f"Source must be a YouTube URL or a valid local video file (.mp4, .mkv, etc.): {invalid[0]}")

    base_config = read_config()
    config = _deep_merge(base_config, request.settings)
    config["url"] = urls[0]
    config["urls"] = urls[1:]
    try:
        num_clips = int(config.get("num_clips", 1))
        duration = int(config.get("clip_duration_seconds", 30))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Clip count and duration must be whole numbers.")
    if not 1 <= num_clips <= 500:
        raise HTTPException(status_code=422, detail="Choose between 1 and 500 clips per source.")
    if not 5 <= duration <= 600:
        raise HTTPException(status_code=422, detail="Clip duration must be between 5 and 600 seconds.")

    if not any(bool(value) for value in config.get("platforms", {}).values()):
        raise HTTPException(status_code=422, detail="Enable at least one export format.")
    job = jobs.create(urls, config)
    return job


@app.get("/api/jobs/active")
def get_active_job():
    active = jobs.get_active()
    return active or {"status": "none"}


@app.delete("/api/jobs/queue")
def clear_jobs_queue():
    cleared = jobs.clear_queue()
    return {"cleared": cleared}


@app.get("/api/jobs")
def list_jobs():
    with jobs.lock:
        return sorted((copy.deepcopy(item) for item in jobs.jobs.values()), key=lambda item: item["created_at"], reverse=True)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    try:
        return jobs.public(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found.")


@app.delete("/api/jobs/{job_id}")
def delete_or_cancel_job(job_id: str):
    cancelled = jobs.cancel_job(job_id)
    return {"cancelled": cancelled}


@app.get("/api/outputs/download-zip")
def download_all_zip():
    files_to_zip = [p for p in OUTPUT_DIR.iterdir() if p.is_file() and p.name != ".gitkeep" and not p.name.startswith("temp_")]
    if not files_to_zip:
        raise HTTPException(status_code=404, detail="No output files available to download.")

    zip_path = OUTPUT_DIR / "clipforge_all_clips.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files_to_zip:
            if f.name != "clipforge_all_clips.zip":
                zf.write(f, arcname=f.name)

    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename="clipforge_all_clips.zip",
        headers={"Cache-Control": "no-store"}
    )


@app.get("/api/outputs")
def outputs():
    return list_outputs()


def safe_remove_file(path: Path) -> bool:
    """Safely delete a file on Windows even if locked or marked read-only."""
    if not path.exists():
        return True

    # 1. Normal unlink with read-only flag removal
    try:
        os.chmod(path, 0o777)
        path.unlink()
        return True
    except OSError:
        pass

    # 2. Release Python GC handles and retry
    gc.collect()
    time.sleep(0.05)
    try:
        os.chmod(path, 0o777)
        path.unlink()
        return True
    except OSError:
        pass

    # 3. Windows force delete via cmd /c del /f /q
    try:
        subprocess.run(["cmd", "/c", "del", "/f", "/q", str(path.resolve())], capture_output=True, timeout=5)
        if not path.exists():
            return True
    except Exception:
        pass

    # 4. If still held by a browser media stream, rename to temporary trash
    try:
        trash = path.parent / f"temp_trash_{uuid.uuid4().hex[:8]}_{path.name}"
        path.rename(trash)
        try:
            trash.unlink()
        except OSError:
            pass
        return True
    except Exception:
        pass

    return not path.exists()


@app.delete("/api/outputs/{filename}")
def delete_output_file(filename: str):
    filename = unquote(filename)
    safe_name = Path(filename).name
    candidate = (OUTPUT_DIR / safe_name).resolve()

    if candidate.parent != OUTPUT_DIR.resolve():
        raise HTTPException(status_code=400, detail="Invalid file path.")

    # If already deleted or not existing, treat as successfully removed
    if not candidate.exists():
        return {"deleted": True, "files": [safe_name], "message": "File was already deleted."}

    deleted = [safe_name]
    safe_remove_file(candidate)

    # Clean up associated companion files (subtitles, metadata, thumbnails)
    if safe_name.lower().endswith(".mp4"):
        base_prefix = re.sub(r'_(YouTube_Shorts|Shorts_Full_Blur|Instagram_Reels|TikTok|Wide_16x9)\.mp4$', '', safe_name, flags=re.IGNORECASE)
        for companion in list(OUTPUT_DIR.glob(f"{base_prefix}*")):
            if companion.is_file() and companion.name != safe_name and companion.name != ".gitkeep":
                if safe_remove_file(companion):
                    deleted.append(companion.name)

    return {"deleted": True, "files": deleted}


@app.delete("/api/outputs")
def delete_all_outputs():
    count = 0
    # Clean output files
    for path in list(OUTPUT_DIR.iterdir()):
        if path.is_file() and path.name != ".gitkeep":
            if safe_remove_file(path):
                count += 1
    # Clean preview files
    for path in list(PREVIEW_DIR.iterdir()):
        if path.is_file():
            safe_remove_file(path)
    return {"deleted": True, "count": count}


@app.get("/api/history")
def history():
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


@app.delete("/api/history")
def delete_history():
    try:
        HISTORY_PATH.write_text("[]", encoding="utf-8")
        return {"deleted": True}
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not reset history: {exc}")


@app.get("/outputs/{filename}")
def output_file(filename: str, inline: bool = Query(default=False)):

    # Resolve and validate the path to prevent traversal outside output/.
    safe_name = Path(filename).name
    candidate = (OUTPUT_DIR / safe_name).resolve()
    if candidate.parent != OUTPUT_DIR.resolve() or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Output file not found.")
    media = {
        ".mp4": "video/mp4",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".txt": "text/plain; charset=utf-8",
        ".srt": "text/plain; charset=utf-8",
        ".ass": "text/plain; charset=utf-8",
        ".vtt": "text/vtt; charset=utf-8",
    }.get(candidate.suffix.lower(), "application/octet-stream")
    return FileResponse(
        candidate,
        media_type=media,
        filename=candidate.name,
        content_disposition_type="inline" if inline else "attachment",
    )
