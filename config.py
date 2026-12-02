"""Configuration module for the Windows 11 Remote File Server.

Handles safe roots detection, security defaults, environment configuration,
and persistence of runtime settings.
"""

from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname
import ctypes
import os
import platform
import re
import secrets
import subprocess
import sys

# Base project directory
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True, parents=True)

# Application metadata
APP_VERSION = "2.0.0"
APP_NAME = os.environ.get("FILE_SERVER_NAME", "Windows 11 Remote Server")
HOST_OS = f"{platform.system()} {platform.release()}".strip()
HOST = os.environ.get("FILE_SERVER_HOST", "0.0.0.0")
PORT = int(os.environ.get("FILE_SERVER_PORT", "6789"))
DEBUG = os.environ.get("FILE_SERVER_DEBUG", "0").lower() in ("1", "true", "yes")

# Secret key for sessions
SECRET_KEY_FILE = DATA_DIR / "secret.key"
if not SECRET_KEY_FILE.exists():
    SECRET_KEY_FILE.write_text(secrets.token_hex(32), encoding="utf-8")
SECRET_KEY = os.environ.get("FILE_SERVER_SECRET_KEY", SECRET_KEY_FILE.read_text(encoding="utf-8").strip())

# Environment fallback credentials (for backward compatibility / quick start)
ENV_USER = os.environ.get("FILE_SERVER_USER", "admin")
ENV_PASSWORD = os.environ.get("FILE_SERVER_PASSWORD", "1234")

# Rate limiting
MAX_LOGIN_ATTEMPTS = int(os.environ.get("FILE_SERVER_MAX_ATTEMPTS", "5"))
LOCKOUT_DURATION_MINUTES = int(os.environ.get("FILE_SERVER_LOCKOUT_MINS", "10"))

# Maximum upload file size (default: 4 GB)
MAX_CONTENT_LENGTH = int(os.environ.get("FILE_SERVER_MAX_UPLOAD_MB", "4096")) * 1024 * 1024

# Session duration in seconds (default: 12 hours)
SESSION_LIFETIME = int(os.environ.get("FILE_SERVER_SESSION_HOURS", "12")) * 3600

# File type definitions
MEDIA_EXTENSIONS = {
    "audio": {".mp3", ".m4a", ".ogg", ".wav", ".flac", ".aac", ".wma", ".opus"},
    "video": {".mp4", ".webm", ".m4v", ".mov", ".mkv", ".avi", ".ts"},
    "image": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico", ".tiff"},
    "pdf": {".pdf"},
    "document": {".docx", ".doc", ".odt", ".rtf"},
    "presentation": {".pptx", ".ppt", ".odp"},
    "spreadsheet": {".xlsx", ".xls", ".ods", ".csv"},
    "text": {
        ".txt", ".log", ".md", ".json", ".xml", ".yaml", ".yml", ".ini",
        ".conf", ".py", ".java", ".kt", ".c", ".cpp", ".h", ".html",
        ".css", ".js", ".ts", ".sh", ".bat", ".ps1", ".sql", ".rs",
        ".go", ".php", ".rb", ".toml", ".env", ".gitignore",
    },
    "archive": {".zip", ".tar", ".gz", ".7z", ".rar"},
    "executable": {".exe", ".msi", ".dll", ".sys", ".iso"},
}


def get_file_category(suffix: str) -> str:
    ext = suffix.lower()
    for cat, exts in MEDIA_EXTENSIONS.items():
        if ext in exts:
            return cat
    return "other"


import time

# Cache timestamp for dynamic roots
_LAST_ROOTS_CHECK = 0.0


def _parse_linux_xdg_user_dirs(user_home: Path) -> dict[str, Path]:
    """Parse ~/.config/user-dirs.dirs on Linux to locate XDG library folders."""
    dirs_file = user_home / ".config" / "user-dirs.dirs"
    mapping: dict[str, Path] = {}
    if not dirs_file.is_file():
        return mapping

    try:
        content = dirs_file.read_text(encoding="utf-8", errors="ignore")
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, raw_val = line.split("=", 1)
            val = raw_val.strip().strip('"').strip("'")
            val = val.replace("$HOME", str(user_home))
            val = os.path.expandvars(val)
            p = Path(val)
            if p.is_dir():
                mapping[key.strip()] = p
    except Exception:
        pass
    return mapping


