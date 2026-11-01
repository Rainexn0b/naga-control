"""Explicit source-only candidate service runner; no asyncio.Runner signal takeover."""

import argparse
import asyncio
import logging
from collections.abc import Callable, Sequence

from naga_control.application.candidate_factory import create_candidate_application
from naga_control.application.candidate_process import CandidateServiceProcess
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.application.candidate_runner_signals import (
    CandidateRunnerSignals,
    candidate_runner_preflight,
)
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


class CandidateServiceRunner:
    """Inert until run; main-thread owning loop, one-shot and no cancel-all.

    Quarantine keeps the owner, loop and native signal leases pumping indefinitely,
    logs one fixed error, and cannot return success. Operator/process recovery is
    required; no timeout, automatic retry or force-release API manufactures proof.
    An unrelated loop.stop is not permission to close an unjoined loop.
    """

    def __init__(
        self,
        *,
        address: str,
        application_factory: Callable[[], CandidateApplication],
        candidate: bool = False,
    ) -> None:
        if candidate is not True:
            raise CandidateStartupError("Candidate service runner requires boolean opt-in.")
        self._address, self._application = address, application_factory
        self._loop: asyncio.AbstractEventLoop | None = None
        self._owner: CandidateServiceProcess | None = None
        self._signals: CandidateRunnerSignals | None = None
        self._task: asyncio.Task[None] | None = None
        self._entered = False
        self.closed = False
        self.quarantined = False
        self.error: CandidateStartupError | None = None

    def _dispatch(self, callback: Callable[[], None]) -> None:
        assert self._loop is not None
        # call_soon alone does not wake an idle selector after PEP 475 restarts.
        self._loop.call_soon_threadsafe(callback)

    def run(self) -> int:
        if self._entered:
            raise CandidateStartupError("Candidate service runner cannot be restarted.")
        self._entered = True
        candidate_runner_preflight(self._address)
        self._loop = asyncio.new_event_loop()  # Never set/replace a default loop or use Runner.
        self._signals = CandidateRunnerSignals(address=self._address, dispatch=self._dispatch)
        self._task = self._loop.create_task(self._drive())
        self._task.add_done_callback(lambda task: None if task.cancelled() else task.exception())
        while not self.closed:
            self._loop.run_forever()
            if not self.closed:
                self._quarantine()  # Unexpected loop stop is not a cleanup certificate.
        self._loop.close()
        if self.error is not None:
            raise self.error from None
        return 0

    async def _drive(self) -> None:
        assert self._loop is not None and self._signals is not None
        primary: CandidateStartupError | None = None
        failed = False
        try:
            self._owner = CandidateServiceProcess(
                address=self._address,
                application_factory=self._application,
                dispatch_signal=self._dispatch,
                claim_signal=self._signals.claim,
                candidate=True,
            )
            await self._owner.run()
        except CandidateStartupCleanupError:
            failed = True
        except (Exception, asyncio.CancelledError) as error:
            primary = (
                error
                if isinstance(error, CandidateStartupError)
                else CandidateStartupError("Candidate service runner startup failed.")
            )
        if self._owner is not None:
            try:
                await self._owner.close()
            except CandidateStartupCleanupError:
                failed = True
            except (Exception, asyncio.CancelledError) as error:
                if error is not primary:
                    failed = True
        if failed or self.quarantined:
            self._quarantine()
            return
        try:
            await self._loop.shutdown_asyncgens()
            await self._loop.shutdown_default_executor()
            if any(
                task is not asyncio.current_task() and not task.done()
                for task in asyncio.all_tasks()
            ):
                raise CandidateStartupCleanupError("Candidate service has unjoined tasks.")
            self._signals.close()  # Only after all process/loop-owned work is joined.
        except (Exception, asyncio.CancelledError):
            self._quarantine()
            return
        self.error = primary
        self.closed = True
        self._loop.call_soon(self._loop.stop)

    def _quarantine(self) -> None:
        if not self.quarantined:
            self.quarantined = True
            self.error = CandidateStartupCleanupError(
                "Candidate service runner cleanup failed; owner and loop retained."
            )
            if self._owner is not None and self._loop is not None:
                self._loop.call_soon(self._owner.request_stop)
            logging.getLogger(__name__).error(str(self.error))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", action="store_true", required=True)
    parser.add_argument("--address", required=True)
    args = parser.parse_args(argv)
    runner = CandidateServiceRunner(
        address=args.address,
        application_factory=lambda: create_candidate_application(candidate=True),
        candidate=args.candidate,
    )
    try:
        return runner.run()
    except CandidateStartupError:
        logging.getLogger(__name__).error("Candidate service runner could not start.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
