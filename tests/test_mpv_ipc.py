import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from picast.player.mpv_ipc import MpvError, MpvIpc


async def serve(path: Path, replies: dict[str, dict[str, Any]], events: list[dict[str, Any]]):
    """Fake mpv: answers commands from ``replies`` (by command name) and pushes ``events``."""

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        for event in events:
            writer.write(json.dumps(event).encode() + b"\n")
        while line := await reader.readline():
            request = json.loads(line)
            reply = {"error": "success", **replies.get(request["command"][0], {})}
            reply["request_id"] = request["request_id"]
            writer.write(json.dumps(reply).encode() + b"\n")
            await writer.drain()
        writer.close()

    return await asyncio.start_unix_server(handle, path=str(path))


def test_commands_and_events(tmp_path: Path) -> None:
    socket_path = tmp_path / "mpv.sock"
    received: list[dict[str, Any]] = []

    async def scenario() -> None:
        server = await serve(
            socket_path,
            {"get_property": {"data": 42}, "bogus": {"error": "invalid parameter"}},
            [{"event": "idle"}],
        )
        async with server:
            client = MpvIpc(socket_path, on_event=received.append)
            await client.connect()
            assert await client.get_property("volume") == 42
            await client.loadfile("/tmp/a.png", "append-play")
            with pytest.raises(MpvError, match="invalid parameter"):
                await client.command("bogus")
            await client.close()

    asyncio.run(scenario())
    assert received == [{"event": "idle"}]


def test_connect_fails_when_mpv_never_appears(tmp_path: Path) -> None:
    async def scenario() -> None:
        client = MpvIpc(tmp_path / "missing.sock")
        with pytest.raises(MpvError):
            await client.connect(attempts=2, delay=0.01)

    asyncio.run(scenario())


def test_command_before_connect_fails(tmp_path: Path) -> None:
    async def scenario() -> None:
        with pytest.raises(MpvError, match="not connected"):
            await MpvIpc(tmp_path / "x.sock").command("get_property", "volume")

    asyncio.run(scenario())
