"""Configuration module for the Windows 11 Remote File Server.

Handles safe roots detection, security defaults, environment configuration,
and persistence of runtime settings.
"""

from pathlib import Path
import ctypes
import os
import secrets
import sys

# Base project directory
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True, parents=True)

# Application metadata
APP_NAME = os.environ.get("FILE_SERVER_NAME", "Windows 11 Remote Server")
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


def get_default_safe_roots():
    """Returns safe, user-friendly default roots.
    
    CRITICAL SECURITY RULE:
    Never expose the raw C:\\ drive or Windows system directories by default!
    Default to standard user library folders: Desktop, Documents, Downloads,
    Music, Pictures, Videos, plus any secondary non-system drives (D:, E:, etc.).
    """
    roots = []
    user_home = Path.home()

    # User library folders
    common_user_folders = [
        ("Desktop", user_home / "Desktop"),
        ("Documents", user_home / "Documents"),
        ("Downloads", user_home / "Downloads"),
        ("Music", user_home / "Music"),
        ("Pictures", user_home / "Pictures"),
        ("Videos", user_home / "Videos"),
    ]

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

