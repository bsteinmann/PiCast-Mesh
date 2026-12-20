"""Entry point of the ``picastd`` service."""

from __future__ import annotations

import argparse

from picast import __version__
from picast.core.settings import Settings


def main(argv: list[str] | None = None) -> None:
    settings = Settings.from_env()
    parser = argparse.ArgumentParser(prog="picastd", description="PiCast Mesh player daemon")
    parser.add_argument("--host", default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    parser.add_argument("--version", action="version", version=f"picastd {__version__}")
    args = parser.parse_args(argv)

    import uvicorn

    uvicorn.run("picast.api.app:create_app", factory=True, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
