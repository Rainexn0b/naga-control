"""Activation-free private broker: no standard service dirs, includes or host bus."""

import select
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

import pytest
from dbus_next.constants import NameFlag
from private_bus_temp_fakes import private_temp_directory

from naga_control.ipc.candidate_client import CandidateClientBus
from naga_control.ipc.candidate_service import CandidateControlInterface


class ClientBus(CandidateClientBus, Protocol):
    async def connect(self) -> "ClientBus": ...
    async def request_name(self, name: str, flags: NameFlag) -> object: ...
    async def release_name(self, name: str) -> object: ...
    def export(self, path: str, interface: CandidateControlInterface) -> None: ...
    async def wait_for_disconnect(self) -> None: ...
    def disconnect(self) -> None: ...


@pytest.fixture
def candidate_address() -> Iterator[str]:
    executable = shutil.which("dbus-daemon")
    if executable is None:
        pytest.skip("private candidate client test requires dbus-daemon")
    with private_temp_directory("naga-client-bus-") as directory:
        address = "unix:path=" + str(Path(directory) / "bus")
        config = Path(directory) / "bus.conf"
        config.write_text(
            "<busconfig><type>session</type><listen>" + address + "</listen>"
            '<auth>EXTERNAL</auth><policy context="default"><allow send_destination="*"/>'
            '<allow receive_sender="*"/><allow own="*"/></policy></busconfig>'
        )
        process = subprocess.Popen(
            [executable, "--nofork", "--print-address=1", "--config-file=" + str(config)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert process.stdout is not None
            assert select.select([process.stdout], [], [], 3)[0]
            published = process.stdout.readline().strip()
            assert published.startswith(address)
            yield published
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            if process.stdout is not None:
                process.stdout.close()
            if process.stderr is not None:
                process.stderr.close()
