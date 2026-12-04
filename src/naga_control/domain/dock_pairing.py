"""Initial-only pairing values; discovery PIDs never identify individual mice."""

import re
from dataclasses import dataclass, field, replace
from typing import Literal

MAX_PAIRING_TOKEN = 2**64 - 1
type PairingAction = Literal["status", "refresh", "scan", "pair", "reconcile"]
PAIRING_PHASES = frozenset(
    {
        "uninitialized",
        "refreshing",
        "idle",
        "scanning",
        "results",
        "pairing",
        "verifying",
        "reconciling",
        "verified",
        "uncertain",
        "unavailable",
    }
)


def pairing_serial(value: object) -> bool:
    return type(value) is str and re.fullmatch(r"[A-Z0-9]{1,22}", value) is not None


class PairingError(RuntimeError):
    def __init__(self, code: str) -> None:
        if code not in {
            "InvalidArgument",
            "Busy",
            "StaleRegistration",
            "NotReady",
            "NotSupported",
            "Unavailable",
            "Uncertain",
            "Conflict",
            "InvalidResponse",
        }:
            raise ValueError("Unknown pairing error category.")
        self.code = code
        super().__init__("Dock pairing: " + code)


@dataclass(frozen=True, slots=True)
class PairingTarget:
    owner: str
    parent_serial: str = field(repr=False)

    def __post_init__(self) -> None:
        if (
            type(self.owner) is not str
            or re.fullmatch(r":[0-9]+\.[0-9]+", self.owner) is None
            or not pairing_serial(self.parent_serial)
        ):
            raise ValueError("Pairing requires an explicit unique owner and physical dock.")

    @property
    def path(self) -> str:
        return "/org/razer/device/" + self.parent_serial


@dataclass(frozen=True, slots=True)
class PairingState:
    generation: int
    operation: int
    phase: str
    busy: bool = False
    candidates: tuple[int, ...] = ()
    identity_generation: int = 0
    serial: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        if (
            type(self.generation) is not int
            or not 1 <= self.generation < MAX_PAIRING_TOKEN
            or type(self.operation) is not int
            or not 0 <= self.operation < MAX_PAIRING_TOKEN
            or type(self.phase) is not str
            or self.phase not in PAIRING_PHASES
            or type(self.busy) is not bool
            or type(self.candidates) is not tuple
            or len(self.candidates) > 6
            or any(type(pid) is not int or not 1 <= pid <= 65534 for pid in self.candidates)
            or (self.phase != "results" and bool(self.candidates))
            or type(self.identity_generation) is not int
            or not 0 <= self.identity_generation < MAX_PAIRING_TOKEN
            or type(self.serial) is not str
        ):
            raise PairingError("InvalidResponse")
        if self.phase == "verified":
            if not self.identity_generation or not pairing_serial(self.serial):
                raise PairingError("InvalidResponse")
        elif self.identity_generation or self.serial:
            raise PairingError("InvalidResponse")
        if (
            self.phase in {"refreshing", "scanning", "pairing", "verifying", "reconciling"}
            and not self.busy
        ):
            raise PairingError("InvalidResponse")

    def uncertain(self) -> "PairingState":
        return replace(self, phase="uncertain", candidates=(), identity_generation=0, serial="")


@dataclass(frozen=True, slots=True)
class PairingToken:
    session: int
    generation: int | None
    operation: int | None

    def __post_init__(self) -> None:
        if (
            type(self.session) is not int
            or self.session < 0
            or (self.generation is None) != (self.operation is None)
            or (
                self.generation is not None
                and (
                    type(self.generation) is not int
                    or not 1 <= self.generation < MAX_PAIRING_TOKEN
                    or type(self.operation) is not int
                    or not 0 <= self.operation < MAX_PAIRING_TOKEN
                )
            )
        ):
            raise ValueError("Invalid pairing presentation token.")


@dataclass(frozen=True, slots=True)
class PairingView:
    session: int = 0
    connected: bool = False
    working: bool = False
    cancelling: bool = False
    closing: bool = False
    pair_ready: bool = False
    state: PairingState | None = None
    message: str = "Source-only initial pairing. Connect explicitly; no service is started."

    @property
    def token(self) -> PairingToken:
        state = self.state
        return PairingToken(
            self.session,
            None if state is None else state.generation,
            None if state is None else state.operation,
        )
