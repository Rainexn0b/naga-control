"""Raw pairing RPC and lifecycle scripts; every bus and identity is synthetic."""

import asyncio
from dataclasses import replace
from typing import cast

from candidate_lifecycle_fakes import DBUS, FakeWatchBus
from dbus_next.constants import MessageType
from dbus_next.message import Message
from dbus_next.signature import Variant

from naga_control.domain.dock_pairing import PairingState

PARENT = "DOCKTEST"


def xml() -> str:
    methods = {
        "getPairingCapabilities": "",
        "getPairingState": "",
        "refreshPairing": "tt",
        "scanNearby": "ttb",
        "pairNearby": "ttqb",
        "reconcilePairing": "tt",
        "cancelPairing": "tt",
    }
    return (
        '<node><interface name="razer.device.dock.pairing">'
        + "".join(
            '<method name="'
            + name
            + '">'
            + "".join('<arg direction="in" type="' + code + '"/>' for code in signature)
            + '<arg direction="out" type="a{sv}"/></method>'
            for name, signature in methods.items()
        )
        + "</interface></node>"
    )


def capabilities() -> dict[str, Variant]:
    return {
        "schema_version": Variant("u", 1),
        "candidate_pid": Variant("q", 0xE8),
        **{
            key: Variant("b", True)
            for key in (
                "initial_only",
                "requires_isolation",
                "scan_interruption_ack",
                "cancel_is_local",
            )
        },
    }


def wire(state: PairingState) -> dict[str, Variant]:
    return {
        "schema_version": Variant("u", 1),
        "parent_serial": Variant("s", PARENT),
        "generation": Variant("t", state.generation),
        "operation": Variant("t", state.operation),
        "phase": Variant("s", state.phase),
        "busy": Variant("b", state.busy),
        "candidates": Variant("aq", list(state.candidates)),
        "identity_generation": Variant("t", state.identity_generation),
        "serial": Variant("s", state.serial),
    }


class PairingBus(FakeWatchBus):
    def __init__(self) -> None:
        super().__init__()
        self.state = PairingState(17, 0, "uninitialized")
        self.native_calls: list[Message] = []
        self.native_error: str | None = None
        self.native_sender = ":1.7"
        self.capabilities = capabilities()
        self.xml = xml()
        self.hold_member: str | None = None
        self.native_entered, self.native_release = asyncio.Event(), asyncio.Event()
        self.native_release.set()
        self.busy_reads = 0

    async def call(self, message: Message) -> Message:
        if message.destination == DBUS:
            return await super().call(message)
        assert message.destination == ":1.7" and message.path == "/org/razer/device/" + PARENT
        self.native_calls.append(message)
        name = message.member
        result: object
        if name == "Introspect":
            result = self.xml
        elif name == "getPairingCapabilities":
            result = self.capabilities
        elif name == "getPairingState":
            if self.busy_reads:
                self.busy_reads -= 1
                if not self.busy_reads:
                    self.state = replace(self.state, busy=False)
            result = wire(self.state)
        else:
            generation, operation = cast(list[int], message.body[:2])
            assert generation == 17
            if name == "cancelPairing":
                self.state = replace(self.state.uncertain(), operation=operation)
            else:
                phase = {
                    "refreshPairing": "idle",
                    "scanNearby": "results",
                    "pairNearby": "verified",
                    "reconcilePairing": "idle",
                }[str(name)]
                self.state = PairingState(
                    17,
                    operation + 1,
                    phase,
                    bool(self.busy_reads),
                    (0xE8,) if phase == "results" else (),
                    31 if phase == "verified" else 0,
                    "NAGATEST" if phase == "verified" else "",
                )
            if self.hold_member == name:
                self.native_entered.set()
                await self.native_release.wait()
            result = wire(self.state)
        if self.native_error is not None:
            return Message(
                message_type=MessageType.ERROR,
                sender=self.native_sender,
                reply_serial=1,
                error_name="org.razer.Error." + self.native_error,
                signature="s",
                body=["PRIVATE /sys/private"],
            )
        return Message(
            message_type=MessageType.METHOD_RETURN,
            sender=self.native_sender,
            reply_serial=1,
            signature="s" if name == "Introspect" else "a{sv}",
            body=[result],
        )
