"""Tests for CMD QR code connection scanner and LAN IP discovery in run.py."""

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import run


def test_render_terminal_qr_unicode_and_ascii_fallback():
    """Verify QR code renders uniformly with Unicode blocks and pure ASCII fallback."""
    with patch.object(run, "_can_encode_blocks", return_value=True):
        lines = run.render_terminal_qr("http://192.168.1.25:6789")
        assert len(lines) > 10
        widths = {len(line) for line in lines}
        assert len(widths) == 1
        assert any("█" in line for line in lines)
        assert "\xa0" not in "".join(lines)

    with patch.object(run, "_can_encode_blocks", return_value=False):
        ascii_lines = run.render_terminal_qr("http://192.168.1.25:6789")
        assert len(ascii_lines) > 20
        widths = {len(line) for line in ascii_lines}
        assert len(widths) == 1
        assert all(set(line) <= {"#", " "} for line in ascii_lines)


def test_format_qr_connection_panel_layouts():
    """Verify wide side-by-side and narrow stacked layouts plus credential hints."""
    url = "http://192.168.1.25:6789"
    wide = run.format_qr_connection_panel(
        url,
        extra_urls=["http://192.168.137.1:6789"],
        setup_needed=False,
        default_creds_active=True,
        term_width=100,
    )
    assert "SCAN QR CODE FROM PHONE TO OPEN PAGE DIRECTLY:" in wide
    assert url in wide
    assert "Default: admin  /  Pass: 1234" in wide
    assert "Other LAN URLs:" in wide
    assert "http://192.168.137.1:6789" in wide
    assert any("█" in line and "URL    :" in line for line in wide.splitlines())

    narrow = run.format_qr_connection_panel(
        url,
        setup_needed=True,
        default_creds_active=False,
        term_width=40,
    )
    assert "Setup  : Complete wizard on phone" in narrow
    assert not any("█" in line and "URL    :" in line for line in narrow.splitlines())

    custom_creds = run.format_qr_connection_panel(
        url,
        setup_needed=False,
        default_creds_active=False,
        term_width=100,
    )
    assert "Login  : Enter your account credentials" in custom_creds


def test_ip_priority_prefers_lan_over_virtual_adapters():
    """Verify VirtualBox and link-local adapters rank behind real LAN and Hotspot IPs."""
    candidates = ["192.168.56.1", "169.254.10.5", "192.168.137.1", "10.31.116.144"]
    ordered = sorted(candidates, key=run._ip_priority)
    assert ordered[0] == "10.31.116.144"
    assert ordered[1] == "192.168.137.1"
    assert ordered[-1] in ("192.168.56.1", "169.254.10.5")


def test_cli_qr_flag_runs_cleanly():
    """Verify `python run.py --qr` prints the scanner panel and exits cleanly."""
    repo_root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, "run.py", "--qr"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert proc.returncode == 0
    assert "SCAN QR CODE FROM PHONE TO OPEN PAGE DIRECTLY:" in proc.stdout
    assert "http://" in proc.stdout
