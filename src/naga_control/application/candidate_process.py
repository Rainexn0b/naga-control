"""Explicit candidate service lifetime; caller retains and pumps the owning loop."""

import asyncio
from collections.abc import Callable

from naga_control.adapters.evdev.monitor import AsyncioReaderLoop
from naga_control.application.candidate_native_signals import CandidateNativeSignals
from naga_control.application.candidate_native_usb import CandidateNativeUsb
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.application.candidate_signals import CandidateSignalScope, SignalClaim
from naga_control.application.candidate_startup import CandidateServiceStartup
from naga_control.ipc.candidate_native_bus import CandidateNativeBuses
from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)
from naga_control.service.candidate_tasks import join_candidate_task


class CandidateServiceProcess:
    """Inert native composition, not a CLI, Runner, activation or route selection.

    run/close and dispatched signal deliveries belong to one loop/main thread.
    The required dispatcher must queue there. Native signal incumbents (including
    asyncio.Runner's SIGINT) remain forbidden. No loop is created/stopped here.
    On cleanup failure retain this owner AND its loop; never force-disconnect a
    quarantined singleton. A clean result requires consumer, factory, then signal
    cleanup. The application factory remains explicit; no scan/restore is added.
    """

    def __init__(
        self,
        *,
        address: str,
        application_factory: Callable[[], CandidateApplication],
        dispatch_signal: Callable[[Callable[[], None]], None],
        reader_loop: AsyncioReaderLoop | None = None,
        claim_signal: SignalClaim | None = None,
        candidate: bool = False,
    ) -> None:
        if candidate is not True:
            raise CandidateStartupError("Candidate process requires explicit boolean opt-in.")
        self._address = address
        self._native = CandidateNativeBuses(address=address, candidate=True)
        self._usb = CandidateNativeUsb(address=address, candidate=True)
        self._registrar = CandidateNativeSignals(
            address=address, dispatch=dispatch_signal, candidate=True
        )
        self._startup = CandidateServiceStartup(
            address=address,
            connect=self._native.connect,
            usb_factory=self._usb.open,
            application_factory=application_factory,
            reader_loop=reader_loop,
            candidate=True,
        )
        self._signals = CandidateSignalScope(
            claim=self._registrar.claim if claim_signal is None else claim_signal,
            request_stop=self.request_stop,
        )
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._retired = False
        self._started = False
        self._startup_failure: CandidateStartupError | None = None

    def _check_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = loop
        elif loop is not self._loop:
            raise CandidateStartupError("Candidate process belongs to another event loop.")

    def request_stop(self) -> None:
        self._check_loop()
        self._retired = True
        self._startup.request_stop()  # Fence RPC admission synchronously before joining.

    async def run(self) -> None:
        self._check_loop()
        if not self._started and self._retired:
            raise CandidateStartupError("Candidate process is retired.")
        if self._task is None:
            if self._retired:
                raise CandidateStartupError("Candidate process is retired.")
            self._started = True
            self._task = asyncio.create_task(self._run())
            self._task.add_done_callback(self._observe)
        try:
            await join_candidate_task(self._task)
        except asyncio.CancelledError as primary:
            self.request_stop()
            while True:
                try:
                    await join_candidate_task(self._task)
                    break
                except asyncio.CancelledError:
                    if self._task.cancelled():
                        raise CandidateStartupCleanupError(
                            "Candidate process was interrupted; ownership retained."
                        ) from None
                except CandidateStartupCleanupError:
                    raise
                except Exception:
                    break  # Ordinary startup rollback finished; preserve waiter cancellation.
            raise primary from None

    async def close(self) -> None:
        self.request_stop()
        if self._task is None:
            self._task = asyncio.create_task(self._cleanup())
            self._task.add_done_callback(self._observe)
        await join_candidate_task(self._task)

    async def _run(self) -> None:
        primary: CandidateStartupError | None = None
        try:
            candidate_process_preflight(self._address)
            self._signals.start()
            if self._retired:
                raise CandidateStartupError("Candidate process startup was retired.")
            try:
                await self._startup.run()
            except CandidateStartupError as error:
                self._startup_failure = error
                raise
        except CandidateStartupCleanupError:
            primary = CandidateStartupCleanupError(
                "Candidate process startup cleanup failed; ownership retained."
            )
        except (Exception, asyncio.CancelledError):
            primary = CandidateStartupError("Candidate process startup failed.")
        finally:
            self._retired = True
            await self._cleanup()
        if primary is not None:
            raise primary from None

    async def _cleanup(self) -> None:
        failed = False
        try:
            await self._startup.close()
        except CandidateStartupCleanupError:
            failed = True
        except CandidateStartupError as error:
            # Only the SAME startup primary proves a replay after clean rollback.
            # An unrelated close error must never be classified as successful cleanup.
            failed = error is not self._startup_failure
        except (Exception, asyncio.CancelledError):
            failed = True
        try:
            await self._native.close()  # Mandatory physical-close barrier AFTER the consumer.
        except (Exception, asyncio.CancelledError):
            failed = True
        try:
            self._signals.close()  # Keep leases while consumer/factory cleanup is pending.
        except Exception:
            failed = True
        if failed:
            raise CandidateStartupCleanupError(
                "Candidate process cleanup failed; ownership retained."
            ) from None

    @staticmethod
    def _observe(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
