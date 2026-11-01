"""Borrowed USB monitor registrations never enumerate or open input nodes."""

from types import SimpleNamespace

import pytest
from candidate_lifecycle_fakes import FakeReaderLoop, FakeUsbMonitor
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors

from naga_control.adapters.evdev import candidate_usb_fence as module
from naga_control.adapters.evdev.discovery import UdevDevice
from naga_control.domain.candidate_lifecycle import CandidateWatchError


async def test_usb_events_only_fence_with_bounded_nonblocking_drain_and_no_initial_inventory() -> (
    None
):
    monitor, loop = FakeUsbMonitor(), FakeReaderLoop()
    changes: list[str] = []
    fence = module.CandidateUsbFence(
        monitor,
        invalidate=lambda: changes.append("event"),
        lost=lambda: changes.append("lost"),
        loop=loop,
    )
    assert not monitor.calls
    await fence.start()
    assert monitor.calls == ["filter", "start"] and changes == [] and monitor.polls == 0
    monitor.events = [object() for _ in range(70)]
    loop.emit()
    assert len(changes) == 32 and monitor.polls == 32 and len(monitor.events) == 38
    loop.emit()
    loop.emit()
    assert len(changes) == 70 and not monitor.events
    monitor.fd = 99
    await fence.stop()
    await fence.stop()
    assert loop.removed == [73]
    loop.emit()  # Retired callback cannot poll, even after fd reuse.
    assert len(changes) == 70


async def test_poll_failure_fences_and_notifies_host_stop_without_raw_callback_exception() -> None:
    monitor, loop = FakeUsbMonitor(), FakeReaderLoop()
    changes: list[str] = []
    fence = module.CandidateUsbFence(
        monitor,
        invalidate=lambda: changes.append("invalidate"),
        lost=lambda: changes.append("lost"),
        loop=loop,
    )
    await fence.start()
    monitor.poll_error = OSError("NAGATEST /sys/private")
    loop.emit()
    loop.emit()
    assert changes == ["invalidate", "lost"]
    await fence.stop()


async def test_invalidation_callback_failure_still_notifies_loss_without_raw_payload() -> None:
    monitor, loop = FakeUsbMonitor(), FakeReaderLoop()
    losses: list[bool] = []

    def broken() -> None:
        raise RuntimeError("NAGATEST /sys/private callback")

    fence = module.CandidateUsbFence(
        monitor, invalidate=broken, lost=lambda: losses.append(True), loop=loop
    )
    await fence.start()
    monitor.events = [object()]
    loop.emit()
    assert losses == [True]
    await fence.stop()


async def test_partial_reader_registration_failure_is_still_owned_and_removed() -> None:
    monitor, loop = FakeUsbMonitor(), FakeReaderLoop()
    loop.add_error = RuntimeError("synthetic partial add")
    fence = module.CandidateUsbFence(monitor, invalidate=lambda: None, lost=lambda: None, loop=loop)
    with pytest.raises(CandidateWatchError):
        await fence.start()
    await fence.stop()
    assert loop.removed == [73]


async def test_failed_reader_removal_is_cached_without_retry_or_fresh_fd_removal() -> None:
    monitor, loop = FakeUsbMonitor(), FakeReaderLoop()
    fence = module.CandidateUsbFence(monitor, invalidate=lambda: None, lost=lambda: None, loop=loop)
    await fence.start()
    loop.remove_error = RuntimeError("NAGATEST /sys/private reader")
    with pytest.raises(CandidateWatchError) as first:
        await fence.stop()
    monitor.fd = 99
    with pytest.raises(CandidateWatchError) as second:
        await fence.stop()
    assert first.value is second.value and loop.removed == [73]


def test_explicit_monitor_factory_uses_udev_source_without_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monitor = FakeUsbMonitor()

    class Context:
        def list_devices(self, **kwargs: str) -> tuple[UdevDevice, ...]:
            raise AssertionError("monitor creation must not enumerate")

    context = Context()

    class Factory:
        def from_netlink(self, supplied: object, source: str = "udev") -> FakeUsbMonitor:
            assert supplied is context and source == "udev"
            calls.append(source)
            return monitor

    def imported(_name: str) -> SimpleNamespace:
        return SimpleNamespace(Monitor=Factory())

    monkeypatch.setattr(module, "import_module", imported)
    assert module.create_candidate_usb_monitor(context) is monitor
    assert calls == ["udev"] and not monitor.calls
