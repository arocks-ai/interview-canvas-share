from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.store.sqlalchemy_store import DatabaseStore


def test_backend_serves_frontend_static_and_spa_fallback(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<!doctype html><html><body><div id='root'>SysDesignLive</div></body></html>",
        encoding="utf-8",
    )
    (assets_dir / "app.js").write_text("console.log('sysdesign');", encoding="utf-8")
    (dist_dir / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")

    store = DatabaseStore(database_url="sqlite:///:memory:", seed=True)
    try:
        app = create_app(store=store, static_dir=dist_dir)
        with TestClient(app) as client:
            # Root serves index.html
            root = client.get("/")
            assert root.status_code == 200
            assert "text/html" in root.headers["content-type"]
            assert "SysDesignLive" in root.text

            # Built JS bundle under /assets is served directly
            asset = client.get("/assets/app.js")
            assert asset.status_code == 200
            assert "console.log('sysdesign');" in asset.text

            # Top-level static file inside dist/ is served directly
            robots = client.get("/robots.txt")
            assert robots.status_code == 200
            assert "User-agent: *" in robots.text

            # Client-side SPA route (e.g., candidate join URL) falls back to index.html
            join_page = client.get("/join/0123456789abcdef0123456789abcdef")
            assert join_page.status_code == 200
            assert "SysDesignLive" in join_page.text

            # Unknown /api/* routes return JSON 404 instead of index.html
            missing_api = client.get("/api/v1/nonexistent")
            assert missing_api.status_code == 404
            assert missing_api.json()["code"] == "NOT_FOUND"

            # Health & OpenAPI docs remain accessible
            assert client.get("/health").json() == {"status": "ok"}
            assert client.get("/docs").status_code == 200

            # Path traversal outside dist/ cannot read parent files
            secret_file = tmp_path / "secret.txt"
            secret_file.write_text("TOP_SECRET", encoding="utf-8")
            traversal = client.get("/..%2Fsecret.txt")
            assert "TOP_SECRET" not in traversal.text
    finally:
        store.dispose()


def test_backend_runs_api_only_when_static_dir_missing(tmp_path: Path) -> None:
    missing_dist = tmp_path / "does-not-exist"
    store = DatabaseStore(database_url="sqlite:///:memory:", seed=True)
    try:
        app = create_app(store=store, static_dir=missing_dist)
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            assert client.get("/").status_code == 404
    finally:
        store.dispose()
