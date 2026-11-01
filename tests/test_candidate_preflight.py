"""Process intent checks never fall back to a host/system/remote bus."""

from typing import cast

import pytest
from candidate_startup_fakes import ADDRESS, UID

from naga_control.ipc.candidate_preflight import CandidateStartupError, validate_candidate_session


@pytest.mark.parametrize(
    "address",
    [
        ADDRESS,
        ADDRESS + ",guid=" + "a" * 32,
        "unix:abstract=naga%2Dprivate",
    ],
)
def test_exact_explicit_local_session_is_admitted_without_discovery(address: str) -> None:
    session = validate_candidate_session(
        address, identities=(UID, UID, UID), environment={"DBUS_SESSION_BUS_ADDRESS": address}
    )
    assert session.uid == UID and session.address == address
    assert address not in repr(session)


@pytest.mark.parametrize(
    "identities",
    [
        (0, 0, 0),
        (UID, 0, UID),
        (UID, UID, 0),
        (0, UID, UID),
        (UID, UID + 1, UID),
        (True, True, True),
        (-1, -1, -1),
        (1.0, 1.0, 1.0),
    ],
)
def test_root_setuid_and_coerced_process_identity_are_rejected(identities: object) -> None:
    with pytest.raises(CandidateStartupError):
        validate_candidate_session(
            ADDRESS,
            identities=cast(tuple[int, int, int], identities),
            environment={"DBUS_SESSION_BUS_ADDRESS": ADDRESS},
        )


@pytest.mark.parametrize("key", ["SUDO_UID", "SUDO_USER", "PKEXEC_UID"])
def test_elevated_launch_environment_is_not_an_unprivileged_session(key: str) -> None:
    with pytest.raises(CandidateStartupError):
        validate_candidate_session(
            ADDRESS,
            identities=(UID, UID, UID),
            environment={"DBUS_SESSION_BUS_ADDRESS": ADDRESS, key: ""},
        )


@pytest.mark.parametrize(
    "address",
    [
        "",
        "tcp:host=localhost,port=123",
        "unix:dir=/tmp",
        "unix:tmpdir=/tmp",
        "unix:path=relative",
        "unix:path=/one;unix:path=/two",
        "unix:path=/one,path=/two",
        "unix:path=/one,abstract=two",
        "unix:path=/one,unknown=value",
        "unix:path=/one,guid=bad",
        "unix:path=/one%00",
        "unix:path=/one%xx",
        "unix:path=/one\n",
        "unix:path=",
        "A" * 4097,
    ],
)
def test_unsupported_addresses_cannot_guess_another_session(address: str) -> None:
    with pytest.raises(CandidateStartupError):
        validate_candidate_session(
            address, identities=(UID, UID, UID), environment={"DBUS_SESSION_BUS_ADDRESS": address}
        )


@pytest.mark.parametrize("environment", [{}, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/other"}])
def test_missing_or_different_advertised_session_is_rejected(environment: dict[str, str]) -> None:
    with pytest.raises(CandidateStartupError):
        validate_candidate_session(ADDRESS, identities=(UID, UID, UID), environment=environment)
