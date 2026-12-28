"""Bluetooth metadata enriches only an absent snapshot, using synthetic inputs."""

import asyncio
import json
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest
from dbus_next.errors import DBusError
from test_ipc_readiness import Service, assert_unavailable, invoke

from naga_control.diagnostics.bluetooth import Finding, scan
from naga_control.ipc.service import NagaControlInterface
from naga_control.service.bluetooth_hint import BluetoothHint


async def snapshot(interface: NagaControlInterface) -> dict[str, object]:
    document = await invoke(interface, "GetSnapshot")
    assert isinstance(document, str)
    return json.loads(document)


async def test_metadata_is_optional_redacted_and_never_a_transport(tmp_path: Path) -> None:
    root = tmp_path / "sys"
    bus = root / "bus/hid/devices"
    bus.mkdir(parents=True)
    device = root / "devices/virtual/misc/uhid/0005:068E:00E9.0001"
    device.mkdir(parents=True)
    (device / "uevent").write_bytes(b"HID_UNIQ=PRIVATE\nHID_ID=0005:0000068E:000000E9\n")
    link = bus / device.name
    link.symlink_to(device)
    service = Service(initialized=True)
    service.state.update(transport=None, mode_ready=False, observed={})
    original = dict(service.state)
    interface = NagaControlInterface(service)
    interface.bluetooth_hint = BluetoothHint(lambda: scan(root) is Finding.CANDIDATE)
    assert await snapshot(interface) == {**original, "bluetooth_candidate": True}
    assert service.state == original
    assert json.loads(interface.snapshot_document()) == original
    second = bus / "0005:068E:00E9.0002"
    second.symlink_to(device)
    assert await snapshot(interface) == original
    second.unlink()
    link.unlink()
    assert await snapshot(interface) == original


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("status", "available"),
        ("status", "transport_conflict"),
        ("status", "multiple_device_conflict"),
        ("status", "unsupported"),
        ("status", "unavailable"),
        ("transport", "wired"),
        ("transport", "hyperspeed"),
        ("error", "hardware failed"),
        ("error_code", "matching_device_not_found"),
        ("generation", True),
    ],
)
async def test_no_probe_on_usb_or_errors(field: str, value: object) -> None:
    service = Service(initialized=True)
    service.state[field] = value
    probe = Mock(return_value=True)
    interface = NagaControlInterface(service)
    interface.bluetooth_hint = BluetoothHint(probe)
    assert await snapshot(interface) == service.state
    probe.assert_not_called()


async def test_probe_failure_never_breaks_snapshot_or_logs_paths(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = Service(initialized=True)
    interface = NagaControlInterface(service)
    probe = Mock(side_effect=[PermissionError("/sys/PRIVATE"), "PRIVATE", True])
    interface.bluetooth_hint = BluetoothHint(probe)
    assert await snapshot(interface) == service.state
    assert await snapshot(interface) == service.state
    assert (await snapshot(interface))["bluetooth_candidate"] is True
    assert "PRIVATE" not in caplog.text


class HeldProbe:
    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.entered = asyncio.Event()
        self.release = threading.Event()
        self.calls = 0

    def __call__(self) -> bool:
        self.calls += 1
        self.loop.call_soon_threadsafe(self.entered.set)
        return self.release.wait(timeout=3)


@pytest.mark.parametrize("transition", ["wired", "new-generation", "shutdown"])
async def test_late_hint_cannot_override_usb_generation_or_shutdown(transition: str) -> None:
    service = Service(initialized=True)
    probe = HeldProbe()
    interface = NagaControlInterface(service)
    interface.bluetooth_hint = BluetoothHint(probe, timeout=2)
    request = asyncio.create_task(snapshot(interface))
    try:
        await asyncio.wait_for(probe.entered.wait(), 1)
        if transition == "shutdown":
            interface.mark_unavailable()
        elif transition == "wired":
            service.state.update(status="available", transport="wired")
        else:
            service.state.update(generation=1)
            assert await snapshot(interface) == service.state
    finally:
        probe.release.set()
    if transition == "shutdown":
        with pytest.raises(DBusError) as raised:
            await request
        assert_unavailable(raised.value)
        assert len(service.calls) == 1
    else:
        assert await request == service.state
    assert probe.calls == 1


async def test_cancelled_waiter_does_not_cancel_shared_read_or_block_release() -> None:
    service = Service(initialized=True)
    probe = HeldProbe()
    interface = NagaControlInterface(service)
    interface.bluetooth_hint = BluetoothHint(probe, timeout=2)
    first = asyncio.create_task(snapshot(interface))
    try:
        await asyncio.wait_for(probe.entered.wait(), 1)
        second = asyncio.create_task(snapshot(interface))
        await asyncio.sleep(0)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        await invoke(interface, "ReleaseAll")
        assert service.calls[-1] == ("ReleaseAll", ())
    finally:
        probe.release.set()
    assert (await second)["bluetooth_candidate"] is True
    assert probe.calls == 1


async def test_timed_out_read_does_not_queue_more_work() -> None:
    service = Service(initialized=True)
    probe = HeldProbe()
    interface = NagaControlInterface(service)
    interface.bluetooth_hint = BluetoothHint(probe, timeout=0.05)
    try:
        async with asyncio.timeout(1):
            assert await snapshot(interface) == service.state
            await probe.entered.wait()
            assert await snapshot(interface) == service.state
            assert probe.calls == 1
    finally:
        probe.release.set()
