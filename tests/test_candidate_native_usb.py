"""No real pyudev construction: explicit session gate and lifetime-only transfer."""

from types import SimpleNamespace
from typing import cast

import pytest
from candidate_lifecycle_fakes import FakeUsbMonitor
from candidate_startup_fakes import ADDRESS, Context
from candidate_startup_fakes import candidate_process as candidate_process

from naga_control.adapters.evdev.discovery import UdevContext
from naga_control.application import candidate_native_usb as module
from naga_control.application.candidate_native_usb import CandidateNativeUsb
from naga_control.ipc.candidate_preflight import CandidateStartupError


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_native_usb_requires_exact_opt_in(candidate: object) -> None:
    with pytest.raises(CandidateStartupError):
        CandidateNativeUsb(address=ADDRESS, candidate=cast(bool, candidate))


def test_factory_transfers_unstarted_unenumerated_public_lifetime_references(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    context, monitor = Context(), FakeUsbMonitor()
    created: list[bool] = []

    def create() -> Context:
        created.append(True)
        return context

    def imported(_name: str) -> SimpleNamespace:
        return SimpleNamespace(Context=create)

    def make_monitor(supplied: UdevContext) -> FakeUsbMonitor:
        assert supplied is context
        return monitor

    monkeypatch.setattr(module, "import_module", imported)
    monkeypatch.setattr(module, "create_candidate_usb_monitor", make_monitor)
    factory = CandidateNativeUsb(address=ADDRESS, candidate=True)
    assert not created
    resources = factory.open()
    assert resources.context is context and resources.monitor is monitor
    assert not context.enumerations and not monitor.calls
    with pytest.raises(CandidateStartupError):
        factory.open()
    assert created == [True]


def test_changed_session_rejects_before_context_creation(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    imports: list[bool] = []

    def imported(_name: str) -> None:
        imports.append(True)

    monkeypatch.setattr(module, "import_module", imported)
    factory = CandidateNativeUsb(address=ADDRESS, candidate=True)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/other")
    with pytest.raises(CandidateStartupError):
        factory.open()
    assert not imports


@pytest.mark.parametrize("phase", ["context", "monitor"])
def test_constructor_failure_is_fixed_and_does_not_retry_or_close_library_fds(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    calls: list[str] = []

    def create() -> Context:
        calls.append("context")
        if phase == "context":
            raise RuntimeError("NAGATEST /private context construction")
        return Context()

    def monitor(_context: object) -> FakeUsbMonitor:
        calls.append("monitor")
        raise RuntimeError("NAGATEST /private monitor construction")

    def imported(_name: str) -> SimpleNamespace:
        return SimpleNamespace(Context=create)

    monkeypatch.setattr(module, "import_module", imported)
    monkeypatch.setattr(module, "create_candidate_usb_monitor", monitor)
    factory = CandidateNativeUsb(address=ADDRESS, candidate=True)
    with pytest.raises(CandidateStartupError, match="USB acquisition failed"):
        factory.open()
    with pytest.raises(CandidateStartupError):
        factory.open()
    assert calls == (["context"] if phase == "context" else ["context", "monitor"])
