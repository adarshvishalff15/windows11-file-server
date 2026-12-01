# Windows 11-Inspired Secure Remote File & Media Access System

A mobile-first, secure remote file and media access platform powered by Flask. When run on any Windows PC or laptop, it transforms any connected phone, tablet, or browser into an authentic, responsive Windows 11 desktop file workspace.

---

## 1. Core Principles & Safety Architecture

- **Independent File Workspace**: This platform is an independent file and media workspace. It is **NOT** a remote desktop, VNC, RDP, screen mirroring, or mouse/screen streamer.
- **Host Screen Privacy**: The host screen is **never** captured, recorded, or streamed.
- **No Remote Code Execution**: Arbitrary `.exe`, `.bat`, `.cmd`, `.ps1`, or shell scripts can **never** be executed via web requests.
- **Automatic Root Discovery**: Dynamically discovers all accessible Windows drives (`C:`, `D:`, etc.) with authentic volume labels, plus standard user library folders (`Desktop`, `Documents`, `Downloads`, `Music`, `Pictures`, `Videos`), including OneDrive-backed locations.
- **Host Wallpaper Sync**: Automatically detects and streams the host Windows PC's active desktop wallpaper to all connected devices.
- **Strict Path Canonicalization**: Symlink escaping and directory traversal (`../`, `..\`) are strictly prevented via `os.path.commonpath`.
- **Default Administrator**: Pre-configured with a secure local administrator account (`admin` / `1234`), customizable via the built-in password reset tool or web management.

---

## 2. Features

### A. Windows 11 Fluent UI (Mobile-First)
- **Mica & Acrylic Material**: Translucent glassmorphism with backdrop filters and Windows 11 bloom wallpapers.
- **Light & Dark Modes**: Seamless dynamic switching with persistent state.
- **Centered Taskbar**: Start button, search, active application indicators with focus pills, system tray with clock and date.
- **Start Menu**: Pinned applications, search box, profile bar, and quick sign-out.
- **Window Manager**: Draggable, resizable windows on desktop; automatic responsive full-screen views on Android and mobile screens.
- **File Explorer**:
  - Dynamically lists all drives under **This PC** (e.g. `Local Disk (C:)`, `Data (D:)`).
  - Quick Access sidebar with standard library shortcuts (`Desktop`, `Downloads`, `Documents`, `Pictures`, etc.).
  - Breadcrumb navigation with clickable folder segments.
  - Grid view with picture/video thumbnails and List view with sorting by Name, Date, Size, and Type.
  - Multi-select, batch delete, and bulk download as a single ZIP archive.
  - Context menu (right-click or mobile long-press) for properties, rename, download, and deletion.
  - File properties dialog with SHA-256 cryptographic checksum calculation.

### B. Specialized Media Players & Document Viewers
- **Audio & Video Player**: Full HTML5 player with HTTP 206 Byte-Range streaming (instant seeking in large videos), playback speed controls (0.75x to 2x), and mobile `MediaSession` integration for background lockscreen playback.
- **Word (.DOCX)**: Structured document extraction (headings, paragraphs, bullet lists, tables) rendered directly in the browser.
- **PowerPoint (.PPTX)**: Slide-by-slide presentation deck with thumbnails, slide switcher, and speaker notes.
- **Excel & CSV (.XLSX, .CSV)**: Interactive data grid with sheet switching and pagination for large spreadsheets.
- **PDF Viewer**: Built-in responsive PDF reader with page controls and download capability.
- **Code & Text Viewer**: Notepad-inspired viewer with line numbers and safe HTML encoding (prevents XSS).
- **ZIP Archive Inspector**: Inspects contents of compressed archives without extracting them to disk; protected against Zip-Slip attacks.
- **Executable (.EXE, .MSI) Handler**: Displays architecture, signature, file size, and provides safe authorized download, explicitly informing mobile users that Windows binaries cannot run on Android.

### C. Security & User Management
- **Password Security**: Passwords hashed using modern `scrypt` / `pbkdf2:sha256`. Minimum 4-character support for PINs and passwords.
- **Default Account**:
  - **Username**: `admin`
  - **Password**: `1234`
- **Password Reset Tool**: Run `change_password.bat` or `python reset_password.py` anytime from the terminal to change user credentials.
- **Brute-Force Rate Limiting**: 5 consecutive failed login attempts locks out the client IP/username for 10 minutes.
- **CSRF Defense**: Session-bound cryptographic CSRF tokens on all state-changing endpoints.
- **Audit Logging**: Structured security event log (`data/audit.log`) tracking logins, file uploads, deletions, renames, and traversal attempts without logging passwords.
- **Administrator Console**: Manage user accounts, role permissions, view storage usage, and inspect real-time security audit logs.

---

## 3. Installation & Quick Start

### Prerequisites
- Python 3.10+ (Windows 10 / 11)
- PC connected to local Wi-Fi or LAN

### Installation
Clone the repository and open a terminal in the project directory:
```powershell
python -m pip install -r requirements.txt
```

### Running the Server
Start the server using either:
```powershell
# Option 1: Double-click start.bat
start.bat

# Option 2: Run via PowerShell
.\start.ps1

# Option 3: Run directly with Python
python run.py

# Option 4: Print only the QR code in CMD (useful if already running)
python run.py --qr

# Option 5: Show QR codes for all active network adapters (Wi-Fi + Hotspot)
python run.py --qr-all
```

The console will display the server details along with a **scannable QR Code** directly in CMD so you can point your phone camera to open the workspace instantly:
```
======================================================================
  Server Name : Windows 11 Remote Server
  Localhost   : http://localhost:6789
  LAN IP(s)   : http://192.168.x.x:6789
  Port        : 6789
  SCAN QR CODE FROM PHONE TO OPEN PAGE DIRECTLY: [QR Code + URL]
======================================================================
```

---

## 4. How to Connect from Your Phone or Tablet

1. **Connect to Same Wi-Fi**: Ensure your phone is connected to the same Wi-Fi network or hotspot as your PC.
2. **Scan QR Code from CMD**: Open your phone's Camera app or Google Lens, scan the QR code displayed in the CMD/PowerShell window, and tap the link to open the page directly (or manually enter `http://192.168.x.x:6789` in Chrome/Safari).
3. **Sign In**:
   - **PIN / Password**: `1234` (or username `admin`)
4. **Add to Home Screen (Optional)**: For an authentic full-screen app experience, tap Chrome's menu (`⋮`) -> **Add to Home screen**.

---

## 5. Changing the Password

To change the administrator password:
1. Double-click `change_password.bat` (or run `python reset_password.py`).
2. Press Enter to select `admin`.
3. Type your new password/PIN (at least 4 characters) and press Enter.

---

## 6. Windows Firewall Troubleshooting

If your phone cannot load `http://<pc-ip>:6789`, Windows Firewall may be blocking inbound traffic.

Run this command once in **Administrator PowerShell** on your PC:
```powershell
New-NetFirewallRule -DisplayName "Windows11_FileServer_6789" -Direction Inbound -LocalPort 6789 -Protocol TCP -Action Allow
```

---

## 7. Configuration Options

You can customize server behavior by setting environment variables or creating a `.env` file (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `FILE_SERVER_NAME` | `Windows 11 Remote Server` | Displayed server name in UI |
| `FILE_SERVER_PORT` | `6789` | Listening TCP port |
| `FILE_SERVER_HOST` | `0.0.0.0` | Listening network interface |
| `FILE_SERVER_ROOTS` | *(Auto-detect)* | Semicolon-separated custom shared paths |
| `FILE_SERVER_USER` | `admin` | Default admin username |
| `FILE_SERVER_PASSWORD` | `1234` | Default admin password |
| `FILE_SERVER_MAX_ATTEMPTS`| `5` | Failed attempts before lockout |
| `FILE_SERVER_LOCKOUT_MINS`| `10` | Lockout duration in minutes |
| `FILE_SERVER_MAX_UPLOAD_MB`| `4096` | Max upload size in megabytes |

---

## 8. License

MIT License. Free to use, modify, and distribute.
