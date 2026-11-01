"""Explicit single-owner application routing, with a retained cleanup barrier.

The embedding process must first own the normal public service singleton. This
class does not adopt running services, discover devices, pair, hand over daemon
children, or request automatic selection after lifecycle events.
"""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import cast

from naga_control.application.candidate_owners import DockRouteOwner, RouteOwner
from naga_control.application.candidate_topology import RoutePlan, plan_route
from naga_control.application.route_lease import RouteLease
from naga_control.domain.candidate_routes import (
    CandidateRoute,
    CandidateRouteBusyError,
    CandidateRouteCleanupError,
    CandidateRouteError,
    CandidateRouteRetiredError,
    CandidateRouteSnapshot,
    RouteResult,
)
from naga_control.domain.dock_settings import DockPollingSnapshot
from naga_control.domain.hardware import HardwareIssue, HardwareState
from naga_control.ports.dock_settings import (
    MissingDockIntentError,
    SettingsTopology,
    UnsupportedDockPollRateError,
)

type DirectOwnerFactory = Callable[[RouteLease], RouteOwner]
type DockOwnerFactory = Callable[[RouteLease], DockRouteOwner]


@dataclass(slots=True)
class _Entered:
    route: CandidateRoute
    lease: RouteLease
    owner: RouteOwner
    fenced: bool = False
    stop_task: asyncio.Task[None] | None = None


