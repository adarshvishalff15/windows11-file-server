"""Feature manager for Document Scanning, Cross-Platform Clipboard Sync,
Temporary QR Share Links, and Live Gallery Media Feeds.
"""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
import json
import os
import secrets
import shutil
import subprocess
import threading
import time

from PIL import Image, ImageEnhance, ImageOps

from config import DATA_DIR, get_file_category, get_root_by_id
from file_manager import human_size
from security import is_within_root, safe_resolve_path, sanitize_filename

SHARES_FILE = DATA_DIR / "shares.json"
_SHARES_LOCK = threading.Lock()

_CLIPBOARD_LOCK = threading.Lock()
_CLIPBOARD_HISTORY: list[dict] = []
_MAX_CLIPBOARD_HISTORY = 25
_MAX_CLIPBOARD_CHARS = 200_000

_SKIP_GALLERY_DIRS = {
    "$recycle.bin",
    "system volume information",
    "windows",
    "program files",
    "program files (x86)",
    "appdata",
    "node_modules",
    ".git",
    "__pycache__",
    ".cache",
}


# ─── 1. Phone Camera Document Scanner ────────────────────────────────────────

def _enhance_scan_page(image_bytes: bytes, filter_mode: str = "enhance", rotation: int = 0) -> Image.Image:
    """Load, orient, rotate, and enhance a scanned page image."""
    img = Image.open(BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img)

    rot = int(rotation or 0) % 360
    if rot:
        img = img.rotate(-rot, expand=True)

    mode = (filter_mode or "enhance").lower()
    if mode != "original":
        max_dim = 2600
        if max(img.width, img.height) > max_dim:
            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

    if mode == "grayscale":
        gray = img.convert("L")
        gray = ImageOps.autocontrast(gray, cutoff=2)
        gray = ImageEnhance.Sharpness(gray).enhance(1.4)
        return gray.convert("RGB")

    if mode == "bw":
        gray = img.convert("L")
        gray = ImageOps.autocontrast(gray, cutoff=3)
        gray = ImageEnhance.Contrast(gray).enhance(1.85)
        gray = ImageEnhance.Brightness(gray).enhance(1.06)
        gray = ImageEnhance.Sharpness(gray).enhance(1.6)
        return gray.convert("RGB")

    rgb = img.convert("RGB")
    if mode == "enhance":
        rgb = ImageOps.autocontrast(rgb, cutoff=1)
        rgb = ImageEnhance.Contrast(rgb).enhance(1.22)
        rgb = ImageEnhance.Sharpness(rgb).enhance(1.45)
    return rgb


def _unique_target_path(dest_dir: Path, stem: str, suffix: str) -> Path:
    """Return a non-colliding file path inside dest_dir."""
    candidate = dest_dir / f"{stem}{suffix}"
    counter = 1
    while candidate.exists():
        candidate = dest_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    return candidate


def save_scanned_document(
    root_id: int,
    dest_rel_path: str,
    pages_bytes: list[bytes],
    filename: str = "",
    output_format: str = "pdf",
    filter_mode: str = "enhance",
    rotations: list[int] | None = None,
) -> dict:
    """Process one or more captured page images and save as PDF or JPG(s)."""
    root_info = get_root_by_id(root_id)
    if not root_info:
        raise ValueError("Invalid destination root.")

    if not pages_bytes:
        raise ValueError("No scanned pages provided.")

    dest_clean = (dest_rel_path or "").strip().strip("/\\")
    dest_dir = safe_resolve_path(root_info["path"], dest_clean)
    if not is_within_root(root_info["path"], dest_dir):
        raise PermissionError("Destination escapes permitted root.")

    if not dest_dir.exists():
        # Auto-create a single safe 'Scanned' folder if requested as default target
        if dest_clean.lower() == "scanned":
            dest_dir.mkdir(parents=False, exist_ok=True)
        else:
            raise FileNotFoundError("Destination folder does not exist.")
    if not dest_dir.is_dir():
        raise NotADirectoryError("Destination is not a directory.")

    rots = rotations or []
    processed: list[Image.Image] = []
    for idx, raw in enumerate(pages_bytes):
        rot = rots[idx] if idx < len(rots) else 0
        processed.append(_enhance_scan_page(raw, filter_mode=filter_mode, rotation=rot))

    default_stem = f"Scan_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}"
    raw_name = sanitize_filename(filename) if filename else default_stem
    base_stem = Path(raw_name).stem or default_stem

    fmt = (output_format or "pdf").lower()
    saved_paths: list[str] = []

    if fmt == "jpg":
        for idx, page_img in enumerate(processed, start=1):
            stem = base_stem if len(processed) == 1 else f"{base_stem}_page{idx}"
            target = _unique_target_path(dest_dir, stem, ".jpg")
            page_img.save(target, "JPEG", quality=92, optimize=True)
            saved_paths.append(target.relative_to(root_info["path"]).as_posix())
    else:
        target = _unique_target_path(dest_dir, base_stem, ".pdf")
        first, rest = processed[0], processed[1:]
        first.save(target, "PDF", resolution=150.0, save_all=True, append_images=rest)
        saved_paths.append(target.relative_to(root_info["path"]).as_posix())

    return {
        "success": True,
        "root_id": root_info["id"],
        "root_name": root_info["name"],
        "dest_path": dest_clean,
        "saved_paths": saved_paths,
        "page_count": len(processed),
        "format": fmt,
    }


