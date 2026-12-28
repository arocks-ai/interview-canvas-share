from __future__ import annotations

import argparse
import os
import sys


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the SysDesignLive FastAPI backend.")
    parser.add_argument(
        "--env-file",
        default=os.environ.get("ENV_FILE", ".env"),
        help="Env file name under backend/ (default: .env or $ENV_FILE).",
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0).")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000).")
    parser.add_argument(
        "--no-reload",
        action="store_true",
        help="Disable auto-reload (recommended for production).",
    )
    return parser.parse_args()


if __name__ == "__main__":
    import uvicorn

    args = _parse_args()
    os.environ["ENV_FILE"] = args.env_file

    try:
        from app.config import load_env_file

        env_path = load_env_file(args.env_file, override=False)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        reload=not args.no_reload,
        env_file=str(env_path),
    )
else:
    from app.main import app, create_app

    __all__ = ["app", "create_app"]
