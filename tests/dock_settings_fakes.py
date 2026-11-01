"""Native candidate contract doubles; synthetic identity only, no buses/devices."""

from collections.abc import Callable, Iterable

from naga_control.adapters.evdev.discovery import NagaConnection, Transport
from naga_control.domain.dock_settings import DOCK_POLL_RATES, DockParent

PARENT = DockParent("/sys/devices/usb/test-dock", "DOCKTEST")
NO_REPLY = object()


def direct_connection(transport: Transport) -> NagaConnection:
    return NagaConnection(
        f"/sys/devices/usb/test-{transport}",
        "1532",
        "00e7" if transport == "wired" else "00e8",
        transport,
        "NAGATEST",
        None,
        (),
    )


def metadata() -> dict[str, object]:
    return {
        "schema_version": 1,
        "transport": "mouse_dock_pro",
        "physical_vid": 0x1532,
        "physical_pid": 0x00A4,
        "device_vid": 0x1532,
        "device_pid": 0x00E8,
        "serial": "NAGATEST",
        "parent_serial": "DOCKTEST",
        "slot": 1,
        "generation": 42,
        "device_mode_control": False,
        "remapping_supported": False,
    }


def polling() -> dict[str, object]:
    return {
        "schema_version": 1,
        "serial": "NAGATEST",
        "generation": 42,
        "setting": "mouse_poll_rate",
        "requested": None,
        "revision": None,
        "observed": (1000,),
        "observation_status": "observed",
        "pending": False,
        "requested_persisted": False,
    }


class NativeSettings:
    def __init__(self) -> None:
        self.generation = 42
        self.response = polling()
        self.calls: list[tuple[str, str, tuple[int, ...]]] = []
        self.reply_override: object = NO_REPLY
        self.on_call: Callable[[str], None] = lambda _method: None
        self.write_error: Exception | None = None
        self.restore_error: Exception | None = None
        self.revision = 0

    def _reply(self, method: str) -> object:
        self.on_call(method)
        return self.response.copy() if self.reply_override is NO_REPLY else self.reply_override

    def read(self, setting: str) -> object:
        self.calls.append(("read", setting, ()))
        return self._reply("read")

    def state(self, setting: str) -> object:
        self.calls.append(("state", setting, ()))
        return self._reply("state")

    def write(self, setting: str, values: tuple[int, ...]) -> object:
        self.calls.append(("write", setting, values))
        self.revision += 1
        self.response.update(
            requested=values,
            revision=self.revision,
            observed=values,
            observation_status="confirmed",
            pending=False,
            requested_persisted=True,
        )
        if self.write_error is not None:
            self.response.update(observed=None, observation_status="unconfirmed", pending=True)
            raise self.write_error
        return self._reply("write")

    def restore(self, setting: str) -> object:
        self.calls.append(("restore", setting, ()))
        if self.restore_error is not None:
            raise self.restore_error
        assert self.response["requested"] is not None
        self.response.update(
            observed=self.response["requested"], observation_status="confirmed", pending=False
        )
        return self._reply("restore")


class Client:
    def __init__(self, *, product_id: int = 0x00A4) -> None:
        self._vid: object = 0x1532
        self._pid: object = product_id
        self.serial: object = "NAGATEST"
        self.info = metadata()
        self.caps: dict[str, object] = {
            "transport_info": True,
            "dock_settings": True,
            "supported_poll_rates": True,
        }
        self.rates: object = list(DOCK_POLL_RATES)
        self.handle = NativeSettings()
        self.metadata_reads = 0
        self.handle_reads = 0
        self.on_handle: Callable[[], None] = lambda: None
        self.on_rates: Callable[[], None] = lambda: None
        self.on_metadata: Callable[[], None] = lambda: None
        self.metadata_error: Exception | None = None

    def has(self, capability: str) -> object:
        return self.caps.get(capability, False)

    @property
    def transport_info(self) -> object:
        self.metadata_reads += 1
        self.on_metadata()
        if self.metadata_error is not None:
            raise self.metadata_error
        return self.info.copy()

    @property
    def dock_settings(self) -> object:
        self.handle_reads += 1
        self.on_handle()
        return self.handle

    @property
    def supported_poll_rates(self) -> object:
        self.on_rates()
        return self.rates


class Manager:
    def __init__(self, clients: Iterable[object]) -> None:
        self._clients = tuple(clients)

    @property
    def devices(self) -> Iterable[object]:
        return self._clients


class Factory:
    def __init__(self, *clients: object) -> None:
        self.clients = clients
        self.calls = 0

    def __call__(self) -> Manager:
        self.calls += 1
        return Manager(self.clients)