class CandidateApplication:
    """Loop-confined opt-in owner. Only explicit requests may replace a route."""

    def __init__(self, direct_factory: DirectOwnerFactory, dock_factory: DockOwnerFactory) -> None:
        self._direct_factory = direct_factory
        self._dock_factory = dock_factory
        self._started = False
        self._stopping = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._epoch = 0
        self._current: _Entered | None = None
        self._transition: asyncio.Task[CandidateRouteSnapshot] | None = None
        self._stop_task: asyncio.Task[None] | None = None
        self._cleanup_error: CandidateRouteCleanupError | None = None
        self._snapshot = CandidateRouteSnapshot("absent", 0)

    @property
    def snapshot(self) -> CandidateRouteSnapshot:
        return self._snapshot

    async def start(self) -> None:
        self._check_loop()
        if self._stopping:
            raise CandidateRouteError("candidate application is stopped")
        self._started = True  # No selection, configuration load, input or hardware I/O.

    def mark_topology_stale(self) -> None:
        self._require_running()
        self._retire_current()

    async def select_route(
        self,
        route: CandidateRoute,
        topology: tuple[SettingsTopology, ...],
    ) -> CandidateRouteSnapshot:
        self._require_running()
        if self._cleanup_error is not None:
            raise self._cleanup_error
        if self._transition is not None and not self._transition.done():
            raise CandidateRouteBusyError("candidate route selection is already pending")
        plan = plan_route(route, topology)
        self._retire_current()
        epoch = self._epoch
        self._transition = asyncio.create_task(self._select(epoch, plan))
        self._transition.add_done_callback(self._observe)
        try:
            return await asyncio.shield(self._transition)
        except asyncio.CancelledError:
            self._retire_current()
            raise

    async def read_polling(self) -> CandidateRouteSnapshot:
        return await self._poll(lambda owner: owner.read_polling())

    async def get_polling_state(self) -> CandidateRouteSnapshot:
        return await self._poll(lambda owner: owner.get_polling_state())

    async def write_polling(self, rate: int) -> CandidateRouteSnapshot:
        return await self._poll(lambda owner: owner.write_polling(rate))

    async def restore_polling(self) -> CandidateRouteSnapshot:
        return await self._poll(lambda owner: owner.restore_polling())

    async def stop(self) -> None:
        self._check_loop()
        if self._stop_task is None:
            self._stopping = True
            self._retire_current()
            self._stop_task = asyncio.create_task(self._shutdown())
            self._stop_task.add_done_callback(self._observe)
        await asyncio.shield(self._stop_task)

    def _check_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = loop
        elif self._loop is not loop:
            raise CandidateRouteError("candidate application belongs to another event loop")

    def _require_running(self) -> None:
        self._check_loop()
        if not self._started or self._stopping:
            raise CandidateRouteError("candidate application is not running")

    def _retire_current(self) -> None:
        self._epoch += 1
        self._snapshot = CandidateRouteSnapshot(
            "unavailable",
            self._epoch,
            error=HardwareIssue(
                "device_unavailable",
                "Candidate route selection is required.",
            ),
        )
        entered = self._current
        if entered is not None and not entered.fenced:
            entered.lease.retire()  # Fence first, even when the child callback fails.
            entered.fenced = True
            try:
                entered.owner.fence()
            except Exception:
                self._remember_cleanup_failure()
                self._begin_close(entered)

    def _check_epoch(self, epoch: int) -> None:
        if epoch != self._epoch or self._stopping:
            raise CandidateRouteRetiredError("candidate application route was retired") from None

    async def _select(self, epoch: int, plan: RoutePlan) -> CandidateRouteSnapshot:
        await self._stop_current()
        if self._cleanup_error is not None:
            raise self._cleanup_error
        self._check_epoch(epoch)
        if plan.parent is None:
            self._snapshot = CandidateRouteSnapshot(
                plan.status, epoch, plan.route, error=plan.error
            )
            return self._snapshot
        lease = RouteLease(plan.parent)
        try:
            owner = (
                self._direct_factory(lease) if plan.route == "direct" else self._dock_factory(lease)
            )
        except Exception:
            lease.retire()
            raise CandidateRouteError("candidate route construction failed") from None
        entered = _Entered(plan.route, lease, owner)
        self._current = entered  # Own entered startup before its first await.
        try:
            result = await owner.start()
            lease.check()
            self._check_epoch(epoch)
            self._publish(entered, result)
        except (Exception, asyncio.CancelledError):
            self._retire_entered(entered)
            await self._stop_current()
            if self._cleanup_error is not None:
                raise self._cleanup_error from None
            if epoch != self._epoch or self._stopping:
                raise CandidateRouteRetiredError("candidate route startup was retired") from None
            raise CandidateRouteError("candidate route startup failed") from None
        return self._snapshot

    def _retire_entered(self, entered: _Entered) -> None:
        entered.lease.retire()
        if not entered.fenced:
            entered.fenced = True
            try:
                entered.owner.fence()
            except Exception:
                self._remember_cleanup_failure()
                self._begin_close(entered)

    def _begin_close(self, entered: _Entered) -> asyncio.Task[None]:
        if entered.stop_task is None:
            entered.stop_task = asyncio.create_task(entered.owner.stop())
            entered.stop_task.add_done_callback(self._observe)
        return entered.stop_task

    async def _stop_current(self) -> None:
        entered = self._current
        if entered is None:
            return
        self._retire_entered(entered)
        stop_task = self._begin_close(entered)
        try:
            await asyncio.shield(stop_task)
        except (Exception, asyncio.CancelledError):
            self._remember_cleanup_failure()
        else:
            if self._cleanup_error is None and self._current is entered:
                self._current = None

    def _remember_cleanup_failure(self) -> None:
        if self._cleanup_error is None:
            self._cleanup_error = CandidateRouteCleanupError("candidate route cleanup failed")
        self._snapshot = CandidateRouteSnapshot(
            "unavailable",
            self._epoch,
            error=HardwareIssue(
                "device_unavailable",
                "Candidate cleanup failed; replacement is blocked.",
            ),
        )

    def _publish(self, entered: _Entered, result: RouteResult) -> None:
        if entered.route == "direct" and isinstance(result, HardwareState):
            self._snapshot = CandidateRouteSnapshot(
                result.status, self._epoch, "direct", direct=result
            )
        elif entered.route == "dock_settings" and isinstance(result, DockPollingSnapshot):
            self._snapshot = CandidateRouteSnapshot(
                result.status, self._epoch, "dock_settings", dock=result
            )
        else:
            raise CandidateRouteError("candidate route returned an incompatible state")

    async def _poll(
        self,
        operation: Callable[[DockRouteOwner], Awaitable[DockPollingSnapshot]],
    ) -> CandidateRouteSnapshot:
        self._require_running()
        if self._transition is not None and not self._transition.done():
            raise CandidateRouteBusyError("candidate route selection is pending")
        entered = self._current
        if entered is None or entered.route != "dock_settings":
            raise CandidateRouteError("an explicit dock settings route is required")
        epoch = self._epoch
        entered.lease.check()
        owner = cast(DockRouteOwner, entered.owner)
        try:
            result = await operation(owner)
        except asyncio.CancelledError:
            if epoch == self._epoch and not self._stopping and not entered.fenced:
                self._publish(entered, owner.snapshot)
            raise
        except ValueError as error:
            self._check_epoch(epoch)
            entered.lease.check()
            if isinstance(error, MissingDockIntentError):
                raise MissingDockIntentError("no requested polling value exists") from None
            if isinstance(error, UnsupportedDockPollRateError):
                raise UnsupportedDockPollRateError(
                    "polling operation is unsupported for this route"
                ) from None
            raise ValueError("invalid candidate polling request") from None
        except Exception:
            self._check_epoch(epoch)
            entered.lease.check()
            self._publish(entered, owner.snapshot)
            raise CandidateRouteError("candidate polling operation failed") from None
        entered.lease.check()
        self._check_epoch(epoch)
        self._publish(entered, result)
        return self._snapshot

    async def _shutdown(self) -> None:
        if self._transition is not None:
            # Startup failures are distinct from retained resource cleanup failures.
            with suppress(Exception, asyncio.CancelledError):
                await self._transition
        await self._stop_current()
        if self._cleanup_error is not None:
            raise self._cleanup_error
        self._snapshot = CandidateRouteSnapshot("absent", self._epoch)

    @staticmethod
    def _observe[T](task: asyncio.Future[T]) -> None:
        if not task.cancelled():
            task.exception()
