"""Explicit inert USB context/monitor factory; pyudev retains native ownership."""

from importlib import import_module
from typing import Protocol, cast

from naga_control.adapters.evdev.candidate_usb_fence import create_candidate_usb_monitor
from naga_control.adapters.evdev.discovery import UdevContext
from naga_control.application.candidate_startup import CandidateUsbResources
from naga_control.ipc.candidate_preflight import CandidateStartupError, candidate_process_preflight


class _Context(Protocol):
    def __call__(self) -> UdevContext: ...


class CandidateNativeUsb:
    """One transfer into CandidateServiceStartup, after its singleton claim.

    No enumeration, monitor start/filter, reader, evdev open or fd close here.
    Success transfers lifetime references to startup, which retains them through
    drain/quarantine. Public pyudev refcount/destructors own native release.
    Constructor/monitor failure retires this factory without an automatic retry.
    """

    def __init__(self, *, address: str, candidate: bool = False) -> None:
        if candidate is not True:
            raise CandidateStartupError("Native candidate USB requires boolean opt-in.")
        self._address = address
        self._entered = False
        self._context: UdevContext | None = None

    def open(self) -> CandidateUsbResources:
        if self._entered:
            raise CandidateStartupError("Native candidate USB factory is retired.")
        candidate_process_preflight(self._address)
        self._entered = True
        try:
            context = cast(_Context, import_module("pyudev").Context)()
            self._context = context
            monitor = create_candidate_usb_monitor(context)
            resources = CandidateUsbResources(context, monitor)
            self._context = None  # Lifetime ownership transfers; no library fd is closed.
            return resources
        except Exception:
            self._context = None  # Before transfer, public pyudev lifetime release is sufficient.
            raise CandidateStartupError("Native candidate USB acquisition failed.") from None
