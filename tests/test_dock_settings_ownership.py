"""Owned blocking calls cannot resurrect a retired candidate binding."""

import asyncio
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

import pytest
from dock_settings_fakes import PARENT, Client, Factory, Manager

from naga_control.adapters.openrazer.dock_polling import (
    DockPollingBackend,
    DockSettingsUnavailableError,
    StaleDockRegistrationError,
)
from naga_control.domain.dock_settings import DockPollingSnapshot


def test_invalidate_during_metadata_recheck_fences_the_write_before_native_io() -> None:
    client = Client()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    client.on_metadata = backend.invalidate
    with pytest.raises(StaleDockRegistrationError):
        backend.write_polling(8000)
    assert client.handle.calls == []
    assert backend.snapshot.status == "unavailable"


@pytest.mark.parametrize("close", [False, True])
@pytest.mark.parametrize("method", ["read", "state", "write", "restore"])
@pytest.mark.parametrize("fails", [False, True])
def test_retirement_of_inflight_work_never_publishes_late_success_or_failure(
    close: bool,
    method: str,
    fails: bool,
) -> None:
    entered, release = threading.Event(), threading.Event()
    client = Client()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    client.handle.response.update(requested=(8000,), revision=1, pending=True)

    def block(current: str) -> None:
        if current != method:
            return
        entered.set()
        assert release.wait(5)
        if fails:
            raise RuntimeError("NAGATEST /sys/devices/usb/test-dock private late failure")

    client.handle.on_call = block
    results: list[DockPollingSnapshot] = []
    errors: list[Exception] = []

    operation = {
        "read": backend.read_polling,
        "state": backend.get_polling_state,
        "write": lambda: backend.write_polling(8000),
        "restore": backend.restore_polling,
    }[method]

    def run() -> None:
        try:
            results.append(operation())
        except Exception as error:
            errors.append(error)

    worker = threading.Thread(target=run)
    worker.start()
    try:
        assert entered.wait(3)
        if close:
            backend.close()
        else:
            backend.invalidate()
        retired = backend.snapshot
        assert retired.polling is None
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert results == [] and len(errors) == 1
    assert isinstance(errors[0], StaleDockRegistrationError)
    public_traceback = "".join(traceback.format_exception(errors[0]))
    assert "NAGATEST" not in public_traceback and "/sys/" not in public_traceback
    assert "private late failure" not in public_traceback
    assert backend.snapshot is retired


def test_identical_metadata_on_a_replacement_client_does_not_accept_old_completion() -> None:
    entered, release = threading.Event(), threading.Event()
    old, new = Client(), Client()
    factory = Factory(old)
    backend = DockPollingBackend(factory)
    first = backend.rescan((PARENT,))

    def block(_method: str) -> None:
        entered.set()
        assert release.wait(5)

    old.handle.on_call = block
    errors: list[Exception] = []

    def read() -> None:
        try:
            backend.read_polling()
        except Exception as error:
            errors.append(error)

    worker = threading.Thread(target=read)
    worker.start()
    try:
        assert entered.wait(3)
        backend.invalidate()
        factory.clients = (new,)
        current = backend.rescan((PARENT,))
        assert current.generation > first.generation
        assert current.registration_generation == first.registration_generation
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert len(errors) == 1 and isinstance(errors[0], StaleDockRegistrationError)
    assert backend.snapshot is current
    assert backend.read_polling().polling is not None
    assert new.handle.calls == [("read", "mouse_poll_rate", ())]


@pytest.mark.parametrize("phase", ["metadata", "handle", "rates"])
def test_selection_rechecks_retirement_between_native_queries(phase: str) -> None:
    client = Client()
    backend = DockPollingBackend(Factory(client))
    if phase == "metadata":
        client.on_metadata = backend.invalidate
    elif phase == "handle":
        client.on_handle = backend.invalidate
    else:
        client.on_rates = backend.invalidate
    with pytest.raises(StaleDockRegistrationError):
        backend.rescan((PARENT,))
    assert backend.snapshot.status == "unavailable"
    assert client.metadata_reads == 1
    assert client.handle_reads == (0 if phase == "metadata" else 1)
    assert client.handle.calls == []


@pytest.mark.parametrize("fails", [False, True])
def test_slow_rescan_cannot_replace_a_newer_explicit_rescan(fails: bool) -> None:
    entered, release = threading.Event(), threading.Event()
    first, second = Client(), Client()
    calls = 0

    def factory() -> Manager:
        nonlocal calls
        calls += 1
        if calls == 1:
            entered.set()
            assert release.wait(5)
            if fails:
                raise RuntimeError("private late manager failure")
            return Manager((first,))
        return Manager((second,))

    backend = DockPollingBackend(factory)
    errors: list[Exception] = []

    def rescan() -> None:
        try:
            backend.rescan((PARENT,))
        except Exception as error:
            errors.append(error)

    worker = threading.Thread(target=rescan)
    worker.start()
    try:
        assert entered.wait(3)
        current = backend.rescan((PARENT,))
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert len(errors) == 1 and isinstance(errors[0], StaleDockRegistrationError)
    assert backend.snapshot is current
    assert first.metadata_reads == first.handle_reads == 0


@pytest.mark.parametrize("has_intent", [False, True])
def test_invalidation_between_restore_probe_and_restore_prevents_the_write(
    has_intent: bool,
) -> None:
    client = Client()
    if has_intent:
        client.handle.response.update(
            requested=(8000,), revision=1, pending=True, requested_persisted=True
        )
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))

    def retire(method: str) -> None:
        if method == "state":
            backend.invalidate()

    client.handle.on_call = retire
    with pytest.raises(StaleDockRegistrationError):
        backend.restore_polling()
    assert client.handle.calls == [("state", "mouse_poll_rate", ())]


def test_an_unavailable_owner_is_not_silently_followed_or_reacquired() -> None:
    old, new = Client(), Client()
    factory = Factory(old)
    backend = DockPollingBackend(factory)
    backend.rescan((PARENT,))
    old.metadata_error = RuntimeError("old unique bus owner disappeared")
    factory.clients = (new,)
    assert backend.write_polling(8000).status == "unavailable"
    assert factory.calls == 1 and new.handle.calls == old.handle.calls == []
    backend.invalidate()
    with pytest.raises(DockSettingsUnavailableError):
        backend.get_polling_state()
    backend.rescan((PARENT,))
    assert backend.write_polling(8000).settings_available
    assert factory.calls == 2


@pytest.mark.asyncio
async def test_blocking_native_call_keeps_the_event_loop_available() -> None:
    entered, release = threading.Event(), threading.Event()
    client = Client()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    thread_ids: list[int] = []

    def block(_method: str) -> None:
        thread_ids.append(threading.get_ident())
        entered.set()
        assert release.wait(5)

    client.handle.on_call = block
    with ThreadPoolExecutor(max_workers=1) as executor:
        job = asyncio.get_running_loop().run_in_executor(executor, backend.read_polling)
        try:
            assert await asyncio.to_thread(entered.wait, 3)
            await asyncio.wait_for(asyncio.sleep(0), timeout=1)
            assert thread_ids == [thread_ids[0]]
            assert thread_ids[0] != threading.get_ident()
        finally:
            release.set()
        assert (await job).polling is not None
    backend.close()
