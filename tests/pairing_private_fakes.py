"""Explicit opt-in actual producer source fixture on a private activation-free broker."""

import asyncio
import json
import os
from pathlib import Path
from typing import cast

from dbus_next.constants import MessageFlag, MessageType
from dbus_next.message import Message

from naga_control.ipc.candidate_native_bus import CandidateNativeBuses, NativeCandidateBus

SCRIPT = """
import json
from pylib.tests.integration_tests.dock_pairing_fixture import run_pairing_fixture
class Ready:
    def send(self, value):
        print('PAIRING:' + json.dumps(value), flush=True)
    def close(self):
        pass
run_pairing_fixture(Ready())
"""


class Producer:
    def __init__(self, source: Path, address: str, temporary: Path) -> None:
        self.source, self.address = source, address
        self.temporary = temporary
        self.native = CandidateNativeBuses(address=address, candidate=True)
        self.bus: NativeCandidateBus | None = None
        self.process: asyncio.subprocess.Process | None = None
        self.owner = ""

    async def start(self) -> None:
        self.process = await asyncio.create_subprocess_exec(
            "/usr/bin/python3",
            "-c",
            SCRIPT,
            cwd=self.source,
            env={
                **os.environ,
                "DBUS_SESSION_BUS_ADDRESS": self.address,
                "PYTHONPATH": os.pathsep.join(
                    str(self.source / name) for name in ("daemon", "pylib", ".")
                ),
                "PYTHONDONTWRITEBYTECODE": "1",
                "OPENRAZER_FAKE_TEST_BUS": "1",
                "TMPDIR": str(self.temporary),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        message = await self.notice()
        assert isinstance(message, dict), message
        self.owner = cast(dict[str, str], message)["owner"]
        self.bus = await self.native.connect(self.address)

    async def notice(self) -> object:
        assert self.process is not None and self.process.stdout is not None
        async with asyncio.timeout(12):
            while line := await self.process.stdout.readline():
                if line.startswith(b"PAIRING:"):
                    return cast(object, json.loads(line[len(b"PAIRING:") :]))
        raise AssertionError("Producer fixture did not return its startup/hold receipt")

    async def call(self, member: str) -> list[object]:
        assert self.bus is not None
        async with asyncio.timeout(4):
            reply = await self.bus.call(
                Message(
                    destination=self.owner,
                    path="/test/pairing",
                    interface="test.pairing",
                    member=member,
                    flags=MessageFlag.NO_AUTOSTART,
                )
            )
        assert reply is not None and reply.message_type == MessageType.METHOD_RETURN
        return cast(list[object], reply.body)

    async def calls(self) -> list[str]:
        return cast(list[str], (await self.call("callsMade"))[0])

    async def close(self) -> None:
        process = self.process
        try:
            if process is not None and process.returncode is None:
                if self.bus is not None:
                    await self.call("quit")
                await asyncio.wait_for(process.wait(), 12)
            if process is not None:
                assert process.stderr is not None
                error = await process.stderr.read()
                assert process.returncode == 0, error.decode(errors="replace")
        finally:
            if self.bus is not None:
                self.bus.disconnect()
                await self.bus.wait_for_disconnect()
            await self.native.close()
            if process is not None and process.returncode is None:
                process.terminate()
                await process.wait()
                raise AssertionError("Fake producer required forced termination")
