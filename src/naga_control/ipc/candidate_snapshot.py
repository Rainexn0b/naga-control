"""Explicit candidate IPC whitelist; never serialize leases or USB/serial identity."""

import json

from naga_control.domain.candidate_routes import CandidateRouteSnapshot


def candidate_snapshot_document(snapshot: CandidateRouteSnapshot) -> str:
    value: dict[str, object] = {
        "schema_version": 1,
        "generation": snapshot.generation,
        "status": snapshot.status,
        "route": snapshot.route,
        "error_code": snapshot.error.code if snapshot.error else None,
        "direct": None,
        "dock": None,
    }
    if snapshot.direct is not None:
        direct = snapshot.direct
        value["direct"] = {
            "status": direct.status,
            "transport": direct.transport,
            "hardware_generation": direct.generation,
            "error_code": direct.error.code if direct.error else None,
            "poll_rate": direct.poll_rate,
            "input_readiness": "not_exposed",  # Availability is never a fabricated mode/grab ACK.
        }
    if snapshot.dock is not None:
        dock, polling = snapshot.dock, snapshot.dock.polling
        value["dock"] = {
            "status": dock.status,
            "runtime_generation": dock.generation,
            "registration_generation": dock.registration_generation,
            "supported_poll_rates": list(dock.supported_poll_rates),
            "settings_available": dock.settings_available,
            "device_mode_control": False,
            "remapping_supported": False,
            "error_code": dock.error.code if dock.error else None,
            "polling": None
            if polling is None
            else {
                "requested": polling.requested,
                "revision": polling.revision,
                "observed": polling.observed,
                "observation_status": polling.observation_status,
                "pending": polling.pending,
                "requested_persisted": polling.requested_persisted,
            },
        }
    return json.dumps(value, sort_keys=True, separators=(",", ":"))
