from collections.abc import AsyncIterator, Collection, Mapping
from dataclasses import dataclass, replace

import pytest

from naga_control.adapters.evdev.discovery import EventNode
from naga_control.adapters.evdev.frames import EV_KEY, EV_MSC, EV_SYN, MSC_SCAN, SYN_REPORT
from naga_control.application.remapping import create_source_reader
from naga_control.config import dump_toml, parse_toml
from naga_control.domain.actions import DisabledAction, KeyAction
from naga_control.domain.defaults import default_configuration
from naga_control.domain.intents import DeviceActionIntent, KeyOutputIntent, MouseButtonOutputIntent
from naga_control.gui.editors import set_bindings, set_plate_layout
from naga_control.ports.forwarding import ForwardingProxySpec


@dataclass(frozen=True)
class Event:
    type: int
    code: int
    value: int


class Source:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls
        self.node = EventNode(
            event_path="/dev/input/event5",
            usb_path="/sys/devices/usb-receiver",
            interface_number="01",
            vendor_id="1532",
            product_id="00e8",
        )
        self.forwarding_proxy_spec = ForwardingProxySpec(
            "proxy",
            "naga-control/proxy/test",
            3,
            0x1532,
            0x00E8,
            1,
            (),
            {},
        )

    async def async_read_loop(self) -> AsyncIterator[Event]:
        for event in (
            Event(EV_MSC, MSC_SCAN, 458856),
            Event(EV_KEY, 183, 1),
            Event(EV_SYN, SYN_REPORT, 0),
            Event(EV_KEY, 183, 0),
            Event(EV_SYN, SYN_REPORT, 0),
            Event(EV_MSC, MSC_SCAN, 458860),
            Event(EV_KEY, 187, 1),
            Event(EV_SYN, SYN_REPORT, 0),
            Event(EV_KEY, 187, 0),
            Event(EV_SYN, SYN_REPORT, 0),
        ):
            yield event

    def active_keys(self) -> Collection[int]:
        self._calls.append("keys")
        return ()

    def active_abs_values(self) -> Mapping[int, int]:
        return {}

    def revalidate(self) -> None:
        self._calls.append("revalidate")

    def drain_pending_frames(self) -> None:
        self._calls.append("drain")

    def grab(self) -> None:
        self._calls.append("grab")

    def ungrab(self) -> None:
        self._calls.append("ungrab")

    def close(self) -> None:
        self._calls.append("close-source")


class Proxy:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    def write(self, event_type: int, code: int, value: int) -> None:
        self._calls.append(f"write:{event_type}:{code}:{value}")

    def flush(self) -> None:
        self._calls.append("flush")

    def close(self) -> None:
        self._calls.append("close-proxy")


class ProxyFactory:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    def create(self, spec: ForwardingProxySpec) -> Proxy:
        assert spec.phys == "naga-control/proxy/test"
        self._calls.append("create-proxy")
        return Proxy(self._calls)


class ReadinessWaiter:
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    def wait_ready(self, spec: ForwardingProxySpec) -> None:
        assert spec.name == "proxy"
        self._calls.append("wait-ready")


class Keyboard:
    def __init__(self) -> None:
        self.intents: list[KeyOutputIntent] = []
        self.released = False

    def emit(self, intent: KeyOutputIntent) -> None:
        self.intents.append(intent)

    def release_all(self) -> None:
        self.released = True

    def close(self) -> None:
        return None


class Mouse:
    def __init__(self) -> None:
        self.intents: list[MouseButtonOutputIntent] = []
        self.released = False

    def emit(self, intent: MouseButtonOutputIntent) -> None:
        self.intents.append(intent)

    def release_all(self) -> None:
        self.released = True

    def close(self) -> None:
        return None


class DeviceActions:
    def __init__(self) -> None:
        self.intents: list[DeviceActionIntent] = []

    def submit(self, intent: DeviceActionIntent) -> bool:
        self.intents.append(intent)
        return True


async def test_composition_runs_verified_dpi_and_held_alt_paths_through_safe_proxying() -> None:
    calls: list[str] = []
    source = Source(calls)
    keyboard = Keyboard()
    mouse = Mouse()
    actions = DeviceActions()

    reader = create_source_reader(
        source,
        default_configuration().profile("default"),
        keyboard,
        mouse,
        actions,
        ProxyFactory(calls),
        ReadinessWaiter(calls),
    )
    result = await reader.run()

    assert result.error is None
    assert calls[:6] == ["revalidate", "create-proxy", "wait-ready", "drain", "keys", "grab"]
    assert calls.count("flush") == 4
    assert calls[-3:] == ["ungrab", "close-source", "close-proxy"]
    assert keyboard.intents == [KeyOutputIntent("left_alt", 1), KeyOutputIntent("left_alt", 0)]
    assert keyboard.released
    assert mouse.intents == []
    assert mouse.released
    assert actions.intents == [DeviceActionIntent("dpi_stage_up")]


async def test_ring_finger_f12_binding_reaches_virtual_keyboard_on_press_and_release() -> None:
    document = set_bindings(
        dump_toml(default_configuration()), "default", {"ring_finger": KeyAction("f12")}
    )
    profile = parse_toml(document).profile("default")
    calls: list[str] = []
    keyboard = Keyboard()
    reader = create_source_reader(
        Source(calls),
        profile,
        keyboard,
        Mouse(),
        DeviceActions(),
        ProxyFactory(calls),
        ReadinessWaiter(calls),
    )

    result = await reader.run()

    assert result.error is None
    assert keyboard.intents == [KeyOutputIntent("f12", 1), KeyOutputIntent("f12", 0)]


