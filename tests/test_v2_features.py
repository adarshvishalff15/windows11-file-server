"""Integration and unit tests for v2.0.0 features and Windows/Linux support."""

from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch
import json
import zipfile

from PIL import Image
import pytest

import app as app_mod
import config
import features_manager
import file_manager
import run


@pytest.fixture
def v2_env(tmp_path, monkeypatch):
    """Provide an isolated temporary root, shares store, and authenticated admin/readonly clients."""
    root_dir = tmp_path / "MediaRoot"
    root_dir.mkdir()
    (root_dir / "notes.txt").write_text("hello world", encoding="utf-8")

    # Create sample images and videos for Gallery & Share tests
    pics_dir = root_dir / "Photos"
    pics_dir.mkdir()
    img_buf = BytesIO()
    Image.new("RGB", (120, 90), color=(20, 110, 220)).save(img_buf, format="PNG")
    (pics_dir / "sample_photo.png").write_bytes(img_buf.getvalue())
    (pics_dir / "vacation.jpg").write_bytes(img_buf.getvalue())
    (pics_dir / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")

    fake_roots = [{
        "id": 99,
        "name": "Pictures",
        "path": root_dir,
        "type": "folder",
        "drive_type": "folder",
        "remote_name": "",
    }]

    shares_file = tmp_path / "shares.json"
    monkeypatch.setattr(features_manager, "SHARES_FILE", shares_file)
    monkeypatch.setattr(config, "ROOTS", fake_roots)
    monkeypatch.setattr(config, "get_roots", lambda force_refresh=False: fake_roots)
    monkeypatch.setattr(config, "get_root_by_id", lambda rid: fake_roots[0] if rid == 99 else None)
    monkeypatch.setattr(app_mod, "get_roots", lambda force_refresh=False: fake_roots)
    monkeypatch.setattr(app_mod, "get_root_by_id", lambda rid: fake_roots[0] if rid == 99 else None)
    monkeypatch.setattr(file_manager, "get_root_by_id", lambda rid: fake_roots[0] if rid == 99 else None)
    monkeypatch.setattr(features_manager, "get_root_by_id", lambda rid: fake_roots[0] if rid == 99 else None)

    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as client:
        with app_mod.app.app_context():
            from auth import create_user
            create_user("v2_admin", "TestPass123!", role="admin")
            create_user("v2_readonly", "TestPass123!", role="readonly")

        login_res = client.post("/api/auth/login", json={"username": "v2_admin", "password": "TestPass123!"})
        assert login_res.status_code == 200
        csrf = login_res.get_json()["csrf_token"]
        yield client, csrf, root_dir


def test_feature1_document_scanner_pdf_and_jpg(v2_env):
    client, csrf, root_dir = v2_env

    p1 = BytesIO()
    p2 = BytesIO()
    Image.new("RGB", (200, 300), color=(240, 240, 240)).save(p1, format="JPEG")
    Image.new("RGB", (200, 300), color=(210, 220, 230)).save(p2, format="PNG")
    raw1 = p1.getvalue()
    raw2 = p2.getvalue()

    res = client.post(
        "/api/scan/save",
        headers={"X-CSRF-Token": csrf},
        data={
            "root": "99",
            "dest_path": "Scanned",
            "filename": "ExamNotes",
            "format": "pdf",
            "filter": "bw",
            "rotations": json.dumps([0, 90]),
            "pages": [(BytesIO(raw1), "page1.jpg"), (BytesIO(raw2), "page2.png")],
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["page_count"] == 2
    saved_pdf = root_dir / data["saved_paths"][0]
    assert saved_pdf.is_file()
    assert saved_pdf.read_bytes().startswith(b"%PDF-")

    # Multi-page JPG export
    jpg_res = client.post(
        "/api/scan/save",
        headers={"X-CSRF-Token": csrf},
        data={
            "root": "99",
            "dest_path": "Scanned",
            "filename": "Receipts",
            "format": "jpg",
            "filter": "enhance",
            "pages": [(BytesIO(raw1), "r1.jpg"), (BytesIO(raw2), "r2.png")],
        },
        content_type="multipart/form-data",
    )
    assert jpg_res.status_code == 200
    assert len(jpg_res.get_json()["saved_paths"]) == 2

    # Traversal check
    bad = client.post(
        "/api/scan/save",
        headers={"X-CSRF-Token": csrf},
        data={"root": "99", "dest_path": "../../outside", "pages": [(BytesIO(raw1), "p.jpg")]},
        content_type="multipart/form-data",
    )
    assert bad.status_code == 403


def test_feature2_clipboard_sync_and_linux_helpers(v2_env):
    client, csrf, _ = v2_env

    res = client.post(
        "/api/clipboard",
        headers={"X-CSRF-Token": csrf},
        json={"text": "OTP: 948271", "source": "phone"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["text"] == "OTP: 948271"

    get_res = client.get("/api/clipboard")
    assert get_res.status_code == 200
    gdata = get_res.get_json()
    assert gdata["success"] is True
    assert any(item["text"] == "OTP: 948271" for item in gdata["history"])

    # Linux clipboard subprocess path verification
    with patch("features_manager.shutil.which", side_effect=lambda cmd: "/usr/bin/xclip" if cmd == "xclip" else None):
        with patch("features_manager.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="linux clip text")
            ok, txt = features_manager._linux_get_clipboard()
            assert ok is True
            assert txt == "linux clip text"
            assert features_manager._linux_set_clipboard("copied from phone") is True


def test_feature3_qr_share_links_onetime_and_folder_zip(v2_env):
    client, csrf, _ = v2_env

    # Create one-time file share
    res = client.post(
        "/api/share/create",
        headers={"X-CSRF-Token": csrf},
        json={"root": 99, "path": "notes.txt", "ttl_minutes": 30, "max_downloads": 1},
    )
    assert res.status_code == 200
    token = res.get_json()["share"]["token"]

    # QR PNG generation
    qr_res = client.get(f"/api/share/qr?token={token}")
    assert qr_res.status_code == 200
    assert qr_res.content_type == "image/png"
    assert qr_res.data.startswith(b"\x89PNG")

    # Public landing page (no auth cookie)
    with app_mod.app.test_client() as friend_client:
        page_res = friend_client.get(f"/s/{token}")
        assert page_res.status_code == 200
        assert b"notes.txt" in page_res.data

        # First download succeeds
        dl1 = friend_client.get(f"/s/{token}?dl=1")
        assert dl1.status_code == 200
        assert dl1.data == b"hello world"

        # Second download exhausted (one-time)
        dl2 = friend_client.get(f"/s/{token}?dl=1")
        assert dl2.status_code == 410

    # Folder share downloads ZIP and can be revoked
    f_res = client.post(
        "/api/share/create",
        headers={"X-CSRF-Token": csrf},
        json={"root": 99, "path": "Photos", "ttl_minutes": 60, "max_downloads": 0},
    )
    assert f_res.status_code == 200
    f_tok = f_res.get_json()["share"]["token"]

    zip_dl = client.get(f"/s/{f_tok}?dl=1")
    assert zip_dl.status_code == 200
    with zipfile.ZipFile(BytesIO(zip_dl.data), "r") as zf:
        names = zf.namelist()
        assert any("sample_photo.png" in n for n in names)

    rev = client.post("/api/share/revoke", headers={"X-CSRF-Token": csrf}, json={"token": f_tok})
    assert rev.status_code == 200
    assert client.get(f"/s/{f_tok}").status_code == 410


def test_feature4_live_gallery_feed(v2_env):
    client, _, _ = v2_env

    res = client.get("/api/gallery?type=all")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["total_images"] == 2
    assert data["total_videos"] == 1
    assert len(data["items"]) == 3

    photos = client.get("/api/gallery?type=image").get_json()
    assert len(photos["items"]) == 2
    assert all(i["category"] == "image" for i in photos["items"])

    search = client.get("/api/gallery?search=vacation").get_json()
    assert len(search["items"]) == 1
    assert search["items"][0]["name"] == "vacation.jpg"


def test_feature5_text_editor_save_and_permissions(v2_env):
    client, csrf, root_dir = v2_env

    res = client.post(
        "/api/preview/text/save",
        headers={"X-CSRF-Token": csrf},
        json={"root": 99, "path": "notes.txt", "content": "updated content line 1\nline 2"},
    )
    assert res.status_code == 200
    assert res.get_json()["success"] is True
    assert (root_dir / "notes.txt").read_text(encoding="utf-8") == "updated content line 1\nline 2"

    # Reject non-text binary edits
    bad_ext = client.post(
        "/api/preview/text/save",
        headers={"X-CSRF-Token": csrf},
        json={"root": 99, "path": "Photos/sample_photo.png", "content": "hack"},
    )
    assert bad_ext.status_code == 400

    # Readonly user cannot save text files
    ro_login = client.post("/api/auth/login", json={"username": "v2_readonly", "password": "TestPass123!"})
    ro_csrf = ro_login.get_json()["csrf_token"]
    ro_res = client.post(
        "/api/preview/text/save",
        headers={"X-CSRF-Token": ro_csrf},
        json={"root": 99, "path": "notes.txt", "content": "blocked"},
    )
    assert ro_res.status_code == 403


def test_linux_xdg_and_wallpaper_uri_helpers(tmp_path):
    """Verify Linux XDG user-dirs parsing and file:// wallpaper URI resolution."""
    docs = tmp_path / "MyDocs"
    docs.mkdir()
    cfg_dir = tmp_path / ".config"
    cfg_dir.mkdir()
    (cfg_dir / "user-dirs.dirs").write_text('XDG_DOCUMENTS_DIR="$HOME/MyDocs"\n', encoding="utf-8")

    parsed = config._parse_linux_xdg_user_dirs(tmp_path)
    assert parsed["XDG_DOCUMENTS_DIR"] == docs

    wp = tmp_path / "wall paper.png"
    wp.write_bytes(b"fake")
    resolved = config._resolve_wallpaper_uri(f"'{wp.as_uri()}'")
    assert resolved == wp