def get_user_folders() -> list[tuple[str, Path]]:
    """Retrieve user shell/XDG library folders on both Windows and Linux."""
    user_home = Path.home()
    folders: list[tuple[str, Path]] = []

    if os.name == "nt":
        folder_keys = [
            ("Desktop", "Desktop", user_home / "Desktop"),
            ("Documents", "Personal", user_home / "Documents"),
            ("Downloads", "{374DE290-123F-4565-9164-39C4925E467B}", user_home / "Downloads"),
            ("Music", "My Music", user_home / "Music"),
            ("Pictures", "My Pictures", user_home / "Pictures"),
            ("Videos", "My Video", user_home / "Videos"),
        ]
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                for label, reg_name, fallback in folder_keys:
                    target_path = None
                    try:
                        val, _ = winreg.QueryValueEx(key, reg_name)
                        if val:
                            expanded = os.path.expandvars(val)
                            p = Path(expanded)
                            if p.is_dir():
                                target_path = p
                    except Exception:
                        pass

                    if not target_path and fallback.is_dir():
                        target_path = fallback

                    if target_path and target_path not in [f[1] for f in folders]:
                        folders.append((label, target_path))
        except Exception:
            pass
    else:
        xdg_map = _parse_linux_xdg_user_dirs(user_home)
        linux_keys = [
            ("Desktop", "XDG_DESKTOP_DIR", user_home / "Desktop"),
            ("Documents", "XDG_DOCUMENTS_DIR", user_home / "Documents"),
            ("Downloads", "XDG_DOWNLOAD_DIR", user_home / "Downloads"),
            ("Music", "XDG_MUSIC_DIR", user_home / "Music"),
            ("Pictures", "XDG_PICTURES_DIR", user_home / "Pictures"),
            ("Videos", "XDG_VIDEOS_DIR", user_home / "Videos"),
        ]
        for label, xdg_key, fallback in linux_keys:
            target_path = xdg_map.get(xdg_key) or (fallback if fallback.is_dir() else None)
            if target_path and target_path.is_dir() and target_path not in [f[1] for f in folders]:
                folders.append((label, target_path))

    if not folders:
        candidates = [
            ("Desktop", user_home / "Desktop"),
            ("Documents", user_home / "Documents"),
            ("Downloads", user_home / "Downloads"),
            ("Music", user_home / "Music"),
            ("Pictures", user_home / "Pictures"),
            ("Videos", user_home / "Videos"),
        ]
        for label, p in candidates:
            try:
                resolved = p.resolve(strict=True)
                if resolved.is_dir() and resolved not in [f[1] for f in folders]:
                    folders.append((label, resolved))
            except (OSError, RuntimeError):
                continue

    return folders


get_windows_user_folders = get_user_folders


def _resolve_wallpaper_uri(raw_value: str) -> Path | None:
    """Convert a desktop URI or path string into an existing local file Path."""
    cleaned = raw_value.strip().strip("'").strip('"')
    if not cleaned:
        return None
    if cleaned.startswith("file://"):
        parsed = urlparse(cleaned)
        cleaned = url2pathname(unquote(parsed.path))
    p = Path(os.path.expandvars(cleaned)).expanduser()
    return p if p.is_file() else None