class PointerSource(Source):
    def __init__(
        self, calls: list[str], events: tuple[Event, ...], axes: tuple[int, ...], pid: str
    ) -> None:
        super().__init__(calls)
        self.node = replace(self.node, interface_number="00", product_id=pid)
        self.forwarding_proxy_spec = replace(
            self.forwarding_proxy_spec, product=int(pid, 16), capabilities={2: axes}
        )
        self.events = events

    async def async_read_loop(self) -> AsyncIterator[Event]:
        for event in self.events:
            yield event


async def _pointer_writes(
    *events: Event,
    axes: tuple[int, ...] = (0, 1, 6, 8, 11, 12),
    pid: str = "00e8",
    document: str | None = None,
    keyboard: Keyboard | None = None,
) -> list[str]:
    calls: list[str] = []
    config = default_configuration() if document is None else parse_toml(document)
    actions, mouse = DeviceActions(), Mouse()
    keys = keyboard or Keyboard()
    reader = create_source_reader(
        PointerSource(calls, events, axes, pid),
        config.profile("default"),
        keys,
        mouse,
        actions,
        ProxyFactory(calls),
        ReadinessWaiter(calls),
    )
    result = await reader.run()
    assert result.error is None
    assert mouse.intents == [] and actions.intents == []
    if keyboard is None:
        assert keys.intents == []
    return [call for call in calls if call.startswith("write:") or call == "flush"]


REPORT = Event(EV_SYN, SYN_REPORT, 0)


@pytest.mark.parametrize(("scan", "key"), [(589829, 276), (589828, 275)])
async def test_saved_two_button_passthrough_keeps_scan_and_native_button(
    scan: int, key: int
) -> None:
    document = set_plate_layout(dump_toml(default_configuration()), "default", 2)
    document = set_bindings(document, "default", {"side_2_front": None, "side_2_rear": None})
    writes = await _pointer_writes(
        Event(EV_MSC, MSC_SCAN, scan),
        Event(EV_KEY, key, 1),
        REPORT,
        Event(EV_KEY, key, 0),
        REPORT,
        document=document,
    )
    assert writes == [f"write:4:4:{scan}", f"write:1:{key}:1", "flush", f"write:1:{key}:0", "flush"]


async def test_unrecognized_f15_signature_stays_raw() -> None:
    writes = await _pointer_writes(
        Event(EV_MSC, MSC_SCAN, 99),
        Event(EV_KEY, 185, 1),
        REPORT,
        Event(EV_KEY, 185, 0),
        REPORT,
    )
    assert writes == ["write:4:4:99", "write:1:185:1", "flush", "write:1:185:0", "flush"]


@pytest.mark.parametrize("pid", ["00e7", "00e8"])
@pytest.mark.parametrize(("key", "step"), [(185, -1), (186, 1)])
async def test_tilt_passthrough_scrolls_in_place_on_press_and_physical_repeat(
    pid: str, key: int, step: int
) -> None:
    writes = await _pointer_writes(
        Event(2, 0, -9),
        Event(EV_KEY, key, 1),
        Event(2, 8, 1),
        REPORT,
        Event(EV_KEY, key, 2),
        REPORT,
        Event(EV_KEY, key, 0),
        REPORT,
        pid=pid,
    )
    detent = [f"write:2:6:{step}", f"write:2:12:{120 * step}"]
    assert writes == ["write:2:0:-9", *detent, "write:2:8:1", "flush", *detent, "flush", "flush"]


async def test_explicit_tilt_bindings_take_priority_over_horizontal_scroll() -> None:
    document = set_bindings(
        dump_toml(default_configuration()),
        "default",
        {"wheel_tilt_left": DisabledAction(), "wheel_tilt_right": KeyAction("left_alt")},
    )
    keyboard = Keyboard()
    writes = await _pointer_writes(
        Event(EV_KEY, 185, 1),
        Event(EV_KEY, 186, 1),
        REPORT,
        Event(EV_KEY, 185, 0),
        Event(EV_KEY, 186, 0),
        REPORT,
        document=document,
        keyboard=keyboard,
    )
    assert writes == ["flush", "flush"]
    assert keyboard.intents == [KeyOutputIntent("left_alt", 1), KeyOutputIntent("left_alt", 0)]


async def test_tilt_uses_only_advertised_axes_and_keeps_raw_keys_without_wheel_support() -> None:
    events = (Event(EV_KEY, 185, 1), REPORT, Event(EV_KEY, 185, 0), REPORT)
    assert await _pointer_writes(*events, axes=(6,)) == ["write:2:6:-1", "flush", "flush"]
    assert await _pointer_writes(*events, axes=(12,)) == ["write:2:12:-120", "flush", "flush"]
    assert await _pointer_writes(*events, axes=(0, 1)) == [
        "write:1:185:1",
        "flush",
        "write:1:185:0",
        "flush",
    ]


async def test_native_horizontal_events_are_preserved_without_double_scrolling() -> None:
    writes = await _pointer_writes(
        Event(EV_KEY, 186, 1),
        Event(2, 6, 1),
        Event(2, 12, 120),
        REPORT,
        Event(EV_KEY, 186, 0),
        REPORT,
        Event(2, 12, -30),
        REPORT,
    )
    assert writes == ["write:2:6:1", "write:2:12:120", "flush", "flush", "write:2:12:-30", "flush"]
