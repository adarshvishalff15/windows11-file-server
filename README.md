# Windows 11-Inspired Secure Remote File & Media Access System (`v2.0.0`)

A mobile-first, cross-platform (**Windows & Linux**) secure remote file and media access platform powered by Python & Flask. When run on your Windows or Linux PC, it transforms any connected phone, tablet, or browser into a responsive Windows 11 desktop file workspace — complete with a terminal QR code scanner for instant phone connection.

---

## What's New in v2.0.0

- **CMD / Terminal QR Code Scanner**: Prints a scannable QR code on startup (`run.py`, `--qr`, `--qr-all`) so you can scan directly with your phone camera to open the web workspace without typing IP addresses.
- **Phone Camera Document Scanner ("Scan to PC")**: Capture multi-page notes, receipts, or documents from your phone camera/gallery, apply Auto Color / Grayscale / Crisp B&W scan filters, rotate/reorder pages, and save directly to your PC as a multi-page **PDF** or **JPG**.
- **Two-Way Clipboard Sync (PC ↔ Phone)**: Share links, OTPs, and text snippets seamlessly between your Windows/Linux desktop clipboard and your phone with live auto-refresh and sync history.
- **Temporary File & Folder QR Share Links**: Generate expiring or one-time download tokens (`/s/<token>`) with scannable QR codes so friends can download a shared file or folder ZIP without needing your admin password.
- **Live Gallery Auto-Feed & Media Lightbox**: Browse your Pictures and Videos libraries grouped by month with Photos/Videos filtering, swipeable mobile lightbox, zoom, rotate, and keyboard navigation.
- **In-Browser Code & Text Editor + Multi-Upload Progress**: Edit and save source code or text files directly from any device (`Ctrl+S` support), and track drag-and-drop multi-file uploads with real-time progress, transfer speed (MB/s), and cancel support.
- **Full Windows & Linux Support**: Cross-platform user library discovery (Win32 Shell Folders & Linux XDG `user-dirs.dirs`), drive/mount detection, desktop wallpaper detection (Windows, GNOME, XFCE, KDE), clipboard sync, and dedicated launchers (`start.bat`, `start.ps1`, `start.sh`).

---

## 1. Core Principles & Safety Architecture

- **Independent File Workspace**: This platform is an independent file and media workspace. It is **NOT** a remote desktop, VNC, RDP, or screen streamer.
- **Host Screen Privacy**: The host PC screen is **never** captured, recorded, or streamed.
- **No Remote Code Execution**: Arbitrary `.exe`, `.bat`, `.cmd`, `.ps1`, or shell scripts can **never** be executed via web requests.
- **Automatic Root Discovery**:
  - **Windows**: Dynamically detects all local and network drives (`C:`, `D:`, etc.) with authentic volume labels plus user shell folders (`Desktop`, `Documents`, `Downloads`, `Music`, `Pictures`, `Videos`, including OneDrive-backed folders).
  - **Linux**: Automatically reads `~/.config/user-dirs.dirs` (`Desktop`, `Documents`, `Downloads`, `Music`, `Pictures`, `Videos`), adds your Home volume, and detects mounted storage under `/media`, `/run/media`, and `/mnt` without exposing system directories like `/etc` or `/proc`.