def get_system_wallpaper_path() -> Path | None:
    """Retrieve the active desktop wallpaper path on Windows or Linux."""
    if os.name == "nt":
        # Method 1: Win32 API SystemParametersInfoW
        try:
            buf = ctypes.create_unicode_buffer(512)
            if ctypes.windll.user32.SystemParametersInfoW(0x0073, 512, buf, 0) and buf.value:
                p = Path(buf.value)
                if p.is_file():
                    return p
        except Exception:
            pass

        # Method 2: Transcoded wallpaper in %APPDATA%
        try:
            appdata = os.environ.get("APPDATA")
            if appdata:
                transcoded = Path(appdata) / "Microsoft" / "Windows" / "Themes" / "TranscodedWallpaper"
                if transcoded.is_file():
                    return transcoded

                cached_dir = Path(appdata) / "Microsoft" / "Windows" / "Themes" / "CachedFiles"
                if cached_dir.is_dir():
                    for f in cached_dir.iterdir():
                        if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png"):
                            return f
        except Exception:
            pass

        # Method 3: Windows Registry
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
                val, _ = winreg.QueryValueEx(key, "Wallpaper")
                if val and Path(val).is_file():
                    return Path(val)
        except Exception:
            pass
        return None

    # Linux Desktop Environments (GNOME, XFCE, KDE Plasma)
    for gsettings_key in ("picture-uri-dark", "picture-uri"):
        try:
            res = subprocess.run(
                ["gsettings", "get", "org.gnome.desktop.background", gsettings_key],
                capture_output=True,
                text=True,
                timeout=1.5,
            )
            if res.returncode == 0 and res.stdout:
                p = _resolve_wallpaper_uri(res.stdout)
                if p:
                    return p
        except Exception:
            pass

    try:
        res = subprocess.run(
            ["xfconf-query", "-c", "xfce4-desktop", "-p", "/backdrop/screen0/monitor0/workspace0/last-image"],
            capture_output=True,
            text=True,
            timeout=1.5,
        )
        if res.returncode == 0 and res.stdout:
            p = _resolve_wallpaper_uri(res.stdout)
            if p:
                return p
    except Exception:
        pass

    kde_cfg = Path.home() / ".config" / "plasma-org.kde.plasma.desktop-appletsrc"
    if kde_cfg.is_file():
        try:
            for line in kde_cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip().startswith("Image="):
                    p = _resolve_wallpaper_uri(line.split("=", 1)[1])
                    if p:
                        return p
        except Exception:
            pass

    return None


get_windows_wallpaper_path = get_system_wallpaper_path


def get_default_safe_roots():
    """Returns safe, user-friendly default roots for Windows and Linux.
    
    Never exposes raw OS system directories (/etc, /proc, C:\\Windows) by default.
    """
    roots = []
    user_home = Path.home()
    common_user_folders = get_user_folders()

    for label, folder in common_user_folders:
        try:
            resolved = folder.resolve(strict=True)
            if resolved.is_dir() and resolved not in [r["path"] for r in roots]:
                roots.append({
                    "id": len(roots),
                    "name": label,
                    "path": resolved,
                    "type": "folder",
                    "drive_type": "folder",
                    "remote_name": "",
                })
        except (OSError, RuntimeError):
            continue

    # On Windows, discover system and data drives and query their authentic volume labels
    if os.name == "nt":
        # Suppress critical system modal error popups (e.g. unready CD-ROM, network drives)
        try:
            ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002)
        except Exception:
            pass

        try:
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for i in range(26):
                letter = chr(65 + i)
                drive_str = f"{letter}:\\"
                if mask & (1 << i):
                    try:
                        dtype = ctypes.windll.kernel32.GetDriveTypeW(drive_str)
                        # Skip CD-ROM drives or unmounted drive roots (DRIVE_UNKNOWN=0, DRIVE_NO_ROOT_DIR=1, DRIVE_CDROM=5)
                        if dtype in (0, 1, 5):
                            continue

                        p = Path(drive_str)
                        if not p.is_dir():
                            continue

                        # Check remote network drive name if applicable (DRIVE_REMOTE = 4)
                        remote_name = ""
                        if dtype == 4:
                            try:
                                mpr = ctypes.windll.mpr
                                buf = ctypes.create_unicode_buffer(1024)
                                blen = ctypes.c_ulong(1024)
                                if mpr.WNetGetConnectionW(f"{letter}:", buf, ctypes.byref(blen)) == 0:
                                    remote_name = buf.value.strip()
                            except Exception:
                                pass

                        # Query volume label
                        label = ""
                        try:
                            vol_buf = ctypes.create_unicode_buffer(1024)
                            res = ctypes.windll.kernel32.GetVolumeInformationW(drive_str, vol_buf, 1024, None, None, None, None, 0)
                            if res:
                                label = vol_buf.value.strip()
                        except Exception:
                            pass

                        if dtype == 4:
                            # Network Drive
                            if remote_name:
                                share_leaf = Path(remote_name).name or remote_name
                                name = f"{share_leaf} ({letter}:)"
                            elif label:
                                name = f"{label} ({letter}:)"
                            else:
                                name = f"Network Drive ({letter}:)"
                            drive_type_label = "network_drive"
                        else:
                            name = f"{label} ({letter}:)" if label else f"Drive ({letter}:)"
                            drive_type_label = "drive"

                        # Keep Path(drive_str) for drives so Windows session credentials and mapped paths
                        # remain intact and accessible
                        drive_path = p
                        if drive_path not in [r["path"] for r in roots]:
                            roots.append({
                                "id": len(roots),
                                "name": name,
                                "path": drive_path,
                                "type": "drive",
                                "drive_type": drive_type_label,
                                "remote_name": remote_name,
                            })
                    except Exception:
                        continue
        except Exception:
            pass
    else:
        # On Linux/POSIX, add Home directory as primary volume and detect external mounts
        try:
            resolved_home = user_home.resolve()
            if resolved_home.is_dir() and resolved_home not in [r["path"] for r in roots]:
                roots.append({
                    "id": len(roots),
                    "name": f"Home ({resolved_home.name})",
                    "path": resolved_home,
                    "type": "drive",
                    "drive_type": "drive",
                    "remote_name": "",
                })
        except Exception:
            pass

        linux_user = os.environ.get("USER") or user_home.name
        mount_bases = [
            Path("/media") / linux_user,
            Path("/run/media") / linux_user,
            Path("/mnt"),
        ]
        for base in mount_bases:
            try:
                if not base.is_dir():
                    continue
                for child in sorted(base.iterdir()):
                    try:
                        if not child.is_dir() or not os.access(child, os.R_OK):
                            continue
                        resolved_mount = child.resolve(strict=True)
                        if resolved_mount not in [r["path"] for r in roots]:
                            roots.append({
                                "id": len(roots),
                                "name": f"{child.name} ({child})",
                                "path": resolved_mount,
                                "type": "drive",
                                "drive_type": "drive",
                                "remote_name": "",
                            })
                    except Exception:
                        continue
            except Exception:
                continue

    # If nothing was found, fall back to user home
    if not roots:
        roots.append({"id": 0, "name": "Home Directory", "path": user_home.resolve(), "type": "folder", "drive_type": "folder", "remote_name": ""})

    return roots


