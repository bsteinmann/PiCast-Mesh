"""Entry point of ``picastd``.

picastd                 run the player service (default, used by systemd)
picastd demo FOLDER     M1 test: loop a folder with logo, clock and ticker
picastd diag            M1 test: measure the best mpv settings on this Pi
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from picast import __version__
from picast.core.settings import Settings


def build_parser() -> argparse.ArgumentParser:
    settings = Settings.from_env()
    parser = argparse.ArgumentParser(prog="picastd", description="PiCast Mesh player daemon")
    parser.add_argument("--version", action="version", version=f"picastd {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true")
    commands = parser.add_subparsers(dest="command")

    serve = commands.add_parser("serve", help="run the player service (default)")
    serve.add_argument("--host", default=settings.host)
    serve.add_argument("--port", type=int, default=settings.port)

    from picast.player import demo, diag

    demo.add_arguments(commands.add_parser("demo", help="M1: loop a folder of media"))
    diag.add_arguments(commands.add_parser("diag", help="M1: measure mpv settings"))
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.command == "demo":
        from picast.player import demo

        sys.exit(asyncio.run(demo.run(args)))
    if args.command == "diag":
        from picast.player import diag

        sys.exit(asyncio.run(diag.run(args)))

    import uvicorn

    settings = Settings.from_env()
    uvicorn.run(
        "picast.api.app:create_app",
        factory=True,
        host=getattr(args, "host", settings.host),
        port=getattr(args, "port", settings.port),
    )


if __name__ == "__main__":
    main()
