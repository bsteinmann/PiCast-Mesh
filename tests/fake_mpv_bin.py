#!/usr/bin/env python3
"""Minimal stand-in for the ``mpv`` executable: speaks JSON IPC, plays images only.

Used by test_demo.py to run ``picastd demo`` end to end without a screen. Every command
it received is appended as a JSON line to the file named in FAKE_MPV_LOG.
"""

import asyncio
import json
import os
import sys

socket_path = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--input-ipc-server="))
log_path = os.environ["FAKE_MPV_LOG"]
playlist: list[str] = []
state = {"pos": -1, "observer": None}
writers: list[asyncio.StreamWriter] = []


def emit(event: dict) -> None:
    for writer in writers:
        writer.write(json.dumps(event).encode() + b"\n")


def set_pos(pos: int, start: bool = True) -> None:
    state["pos"] = pos
    if state["observer"] is not None:
        emit(
            {
                "event": "property-change",
                "id": state["observer"],
                "name": "playlist-pos",
                "data": pos,
            }
        )
    if start:
        asyncio.get_running_loop().call_later(0.02, emit, {"event": "playback-restart"})


def handle(command) -> tuple[str, object]:
    with open(log_path, "a") as log:
        log.write(json.dumps(command) + "\n")
    if isinstance(command, dict):
        return "success", None
    name, args = command[0], command[1:]
    if name == "observe_property":
        state["observer"] = args[0]
    elif name == "loadfile":
        if args[1] == "replace":
            playlist[:] = [args[0]]
            set_pos(0)
        else:
            playlist.append(args[0])
    elif name == "playlist-next":
        if state["pos"] + 1 >= len(playlist):
            return "error running command", None
        set_pos(state["pos"] + 1)
    elif name == "playlist-play-index":
        set_pos(int(args[0]))
    elif name == "playlist-remove":
        del playlist[int(args[0])]
        if int(args[0]) < state["pos"]:
            set_pos(state["pos"] - 1, start=False)
    elif name == "get_property":
        if args[0] == "osd-dimensions":
            return "success", {"w": 1280, "h": 720}
        return "property unavailable", None
    return "success", None


async def client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    writers.append(writer)
    while line := await reader.readline():
        request = json.loads(line)
        error, data = handle(request["command"])
        writer.write(
            json.dumps({"request_id": request["request_id"], "error": error, "data": data}).encode()
            + b"\n"
        )
        await writer.drain()


async def main() -> None:
    server = await asyncio.start_unix_server(client, path=socket_path)
    async with server:
        await server.serve_forever()


asyncio.run(main())