# ─── 2. Two-Way Cross-Platform Clipboard Sync ────────────────────────────────

def _win32_get_clipboard() -> tuple[bool, str]:
    """Read Unicode text from Windows clipboard using Win32 ctypes."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    cf_unicode = 13
    opened = False
    for _ in range(3):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.03)
    if not opened:
        return False, ""

    try:
        if not user32.IsClipboardFormatAvailable(cf_unicode):
            return True, ""
        handle = user32.GetClipboardData(cf_unicode)
        if not handle:
            return True, ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return True, ""
        try:
            return True, ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    except Exception:
        return False, ""
    finally:
        user32.CloseClipboard()


def _win32_set_clipboard(text: str) -> bool:
    """Write Unicode text to Windows clipboard using Win32 ctypes."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    encoded = text.encode("utf-16-le") + b"\x00\x00"
    h_mem = kernel32.GlobalAlloc(0x0042, len(encoded))  # GHND = GMEM_MOVEABLE | GMEM_ZEROINIT
    if not h_mem:
        return False

    ptr = kernel32.GlobalLock(h_mem)
    if not ptr:
        kernel32.GlobalFree(h_mem)
        return False
    ctypes.memmove(ptr, encoded, len(encoded))
    kernel32.GlobalUnlock(h_mem)

    opened = False
    for _ in range(3):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.03)
    if not opened:
        kernel32.GlobalFree(h_mem)
        return False

    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(13, h_mem):
            kernel32.GlobalFree(h_mem)
            return False
        return True
    finally:
        user32.CloseClipboard()


def _linux_get_clipboard() -> tuple[bool, str]:
    """Read text from Linux clipboard via wl-paste, xclip, or xsel."""
    commands = [
        (["wl-paste", "--no-newline"], "wl-paste"),
        (["xclip", "-o", "-selection", "clipboard"], "xclip"),
        (["xsel", "--clipboard", "--output"], "xsel"),
    ]
    for cmd, tool in commands:
        if not shutil.which(tool):
            continue
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=1.5)
            if res.returncode == 0:
                return True, res.stdout
        except Exception:
            continue
    return False, ""


def _linux_set_clipboard(text: str) -> bool:
    """Write text to Linux clipboard via wl-copy, xclip, or xsel."""
    commands = [
        (["wl-copy"], "wl-copy"),
        (["xclip", "-i", "-selection", "clipboard"], "xclip"),
        (["xsel", "--clipboard", "--input"], "xsel"),
    ]
    for cmd, tool in commands:
        if not shutil.which(tool):
            continue
        try:
            res = subprocess.run(cmd, input=text, text=True, capture_output=True, timeout=1.5)
            if res.returncode == 0:
                return True
        except Exception:
            continue
    return False


def get_os_clipboard() -> tuple[bool, str]:
    """Read text from the host operating system clipboard."""
    if os.name == "nt":
        return _win32_get_clipboard()
    return _linux_get_clipboard()


def set_os_clipboard(text: str) -> bool:
    """Write text to the host operating system clipboard."""
    if os.name == "nt":
        return _win32_set_clipboard(text)
    return _linux_set_clipboard(text)


