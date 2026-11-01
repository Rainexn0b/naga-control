"""Select from a complete explicitly supplied topology, before child construction."""

from dataclasses import dataclass, field
from pathlib import PurePosixPath

from naga_control.adapters.evdev.discovery import EventNode, NagaConnection
from naga_control.domain.candidate_routes import CandidateRoute
from naga_control.domain.dock_settings import DockParent
from naga_control.domain.hardware import HardwareIssue, HardwareStatus
from naga_control.ports.dock_settings import SettingsTopology


@dataclass(frozen=True, slots=True)
class RoutePlan:
    route: CandidateRoute
    status: HardwareStatus
    parent: NagaConnection | DockParent | None = field(default=None, repr=False)
    error: HardwareIssue | None = None


def plan_route(route: CandidateRoute, topology: tuple[SettingsTopology, ...]) -> RoutePlan:
    if type(route) is not str or route not in {"direct", "dock_settings"}:
        raise ValueError("candidate route must be direct or dock_settings")
    if not topology:
        return RoutePlan(route, "absent")
    if len(topology) != 1:
        kinds = {
            parent.transport
            if isinstance(parent, (NagaConnection, DockParent)) and type(parent.transport) is str
            else "unknown"
            for parent in topology
        }
        status = "transport_conflict" if len(kinds) > 1 else "multiple_device_conflict"
        return RoutePlan(
            route, status, error=HardwareIssue(status, "Physical routes are ambiguous.")
        )
    parent = next(iter(topology))
    if route == "dock_settings" and isinstance(parent, DockParent):
        return RoutePlan(route, "available", parent)
    if route == "direct" and isinstance(parent, NagaConnection) and _valid_direct(parent):
        if not parent.nodes:
            return RoutePlan(
                route,
                "unavailable",
                error=HardwareIssue(
                    "input_nodes_unavailable",
                    "Direct input interfaces are not ready.",
                ),
            )
        return RoutePlan(route, "available", parent)
    return RoutePlan(
        route,
        "unsupported",
        error=HardwareIssue(
            "matching_device_not_found",
            "The explicit route does not match a supported physical parent.",
        ),
    )


def _valid_direct(parent: NagaConnection) -> bool:
    path = parent.usb_path
    if (
        type(path) is not str
        or not path.startswith("/sys/devices/")
        or path == "/sys/devices/virtual"
        or path.startswith("/sys/devices/virtual/")
        or str(PurePosixPath(path)) != path
        or ".." in path.split("/")
        or any(ord(char) < 33 or ord(char) > 126 for char in path)
    ):
        return False
    if (
        type(parent.transport) is not str
        or type(parent.vendor_id) is not str
        or type(parent.product_id) is not str
    ):
        return False
    if type(parent.nodes) is not tuple:
        return False
    expected = {"wired": "00e7", "hyperspeed": "00e8"}.get(parent.transport)
    return (
        parent.vendor_id.lower() == "1532"
        and parent.product_id.lower() == expected
        and all(_valid_node(node, path, expected) for node in parent.nodes)
    )


def _valid_node(node: object, path: str, expected: str | None) -> bool:
    return (
        isinstance(node, EventNode)
        and node.usb_path == path
        and type(node.vendor_id) is str
        and type(node.product_id) is str
        and node.vendor_id.lower() == "1532"
        and node.product_id.lower() == expected
        and node.interface_number in {"00", "01", "02"}
    )
