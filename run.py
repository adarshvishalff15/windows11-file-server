"""Server runner script for Windows 11 Remote File & Media Access Platform.

Detects active LAN IPv4 addresses, displays startup banner with a scannable
terminal QR code for instant phone access, prints firewall hints, and starts
the Flask server.
"""

import argparse
import io
import os
import re
import shutil
import socket
import subprocess
import sys

from config import APP_NAME, APP_VERSION, HOST, HOST_OS, PORT, ROOTS, DEBUG


def _configure_console_encoding() -> None:
    """Ensure stdout supports UTF-8 block characters on Windows CMD/PowerShell."""
    if os.name == "nt" and sys.stdout.isatty():
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:
            pass
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _can_encode_blocks() -> bool:
    """Return True if the active stdout encoding can represent Unicode QR blocks."""
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        "█▀▄".encode(enc)
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def _ip_priority(ip: str) -> tuple[int, str]:
    """Order candidate LAN IPs so real Wi-Fi/Ethernet comes before virtual adapters."""
    if ip.startswith("192.168.56.") or ip.startswith("169.254."):
        return (3, ip)
    if ip == "192.168.137.1":
        return (1, ip)
    if ip.startswith("172."):
        second_octet = int(ip.split(".")[1]) if ip.split(".")[1].isdigit() else 0
        if 16 <= second_octet <= 31:
            return (2, ip)
    if ip.startswith("192.168.") or ip.startswith("10."):
        return (0, ip)
    return (2, ip)


def get_local_ip_addresses() -> list[str]:
    """Discover all non-loopback IPv4 addresses assigned to network interfaces."""
    ip_list: list[str] = []

    # Probe active default route via UDP socket (no actual packets transmitted)
    for probe_target in ("8.8.8.8", "192.168.1.1", "10.255.255.255"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect((probe_target, 80))
            primary_ip = s.getsockname()[0]
            s.close()
            if (
                primary_ip
                and not primary_ip.startswith("127.")
                and not primary_ip.startswith("169.254.")
                and primary_ip not in ip_list
            ):
                ip_list.append(primary_ip)
                break
        except Exception:
            pass

    # Extended interface discovery sorted by real LAN likelihood
    extra_ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            if (
                not ip.startswith("127.")
                and not ip.startswith("169.254.")
                and ip not in ip_list
                and ip not in extra_ips
            ):
                extra_ips.append(ip)
    except Exception:
        pass

    # On Linux, /etc/hosts often maps hostname to 127.0.1.1, so also query ip/hostname -I
    if os.name != "nt":
        for cmd in (["hostname", "-I"], ["ip", "-4", "-o", "addr", "show"]):
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=1.5)
                if res.returncode == 0 and res.stdout:
                    for token in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", res.stdout):
                        if (
                            not token.startswith("127.")
                            and not token.startswith("169.254.")
                            and token not in ip_list
                            and token not in extra_ips
                        ):
                            extra_ips.append(token)
                    if extra_ips:
                        break
            except Exception:
                pass

    extra_ips.sort(key=_ip_priority)
    ip_list.extend(extra_ips)
    return ip_list or ["127.0.0.1"]


def render_terminal_qr(url: str, border: int = 3) -> list[str]:
    """Render a scannable QR code for the given URL as terminal text lines."""
    try:
        import qrcode
    except ImportError:
        return []

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=1,
        border=border,
    )
    qr.add_data(url)
    qr.make(fit=True)

    if _can_encode_blocks():
        buf = io.StringIO()
        qr.print_ascii(out=buf, invert=True)
        return [line.replace("\xa0", " ") for line in buf.getvalue().splitlines()]

    # Pure ASCII fallback when terminal encoding lacks Unicode block chars
    matrix = qr.get_matrix()
    return [
        "".join("  " if cell else "##" for cell in row)
        for row in matrix
    ]


def format_qr_connection_panel(
    primary_url: str,
    extra_urls: list[str] | None = None,
    setup_needed: bool = False,
    default_creds_active: bool = True,
    term_width: int | None = None,
) -> str:
    """Format the phone connection instructions alongside a scannable CMD QR code."""
    qr_lines = render_terminal_qr(primary_url)
    if term_width is None:
        term_width = shutil.get_terminal_size((80, 25)).columns

    if setup_needed:
        cred_line = "Setup  : Complete wizard on phone"
    elif default_creds_active:
        cred_line = "Default: admin  /  Pass: 1234"
    else:
        cred_line = "Login  : Enter your account credentials"

    info_lines = [
        f"URL    : {primary_url}",
        cred_line,
        "",
        "How to open on your phone:",
        "1. Connect to same Wi-Fi / Hotspot",
        "2. Open Phone Camera / Google Lens",
        "3. Point at this QR & tap the link",
    ]
    if extra_urls:
        info_lines.append("")
        info_lines.append("Other LAN URLs:")
        for u in extra_urls[:3]:
            info_lines.append(f"  - {u}")

    header = "  SCAN QR CODE FROM PHONE TO OPEN PAGE DIRECTLY:"
    lines_out = [header, ""]

    if not qr_lines:
        for line in info_lines:
            lines_out.append(f"  {line}" if line else "")
        lines_out.append("  (Install 'qrcode' package to show terminal QR: pip install qrcode)")
        return "\n".join(lines_out)

    qr_width = max(len(l) for l in qr_lines)
    max_info_width = max((len(l) for l in info_lines), default=0)
    side_by_side_width = 2 + qr_width + 4 + max_info_width

    if term_width >= side_by_side_width:
        total_rows = max(len(qr_lines), len(info_lines))
        for idx in range(total_rows):
            qr_part = qr_lines[idx] if idx < len(qr_lines) else (" " * qr_width)
            info_part = info_lines[idx] if idx < len(info_lines) else ""
            if info_part:
                lines_out.append(f"  {qr_part}    {info_part}")
            else:
                lines_out.append(f"  {qr_part}")
    else:
        for qr_line in qr_lines:
            lines_out.append(f"  {qr_line}")
        lines_out.append("")
        for info_line in info_lines:
            lines_out.append(f"  {info_line}" if info_line else "")

    return "\n".join(lines_out)