- **Host Wallpaper Sync**: Automatically streams the host PC's active desktop wallpaper (Windows `SystemParametersInfoW` / Themes, Linux GNOME / XFCE / KDE Plasma) with fallback to Windows 11 Bloom.
- **Strict Path Canonicalization**: Symlink escaping and directory traversal (`../`, `..\`) are blocked via `os.path.commonpath`.

---

## 2. Features

### A. Windows 11 Fluent UI (Mobile-First)
- **Mica & Acrylic Material**: Translucent glassmorphism with Light & Dark modes.
- **Centered Taskbar & Start Menu**: Pinned apps, search bar, system tray, and quick sign-out/lock.
- **Window Manager**: Draggable, resizable windows on desktop; responsive full-screen views on mobile screens.
- **File Explorer**:
  - **This PC** view with drive capacity bars and alphabetical drive grouping.
  - **Quick Access** sidebar, breadcrumb navigation, Grid/List toggle, and multi-select actions.
  - **Real-Time Multi-Upload Progress**: XHR upload progress bar showing percentage, MB transferred, speed (`MB/s`), cancel button, and Transfer Manager logging.

### B. Productivity & Mobile Tools (New in v2.0.0)
- **Document Scanner**: Phone camera capture (`capture="environment"`), multi-image selection, live webcam capture (on `localhost`/HTTPS), rotation, filter modes, and server-side multi-page PDF/JPG generation.
- **Clipboard Sync**: Cross-platform host OS clipboard access (Win32 `ctypes` on Windows; `wl-clipboard` / `xclip` / `xsel` on Linux) plus shared in-memory sync history.
- **QR Share Links**: Right-click any file or folder (or click **Share** in the toolbar) to generate a time-limited or one-time download link and QR code.
- **Live Gallery**: Automatic month-grouped feed of photos and videos with `All / Photos / Videos` filters and swipe/keyboard lightbox.
- **In-Browser Text & Code Editor**: Preview and edit `.txt`, `.md`, `.py`, `.js`, `.json`, `.html`, `.css`, `.sh`, etc., with `Ctrl+S` save and atomic writes (disabled for read-only accounts).

### C. Media Players & Document Viewers
- **Audio & Video Player**: HTTP 206 Byte-Range streaming (instant seeking), playback speed controls (`0.75x`–`2x`), Picture-in-Picture, and mobile `MediaSession` lockscreen controls.
- **Office & Archive Viewers**: In-browser parsing for `.docx`, `.pptx`, `.xlsx`, `.csv`, `.pdf`, and safe `.zip` archive inspection (Zip-Slip protected).

### D. Security & User Management
- **Password Security**: Passwords hashed using `scrypt`. Minimum 4-character PIN/password support.
- **Default Account**:
  - **Username**: `admin`
  - **Password**: `1234`
- **Brute-Force Rate Limiting**: 5 consecutive failed logins lock out the IP/username for 10 minutes.
- **CSRF Defense & Audit Logging**: Session-bound CSRF tokens on state-changing `/api/` routes and structured logging (`data/audit.log`).

---

## 3. Installation & Quick Start (Windows & Linux)

### Option A: Windows (10 / 11)

1. **Prerequisites**: Install **Python 3.10+** from [python.org](https://www.python.org/) (check *"Add Python to PATH"*).
2. **Install Dependencies**:
   ```powershell
   python -m pip install -r requirements.txt
   ```
3. **Run the Server** (any of the following):
   ```powershell
   # Double-click start.bat, or run in CMD:
   start.bat

   # Or PowerShell:
   .\start.ps1

   # Or directly with Python:
   python run.py
   ```

### Option B: Linux (Ubuntu / Debian / Fedora / Arch)

1. **Prerequisites**: Python 3.10+ (`python3`, `python3-pip`) and optionally `python3-venv`.
   - *Optional for Two-Way OS Clipboard Sync on Linux*:
     - **X11**: `sudo apt install xclip` (or `xsel`)
     - **Wayland**: `sudo apt install wl-clipboard`
     *(If none are installed or running headless without a display server, shared in-memory clipboard history still works across connected devices.)*
2. **Install Dependencies**:
   ```bash
   python3 -m pip install -r requirements.txt
   ```
   *(Recommended: create a virtual environment `python3 -m venv .venv && source .venv/bin/activate` before installing.)*
3. **Run the Server**:
   ```bash
   chmod +x start.sh
   ./start.sh

   # Or directly with Python:
   python3 run.py
   ```

### CMD / Terminal QR Code Scanner Options

Whenever the server starts, it prints a scannable **QR code** directly in your terminal/CMD:
```bash
# Start server and display primary LAN QR code
python run.py

# Print QR code only without starting another server instance
python run.py --qr

# Display QR codes for ALL active network interfaces (Wi-Fi, Ethernet, Hotspot)
python run.py --qr --qr-all
```

---

## 4. How to Connect from Your Phone or Tablet

1. **Connect to Same Wi-Fi / Hotspot**: Ensure your phone is on the same Wi-Fi network or mobile hotspot as your PC.
2. **Scan QR Code**: Open your phone's Camera app or Google Lens, point at the QR code in CMD/Terminal, and tap the link to open the workspace immediately.
3. **Sign In**:
   - **Default Username**: `admin`
   - **Default PIN / Password**: `1234` *(change immediately for shared networks)*
4. **Add to Home Screen (Optional)**: In Chrome/Safari, tap **Add to Home screen** for an app-like fullscreen workspace.

---

## 5. Changing the Default Password

- **Windows**: Double-click `change_password.bat` or run `python reset_password.py`
- **Linux**: Run `python3 reset_password.py`

Press Enter to select `admin`, then enter your new password/PIN (at least 4 characters).

---

## 6. Firewall Setup (If Phone Cannot Connect)

### Windows (Administrator PowerShell)
```powershell
New-NetFirewallRule -DisplayName "Windows11_FileServer_6789" -Direction Inbound -LocalPort 6789 -Protocol TCP -Action Allow
```

### Linux (UFW — Ubuntu / Debian)
```bash
sudo ufw allow 6789/tcp
```

### Linux (firewalld — Fedora / RHEL / Arch)
```bash
sudo firewall-cmd --add-port=6789/tcp --permanent
sudo firewall-cmd --reload
```

---

## 7. Environment Configuration Options

Customize server behavior with environment variables or a `.env` file (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `FILE_SERVER_NAME` | `Windows 11 Remote Server` | Displayed server name in UI |
| `FILE_SERVER_PORT` | `6789` | Listening TCP port |
| `FILE_SERVER_HOST` | `0.0.0.0` | Listening network interface |
| `FILE_SERVER_ROOTS` | *(Auto-detect)* | Custom shared paths (`;` separated on Windows, `:` separated on Linux) |
| `FILE_SERVER_USER` | `admin` | Default admin username fallback |
| `FILE_SERVER_PASSWORD` | `1234` | Default admin password fallback |
| `FILE_SERVER_MAX_ATTEMPTS` | `5` | Failed attempts before lockout |
| `FILE_SERVER_LOCKOUT_MINS` | `10` | Lockout duration in minutes |
| `FILE_SERVER_MAX_UPLOAD_MB` | `4096` | Maximum upload size in MB |
| `FILE_SERVER_SESSION_HOURS` | `12` | Session duration in hours |

---

## 8. Running Automated Tests

Install `pytest` if not already installed, then run the full test suite:

- **Windows**:
  ```powershell
  python -m pytest tests -v
  ```
- **Linux**:
  ```bash
  python3 -m pytest tests -v
  ```

---

## 9. License

MIT License. Free to use, modify, and distribute.
