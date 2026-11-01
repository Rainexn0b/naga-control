"""Explicit capability-aware configuration and owned off-loop topology reads."""

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress

from naga_control.application.candidate_routes import CandidateApplication
from naga_control.config.candidate_polling import dump_candidate_polling, parse_candidate_polling
from naga_control.domain.candidate_polling import (
    CandidateControlError,
    CandidateNotReadyError,
    CandidatePollingConfiguration,
    CandidateStaleGenerationError,
    CandidateUnsupportedError,
)
from naga_control.domain.candidate_routes import (
    CandidateRoute,
    CandidateRouteBusyError,
    CandidateRouteSnapshot,
)
from naga_control.domain.dock_settings import DockPollingSnapshot
from naga_control.domain.errors import ConfigValidationError
from naga_control.ports.dock_settings import SettingsTopology


class CandidateControl:
    """Own one fresh application. Startup/snapshots never select or restore a route."""

    def __init__(
        self,
        application: CandidateApplication,
        discover: Callable[[], tuple[SettingsTopology, ...]],
    ) -> None:
        if application.snapshot.generation != 0 or application.snapshot.route is not None:
            raise ValueError("candidate controller requires a fresh unselected application")
        self._application = application
        self._discover = discover
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="naga-candidate-topology"
        )
        self._started = False
        self._stopping = False
        self._selection: asyncio.Task[CandidateRouteSnapshot] | None = None
        self._stop_task: asyncio.Task[None] | None = None

    @property
    def snapshot(self) -> CandidateRouteSnapshot:
        return self._application.snapshot

    async def start(self) -> None:
        if self._stopping:
            raise CandidateControlError("candidate controller is stopped")
        await self._application.start()
        self._started = True

    def mark_topology_stale(self) -> None:
        if self._started and not self._stopping:
            self._application.mark_topology_stale()

    def configuration_document(self) -> str:
        polling = self.snapshot.dock.polling if self.snapshot.dock is not None else None
        return dump_candidate_polling(
            CandidatePollingConfiguration(
                None if polling is None else polling.requested,
            )
        )

    def _require_current(self, generation: int) -> None:
        if not self._started or self._stopping:
            raise CandidateControlError("candidate controller is not running")
        if type(generation) is not int or not 0 <= generation < 2**64:
            raise ValueError("candidate generation must be a native unsigned integer")
        if generation != self.snapshot.generation:
            raise CandidateStaleGenerationError("candidate application generation changed")

    def _require_dock(self, generation: int, *, ready: bool = False) -> DockPollingSnapshot:
        self._require_current(generation)
        if self.snapshot.route != "dock_settings" or self.snapshot.dock is None:
            raise CandidateUnsupportedError("an explicitly selected dock route is required")
        if ready and not self.snapshot.dock.settings_available:
            raise CandidateNotReadyError(
                "candidate settings readiness must be revalidated explicitly"
            )
        return self.snapshot.dock

    async def select_route(self, generation: int, route: CandidateRoute) -> CandidateRouteSnapshot:
        self._require_current(generation)
        if type(route) is not str or route not in {"direct", "dock_settings"}:
            raise ValueError("candidate route must be direct or dock_settings")
        if self._selection is not None and not self._selection.done():
            raise CandidateRouteBusyError("candidate topology selection is pending")
        self.mark_topology_stale()  # Fence before any blocking inventory work.
        epoch = self.snapshot.generation
        self._selection = asyncio.create_task(self._select(epoch, route))
        self._selection.add_done_callback(self._observe)
        try:
            return await asyncio.shield(self._selection)
        except asyncio.CancelledError:
            self.mark_topology_stale()
            raise

    async def _select(self, epoch: int, route: CandidateRoute) -> CandidateRouteSnapshot:
        try:
            topology = await asyncio.get_running_loop().run_in_executor(
                self._executor, self._discover
            )
        except Exception:
            raise CandidateControlError("candidate topology discovery failed") from None
        self._require_current(epoch)
        return await self._application.select_route(route, topology)

    async def read_polling(self, generation: int) -> CandidateRouteSnapshot:
        self._require_dock(generation)
        return await self._application.read_polling()

    async def get_polling_state(self, generation: int) -> CandidateRouteSnapshot:
        self._require_dock(generation)
        return await self._application.get_polling_state()

    async def apply_configuration(self, generation: int, document: str) -> CandidateRouteSnapshot:
        configuration = parse_candidate_polling(document)
        if configuration.requested is None:
            raise ConfigValidationError(
                "polling.requested", "an explicit requested rate is required"
            )
        dock = self._require_dock(generation, ready=True)
        if configuration.requested not in dock.supported_poll_rates:
            raise CandidateUnsupportedError("requested polling rate is not advertised")
        return await self._application.write_polling(configuration.requested)

    async def restore_polling(self, generation: int) -> CandidateRouteSnapshot:
        self._require_dock(generation, ready=True)
        return await self._application.restore_polling()

    async def stop(self) -> None:
        if self._stop_task is None:
            self._stopping = True
            if self._started:
                self._application.mark_topology_stale()
            self._stop_task = asyncio.create_task(self._shutdown())
            self._stop_task.add_done_callback(self._observe)
        await asyncio.shield(self._stop_task)

    async def _shutdown(self) -> None:
        try:
            if self._selection is not None:
                with suppress(Exception, asyncio.CancelledError):
                    await self._selection
            await self._application.stop()
        finally:
            self._executor.shutdown(wait=False)

    @staticmethod
    def _observe[T](task: asyncio.Future[T]) -> None:
        if not task.cancelled():
            task.exception()
