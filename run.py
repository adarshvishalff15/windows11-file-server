"""Server runner script for Windows 11 Remote File & Media Access Platform.

Detects active LAN IPv4 addresses, displays startup banner, prints Android
connection instructions and firewall hints, and starts the server.
"""

from pathlib import Path
import os
import socket
import sys

from config import APP_NAME, HOST, PORT, ROOTS, DEBUG


def get_local_ip_addresses() -> list[str]:
    """Discover all non-loopback IPv4 addresses assigned to network interfaces."""
    ip_list = []
    try:
        # Quick method via UDP socket probe (doesn't send packets)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        primary_ip = s.getsockname()[0]
        s.close()
        if primary_ip and not primary_ip.startswith("127."):
            ip_list.append(primary_ip)
    except Exception:
        pass

    # Extended interface discovery
    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            if not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in ip_list:
                ip_list.append(ip)
    except Exception:
        pass

    return ip_list or ["127.0.0.1"]


def run_server():
    from app import app, is_setup_needed

    ips = get_local_ip_addresses()
    primary_lan_ip = ips[0] if ips else "127.0.0.1"

    banner = rf"""
======================================================================
  __          ___           _                    __ __ 
  \ \        / (_)         | |                  /_ /_ |
   \ \  /\  / / _ _ __   __| | _____      _____  | || |
    \ \/  \/ / | | '_ \ / _` |/ _ \ \ /\ / / __| | || |
     \  /\  /  | | | | | (_| | (_) \ V  V /\__ \ | || |
      \/  \/   |_|_| |_|\__,_|\___/ \_/\_/ |___/ |_||_|
      
  REMOTE FILE & MEDIA ACCESS PLATFORM
======================================================================
  Server Name : {APP_NAME}
  Localhost   : http://localhost:{PORT}
  LAN IP(s)   : {', '.join([f'http://{ip}:{PORT}' for ip in ips])}
  Port        : {PORT}
  Environment : {'First-Run Setup Required' if is_setup_needed() else 'Ready for Login'}
----------------------------------------------------------------------
  AUTHORIZED SHARED ROOTS:
"""
    print(banner)
    for r in ROOTS:
        print(f"    [{r['id']}] {r['name']:<18} -> {r['path']}")

    print("\n----------------------------------------------------------------------")
    print("  HOW TO CONNECT FROM YOUR ANDROID PHONE:")
    print(f"  1. Ensure your phone is connected to the same Wi-Fi network.")
    print(f"  2. Open Chrome, Samsung Internet, or Firefox on your phone.")
    print(f"  3. Navigate to:  http://{primary_lan_ip}:{PORT}")
    print("  4. Sign in with default credentials (Username: admin, Password: 1234).")
    print("----------------------------------------------------------------------")
    print("  WINDOWS FIREWALL TIP:")
    print(f"  If your phone cannot load the page, run in admin PowerShell:")
    print(f"  New-NetFirewallRule -DisplayName 'FileServer_{PORT}' -Direction Inbound -LocalPort {PORT} -Protocol TCP -Action Allow")
    print("======================================================================\n")

    app.run(host=HOST, port=PORT, threaded=True, debug=DEBUG)


if __name__ == "__main__":
    run_server()