def load_configured_roots():
    """Load roots configured via FILE_SERVER_ROOTS or fallback to safe defaults."""
    configured = os.environ.get("FILE_SERVER_ROOTS", "").strip()
    if not configured:
        return get_default_safe_roots()

    roots = []
    candidates = [p.strip() for p in configured.split(os.pathsep) if p.strip()]
    for idx, cand in enumerate(candidates):
        try:
            p = Path(cand).expanduser()
            if not p.is_dir():
                continue
            try:
                resolved = p.resolve(strict=True)
            except Exception:
                resolved = p

            if resolved not in [r["path"] for r in roots] and p not in [r["path"] for r in roots]:
                # Detect if candidate is a network drive
                dtype = 0
                remote_name = ""
                if os.name == "nt" and len(str(p)) >= 2 and str(p)[1] == ":":
                    try:
                        letter = str(p)[0].upper()
                        dtype = ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\")
                        if dtype == 4:
                            mpr = ctypes.windll.mpr
                            buf = ctypes.create_unicode_buffer(1024)
                            blen = ctypes.c_ulong(1024)
                            if mpr.WNetGetConnectionW(f"{letter}:", buf, ctypes.byref(blen)) == 0:
                                remote_name = buf.value.strip()
                    except Exception:
                        pass

                drive_type = "network_drive" if dtype == 4 or str(p).startswith("\\\\") else ("drive" if p.parent == p else "folder")
                roots.append({
                    "id": idx,
                    "name": resolved.name or str(resolved),
                    "path": p if dtype == 4 else resolved,
                    "type": "drive" if drive_type in ("drive", "network_drive") else "folder",
                    "drive_type": drive_type,
                    "remote_name": remote_name,
                })
        except (OSError, RuntimeError):
            continue

    if not roots:
        return get_default_safe_roots()
    return roots


# Global loaded roots list (maintained in-place)
ROOTS = load_configured_roots()


def get_roots(force_refresh: bool = False):
    """Retrieve all roots dynamically with lightweight caching."""
    global ROOTS, _LAST_ROOTS_CHECK
    now = time.time()
    if force_refresh or not ROOTS or (now - _LAST_ROOTS_CHECK) > 5.0:
        fresh = load_configured_roots()
        ROOTS.clear()
        ROOTS.extend(fresh)
        _LAST_ROOTS_CHECK = now
    return ROOTS


def get_root_by_id(root_id: int):
    """Find root by its integer ID."""
    roots = get_roots()
    for r in roots:
        if r["id"] == root_id:
            return r
    # If not found initially, force refresh in case a drive was just connected/mapped
    roots = get_roots(force_refresh=True)
    for r in roots:
        if r["id"] == root_id:
            return r
    return None