def _is_default_admin_active() -> bool:
    """Check if the default admin/1234 credentials are still active."""
    try:
        from auth import authenticate
        ok, _, _ = authenticate("admin", "1234")
        return ok
    except Exception:
        return False


def print_qr_codes(
    ips: list[str],
    port: int,
    show_all: bool = False,
    setup_needed: bool = False,
    default_creds_active: bool = True,
) -> None:
    """Print CMD QR code(s) for connecting from mobile devices."""
    urls = [f"http://{ip}:{port}" for ip in ips]
    primary_url = urls[0]
    extra_urls = urls[1:]

    if show_all and len(urls) > 1:
        for idx, url in enumerate(urls, start=1):
            label = "Primary LAN" if idx == 1 else f"Interface #{idx}"
            print(f"\n  [{label}] {url}")
            print(
                format_qr_connection_panel(
                    url,
                    setup_needed=setup_needed,
                    default_creds_active=default_creds_active,
                )
            )
            print("----------------------------------------------------------------------")
    else:
        print(
            format_qr_connection_panel(
                primary_url,
                extra_urls=extra_urls,
                setup_needed=setup_needed,
                default_creds_active=default_creds_active,
            )
        )


def run_server(show_all_qr: bool = False):
    _configure_console_encoding()
    from app import app, is_setup_needed

    ips = get_local_ip_addresses()
    setup_needed = is_setup_needed()
    default_creds_active = False if setup_needed else _is_default_admin_active()

    banner = rf"""
======================================================================
  __          ___           _                    __ __ 
  \ \        / (_)         | |                  /_ /_ |
   \ \  /\  / / _ _ __   __| | _____      _____  | || |
    \ \/  \/ / | | '_ \ / _` |/ _ \ \ /\ / / __| | || |
     \  /\  /  | | | | | (_| | (_) \ V  V /\__ \ | || |
      \/  \/   |_|_| |_|\__,_|\___/ \_/\_/ |___/ |_||_|
      
  REMOTE FILE & MEDIA ACCESS PLATFORM  (v{APP_VERSION})
======================================================================
  Server Name : {APP_NAME}
  Host OS     : {HOST_OS}
  Localhost   : http://localhost:{PORT}
  LAN IP(s)   : {', '.join([f'http://{ip}:{PORT}' for ip in ips])}
  Port        : {PORT}
  Environment : {'First-Run Setup Required' if setup_needed else 'Ready for Login'}
----------------------------------------------------------------------
  AUTHORIZED SHARED ROOTS:
"""
    print(banner)
    for r in ROOTS:
        print(f"    [{r['id']}] {r['name']:<18} -> {r['path']}")

    print("\n----------------------------------------------------------------------")
    if os.name == "nt":
        print("  WINDOWS FIREWALL TIP:")
        print("  If your phone cannot load the page, run in admin PowerShell:")
        print(f"  New-NetFirewallRule -DisplayName 'FileServer_{PORT}' -Direction Inbound -LocalPort {PORT} -Protocol TCP -Action Allow")
    else:
        print("  LINUX FIREWALL TIP:")
        print(f"  If your phone cannot load the page, allow port {PORT}/tcp:")
        print(f"  sudo ufw allow {PORT}/tcp   (or firewall-cmd --add-port={PORT}/tcp --permanent)")
    print("----------------------------------------------------------------------")
    print_qr_codes(
        ips,
        PORT,
        show_all=show_all_qr,
        setup_needed=setup_needed,
        default_creds_active=default_creds_active,
    )
    if len(ips) > 1 and not show_all_qr:
        print("  Tip: Run 'python run.py --qr-all' for QR codes of all adapters.")
    print("======================================================================\n")

    app.run(host=HOST, port=PORT, threaded=True, debug=DEBUG)


def main():
    parser = argparse.ArgumentParser(description="Windows 11 Remote File & Media Access Platform")
    parser.add_argument("--qr", action="store_true", help="Display the phone connection QR code(s) in CMD and exit.")
    parser.add_argument("--qr-all", action="store_true", help="Display QR codes for all detected network interfaces.")
    args = parser.parse_args()

    if args.qr:
        _configure_console_encoding()
        from app import is_setup_needed
        ips = get_local_ip_addresses()
        setup_needed = is_setup_needed()
        default_creds_active = False if setup_needed else _is_default_admin_active()
        print("\n======================================================================")
        print_qr_codes(
            ips,
            PORT,
            show_all=args.qr_all,
            setup_needed=setup_needed,
            default_creds_active=default_creds_active,
        )
        print("======================================================================\n")
        return

    run_server(show_all_qr=args.qr_all)


if __name__ == "__main__":
    main()
