"""Separate source-only opt-in composition; default service/CLI are unchanged."""

import os
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from naga_control.adapters.config.storage import TomlConfigStore, default_config_path
from naga_control.adapters.evdev.discovery import EventNode, NagaConnection
from naga_control.adapters.evdev.source import open_evdev_source
from naga_control.adapters.openrazer.backend import OpenRazerBackend
from naga_control.adapters.openrazer.dock_polling import DockPollingBackend
from naga_control.adapters.uinput.keyboard import create_virtual_keyboard
from naga_control.adapters.uinput.mouse import create_virtual_mouse
from naga_control.adapters.uinput.proxy import UInputForwardingProxyFactory
from naga_control.adapters.uinput.readiness import create_proxy_readiness_waiter
from naga_control.application.candidate_owners import (
    CandidateDirectService,
    DirectServiceOwner,
    DockSettingsOwner,
)
from naga_control.application.candidate_routes import (
    CandidateApplication,
    DirectOwnerFactory,
    DockOwnerFactory,
)
from naga_control.application.remapping import FirstSliceSession, PreparedSource
from naga_control.application.route_lease import LeasedDirectBackend, RouteLease
from naga_control.domain.candidate_routes import CandidateRouteRetiredError
from naga_control.domain.hardware import HardwareState
from naga_control.domain.profiles import Configuration
from naga_control.ports.hardware import HardwareBackend
from naga_control.service.contracts import RemappingSession
from naga_control.service.device_action_executor import DeviceActionExecutor
from naga_control.service.dock_settings_runtime import DockSettingsRuntime
from naga_control.service.hardware_worker import HardwareWorker
from naga_control.service.runtime import NagaService


def create_candidate_application(
    *,
    candidate: bool = False,
    direct_factory: DirectOwnerFactory | None = None,
    dock_factory: DockOwnerFactory | None = None,
) -> CandidateApplication:
    """Caller must own the public singleton before start; this factory does no I/O."""
    if candidate is not True:
        raise ValueError("candidate application requires explicit boolean opt-in")
    return CandidateApplication(
        direct_factory or create_candidate_direct_owner,
        dock_factory
        or (lambda lease: DockSettingsOwner(DockSettingsRuntime(DockPollingBackend()), lease)),
    )


def create_candidate_direct_owner(
    lease: RouteLease,
    *,
    backend: HardwareBackend | None = None,
    load_configuration: Callable[[], Configuration | None] | None = None,
    session_factory: Callable[[NagaConnection, Configuration], RemappingSession] | None = None,
) -> DirectServiceOwner:
    """Only a fresh guarded owner; never enroll or retrofit an existing service."""
    lease.direct_topology()
    worker = HardwareWorker(LeasedDirectBackend(backend or OpenRazerBackend(), lease))
    store = (
        TomlConfigStore(default_config_path(os.environ, Path.home()))
        if load_configuration is None
        else None
    )
    loader = load_configuration or (store.load if store is not None else lambda: None)
    service: NagaService

    def record_state(state: HardwareState) -> None:
        service.record_hardware_state(state)

    def record_failure(session: FirstSliceSession) -> None:
        service.record_input_failure(session)

    def open_source(node: EventNode) -> PreparedSource:
        lease.check()  # Also checked after the session's asynchronous action startup.
        if not isinstance(lease.parent, NagaConnection) or not any(
            node is known for known in lease.parent.nodes
        ):
            raise CandidateRouteRetiredError("input node does not belong to the candidate route")
        return open_evdev_source(node)

    def create_session(
        connection: NagaConnection, configuration: Configuration
    ) -> RemappingSession:
        lease.check()
        if connection is not lease.parent:
            raise CandidateRouteRetiredError("input session does not belong to the candidate route")
        if session_factory is not None:
            return session_factory(connection, configuration)
        keyboard = create_virtual_keyboard()
        mouse = None
        try:
            mouse = create_virtual_mouse()
            return FirstSliceSession(
                connection,
                configuration.profile(configuration.active_profile),
                keyboard,
                mouse,
                DeviceActionExecutor(worker, on_state=record_state),
                open_source,
                UInputForwardingProxyFactory(),
                create_proxy_readiness_waiter(),
                on_failure=record_failure,
            )
        except BaseException:
            for output in (keyboard, mouse):
                if output is not None:
                    with suppress(Exception):
                        output.close()
            raise

    service = CandidateDirectService(lease.direct_topology, loader, worker, create_session, store)
    return DirectServiceOwner(service, lease)