def _record_clipboard_entry(text: str, source: str, author: str) -> dict:
    entry = {
        "id": secrets.token_hex(6),
        "text": text,
        "source": source,
        "author": author,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if not _CLIPBOARD_HISTORY or _CLIPBOARD_HISTORY[0].get("text") != text:
        _CLIPBOARD_HISTORY.insert(0, entry)
        del _CLIPBOARD_HISTORY[_MAX_CLIPBOARD_HISTORY:]
    return _CLIPBOARD_HISTORY[0]


def get_clipboard_state() -> dict:
    """Return host clipboard contents along with synchronized clipboard history."""
    os_supported, os_text = get_os_clipboard()
    with _CLIPBOARD_LOCK:
        if os_supported and os_text and len(os_text) <= _MAX_CLIPBOARD_CHARS:
            if not _CLIPBOARD_HISTORY or _CLIPBOARD_HISTORY[0].get("text") != os_text:
                _record_clipboard_entry(os_text, source="pc", author="host")
        current_text = os_text if os_supported else (_CLIPBOARD_HISTORY[0]["text"] if _CLIPBOARD_HISTORY else "")
        return {
            "success": True,
            "os_supported": os_supported,
            "text": current_text,
            "history": list(_CLIPBOARD_HISTORY),
        }


def push_clipboard_text(text: str, author: str = "user", source: str = "remote") -> dict:
    """Sync incoming text to both the host OS clipboard and shared history."""
    if not isinstance(text, str):
        return {"success": False, "error": "Clipboard text must be a string."}
    if len(text) > _MAX_CLIPBOARD_CHARS:
        return {"success": False, "error": f"Clipboard text exceeds {_MAX_CLIPBOARD_CHARS} character limit."}

    os_written = set_os_clipboard(text) if text else False
    with _CLIPBOARD_LOCK:
        entry = _record_clipboard_entry(text, source=source, author=author)
        history = list(_CLIPBOARD_HISTORY)

    return {
        "success": True,
        "os_written": os_written,
        "text": text,
        "entry": entry,
        "history": history,
    }


# ─── 3. Temporary QR Share Links ─────────────────────────────────────────────

def _load_shares_unlocked() -> dict[str, dict]:
    if not SHARES_FILE.exists():
        return {}
    try:
        with open(SHARES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_shares_unlocked(shares: dict[str, dict]) -> None:
    temp_file = SHARES_FILE.with_suffix(".tmp")
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(shares, f, indent=2)
    temp_file.replace(SHARES_FILE)


def _prune_expired_shares_unlocked(shares: dict[str, dict]) -> bool:
    now_ts = datetime.now(timezone.utc).timestamp()
    expired = [
        tok for tok, rec in shares.items()
        if rec.get("expires_ts", 0) <= now_ts
        or (rec.get("max_downloads", 0) > 0 and rec.get("downloads_count", 0) >= rec["max_downloads"])
    ]
    for tok in expired:
        shares.pop(tok, None)
    return bool(expired)


def create_share_link(
    root_id: int,
    rel_path: str,
    created_by: str,
    ttl_minutes: int = 60,
    max_downloads: int = 0,
) -> dict:
    """Create a temporary cryptographic share token for a file or folder."""
    root_info = get_root_by_id(root_id)
    if not root_info:
        raise ValueError("Invalid root ID.")

    target = safe_resolve_path(root_info["path"], rel_path)
    if not target.exists():
        raise FileNotFoundError("Target item not found.")

    ttl = max(1, min(int(ttl_minutes or 60), 60 * 24 * 30))
    max_dl = max(0, int(max_downloads or 0))
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ttl)
    token = secrets.token_urlsafe(18)

    try:
        norm_rel = target.relative_to(root_info["path"]).as_posix()
        if norm_rel == ".":
            norm_rel = ""
    except Exception:
        norm_rel = rel_path.replace("\\", "/").strip("/")

    size_bytes = target.stat().st_size if target.is_file() else 0
    record = {
        "token": token,
        "root_id": root_info["id"],
        "root_name": root_info["name"],
        "rel_path": norm_rel,
        "filename": target.name or root_info["name"],
        "is_dir": target.is_dir(),
        "size": size_bytes,
        "size_human": "Folder (ZIP)" if target.is_dir() else human_size(size_bytes),
        "created_by": created_by,
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "expires_ts": expires_at.timestamp(),
        "ttl_minutes": ttl,
        "max_downloads": max_dl,
        "downloads_count": 0,
    }

    with _SHARES_LOCK:
        shares = _load_shares_unlocked()
        _prune_expired_shares_unlocked(shares)
        shares[token] = record
        _save_shares_unlocked(shares)

    return record


def get_share_link(token: str, consume: bool = False) -> dict | None:
    """Retrieve a valid share record by token, optionally incrementing its download count."""
    if not token:
        return None
    with _SHARES_LOCK:
        shares = _load_shares_unlocked()
        changed = _prune_expired_shares_unlocked(shares)
        rec = shares.get(token)
        if not rec:
            if changed:
                _save_shares_unlocked(shares)
            return None

        if consume:
            rec["downloads_count"] = rec.get("downloads_count", 0) + 1
            if rec.get("max_downloads", 0) > 0 and rec["downloads_count"] >= rec["max_downloads"]:
                rec_copy = dict(rec)
                shares.pop(token, None)
                _save_shares_unlocked(shares)
                return rec_copy
            _save_shares_unlocked(shares)
        elif changed:
            _save_shares_unlocked(shares)

        return dict(rec)


def list_active_shares(username: str | None = None, include_all: bool = False) -> list[dict]:
    """List non-expired active share links."""
    with _SHARES_LOCK:
        shares = _load_shares_unlocked()
        if _prune_expired_shares_unlocked(shares):
            _save_shares_unlocked(shares)

        items = [
            dict(rec) for rec in shares.values()
            if include_all or (username and rec.get("created_by") == username)
        ]
    items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return items


def revoke_share_link(token: str, username: str, is_admin: bool = False) -> bool:
    """Revoke an existing share token if owned by user or admin."""
    with _SHARES_LOCK:
        shares = _load_shares_unlocked()
        rec = shares.get(token)
        if not rec:
            return False
        if not is_admin and rec.get("created_by") != username:
            return False
        shares.pop(token, None)
        _save_shares_unlocked(shares)
        return True


def generate_qr_png_bytes(data: str) -> bytes:
    """Generate a crisp PNG QR code image for the provided URL or token string."""
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff").convert("RGB")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ─── 4. Live Gallery Auto-Feed ───────────────────────────────────────────────

def list_gallery_media(
    accessible_roots: list[dict],
    media_type: str = "all",
    page: int = 1,
    per_page: int = 60,
    search_query: str = "",
    max_scan: int = 2500,
    max_depth: int = 5,
) -> dict:
    """Collect recent photos and videos across authorized user media folders."""
    media_filter = (media_type or "all").lower()
    allowed_cats = {"image", "video"}
    if media_filter in ("image", "images", "photo", "photos"):
        allowed_cats = {"image"}
    elif media_filter in ("video", "videos"):
        allowed_cats = {"video"}

    preferred = [
        r for r in accessible_roots
        if r.get("type") == "folder"
        and any(k in r.get("name", "").lower() for k in ("picture", "photo", "video", "camera"))
    ]
    scan_roots = preferred or [r for r in accessible_roots if r.get("type") == "folder"] or accessible_roots[:2]

    query_lower = (search_query or "").strip().lower()
    items: list[dict] = []
    seen_paths: set[str] = set()
    total_images = 0
    total_videos = 0

    for root_info in scan_roots:
        root_path = Path(root_info["path"])
        if not root_path.is_dir():
            continue

        for current_root, dirs, files in os.walk(root_path):
            cur_path = Path(current_root)
            try:
                rel_parts = cur_path.relative_to(root_path).parts
            except ValueError:
                rel_parts = ()

            if len(rel_parts) >= max_depth:
                dirs[:] = []
            else:
                dirs[:] = [
                    d for d in dirs
                    if d.lower() not in _SKIP_GALLERY_DIRS and not d.startswith(".")
                ]

            for fname in files:
                if len(items) >= max_scan:
                    break
                ext = Path(fname).suffix.lower()
                cat = get_file_category(ext)
                if cat not in ("image", "video"):
                    continue
                if query_lower and query_lower not in fname.lower():
                    continue

                full_f = cur_path / fname
                try:
                    resolved_str = str(full_f.resolve())
                    if resolved_str in seen_paths:
                        continue
                    seen_paths.add(resolved_str)
                    stat = full_f.stat()
                except OSError:
                    continue

                if cat == "image":
                    total_images += 1
                else:
                    total_videos += 1

                if cat not in allowed_cats:
                    continue

                try:
                    rel_file = full_f.relative_to(root_path).as_posix()
                except ValueError:
                    continue

                dt = datetime.fromtimestamp(stat.st_mtime)
                items.append({
                    "root_id": root_info["id"],
                    "root_name": root_info["name"],
                    "rel_path": rel_file,
                    "name": fname,
                    "category": cat,
                    "size": stat.st_size,
                    "size_human": human_size(stat.st_size),
                    "modified": dt.strftime("%Y-%m-%d %H:%M"),
                    "modified_ts": stat.st_mtime,
                    "month_label": dt.strftime("%B %Y"),
                })

            if len(items) >= max_scan:
                break

    items.sort(key=lambda x: x["modified_ts"], reverse=True)

    total = len(items)
    per_page = max(1, min(int(per_page), 200))
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(int(page), total_pages))
    start = (page - 1) * per_page

    return {
        "success": True,
        "items": items[start : start + per_page],
        "total": total,
        "total_images": total_images,
        "total_videos": total_videos,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
    }
