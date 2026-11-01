"""Explicit local user-session admission, with no connection or device access."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field


class CandidateStartupError(RuntimeError):
    """Fixed startup boundary: never include environment or transport payloads."""


class CandidateStartupCleanupError(CandidateStartupError):
    """The embedding owner must retain this startup owner for quarantine."""


@dataclass(frozen=True, slots=True)
class CandidateSession:
    uid: int
    address: str = field(repr=False)


def validate_candidate_session(
    address: str, *, identities: tuple[int, int, int], environment: Mapping[str, str]
) -> CandidateSession:
    """No root/setuid/sudo launch, address guessing, fallback list or remote bus.

    The caller explicitly supplies the exact advertised session address. This
    validates process intent, not socket ownership: connected bus credentials
    and broker identity must still be verified before transferring either bus.
    """
    if (
        len(identities) != 3
        or any(type(uid) is not int or uid <= 0 for uid in identities)
        or len(set(identities)) != 1
        or any(key in environment for key in ("SUDO_UID", "SUDO_USER", "PKEXEC_UID"))
        or type(address) is not str
        or not 1 <= len(address) <= 4096
        or environment.get("DBUS_SESSION_BUS_ADDRESS") != address
        or not address.startswith("unix:")
    ):
        raise CandidateStartupError("Candidate requires an explicit unprivileged user session.")
    fields: dict[str, str] = {}
    for part in address[5:].split(","):
        key, separator, value = part.partition("=")
        if not separator or not value or key in fields:
            raise CandidateStartupError("Candidate session address is unsupported.")
        fields[key] = value
    if (
        set(fields) not in ({"path"}, {"abstract"}, {"path", "guid"}, {"abstract", "guid"})
        or not all(
            re.fullmatch(r"(?:[a-zA-Z0-9_/.\-]|%[0-9a-fA-F]{2})+", value)
            for key, value in fields.items()
            if key != "guid"
        )
        or ("path" in fields and not fields["path"].startswith("/"))
        or ("guid" in fields and not re.fullmatch(r"[0-9a-fA-F]{32}", fields["guid"]))
        or any("%00" in value.lower() for value in fields.values())
    ):
        raise CandidateStartupError("Candidate session address is unsupported.")
    return CandidateSession(identities[0], address)


def candidate_process_preflight(address: str) -> CandidateSession:
    """Read only process IDs/environment; do not probe files, buses or devices."""
    try:
        return validate_candidate_session(
            address, identities=os.getresuid(), environment=os.environ
        )
    except Exception:
        raise CandidateStartupError(
            "Candidate requires an explicit unprivileged user session."
        ) from None
