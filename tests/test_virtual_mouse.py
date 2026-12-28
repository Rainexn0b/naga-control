from collections.abc import Mapping

import pytest

from naga_control.adapters.evdev.discovery import EventNode
from naga_control.adapters.evdev.frames import FrameParser, RawInputEvent
from naga_control.adapters.evdev.signatures import translations_for
from naga_control.adapters.uinput import mouse
from naga_control.adapters.uinput.mouse import VirtualMouse
from naga_control.config import dump_toml, parse_toml
from naga_control.domain.actions import MouseButtonAction
from naga_control.domain.defaults import default_configuration
from naga_control.domain.intents import MouseButtonOutputIntent
from naga_control.domain.profiles import PlateLayout
from naga_control.gui.editors import set_bindings, set_plate_layout
from naga_control.service.action_dispatcher import ActionDispatcher
from naga_control.service.frame_planner import FramePlanner


class FakeUInput:
    def __init__(self, *, fail_write: bool = False, fail_syn: bool = False) -> None:
        self.events: list[tuple[int, int, int] | str] = []
        self.fail_write = fail_write
        self.fail_syn = fail_syn
        self.closed = False

    def write(self, event_type: int, code: int, value: int) -> None:
        self.events.append((event_type, code, value))
        if self.fail_write:
            self.fail_write = False
            raise OSError("write failed")

    def syn(self) -> None:
        self.events.append("syn")
        if self.fail_syn:
            self.fail_syn = False
            raise OSError("sync failed")

    def close(self) -> None:
        self.closed = True


def test_mouse_writes_framed_down_and_up() -> None:
    device = FakeUInput()
    output = _mouse(device)

    output.emit(MouseButtonOutputIntent("back", 1))
    output.emit(MouseButtonOutputIntent("back", 0))

    assert device.events == [(1, 275, 1), "syn", (1, 275, 0), "syn"]


def test_write_failure_releases_held_buttons_and_closes_the_device() -> None:
    device = FakeUInput()
    output = _mouse(device)
    output.emit(MouseButtonOutputIntent("back", 1))
    device.fail_write = True

    with pytest.raises(OSError, match="write failed"):
        output.emit(MouseButtonOutputIntent("back", 1))

    assert device.events[-3:] == [(1, 275, 1), (1, 275, 0), "syn"]
    assert device.closed


def test_mouse_rejects_unsupported_buttons_without_writing() -> None:
    device = FakeUInput()

    with pytest.raises(ValueError, match="unsupported"):
        VirtualMouse(device, event_type=1, button_codes={}).emit(MouseButtonOutputIntent("back", 1))

    assert device.events == []


@pytest.fixture
def virtual_mouse(monkeypatch: pytest.MonkeyPatch) -> tuple[VirtualMouse, FakeUInput]:
    created: list[dict[str, object]] = []
    device = FakeUInput()

    class FakeFactory:
        def __call__(self, **kwargs: object) -> FakeUInput:
            created.append(kwargs)
            return device

    class FakeEcodes:
        EV_KEY = 1
        EV_REL = 2
        REL_X = 0
        REL_Y = 1
        BTN_LEFT = 272
        BTN_RIGHT = 273
        BTN_MIDDLE = 274
        BTN_SIDE = 275
        BTN_EXTRA = 276
        BUS_VIRTUAL = 6

    modules: Mapping[str, object] = {
        "evdev": type("FakeEvdev", (), {"UInput": FakeFactory()})(),
        "evdev.ecodes": FakeEcodes(),
    }
    monkeypatch.setattr(mouse, "import_module", modules.__getitem__)

    output = mouse.create_virtual_mouse()

    assert isinstance(output, VirtualMouse)
    assert created == [
        {
            "events": {1: (272, 273, 274, 275, 276), 2: (0, 1)},
            "name": "Naga Control Virtual Mouse",
            "phys": "naga-control/virtual-mouse",
            "bustype": 6,
            "vendor": 0x4E43,
            "product": 2,
            "version": 1,
        }
    ]
    return output, device


@pytest.mark.parametrize(
    ("plate", "interface", "scan", "key", "expected"),
    [
        (2, "00", 589829, 276, 276),  # native front: forward
        (2, "00", 589828, 275, 275),  # native rear: back
        (12, "01", 458856, 183, 276),  # remapped DPI up
        (12, "01", 458857, 184, 275),  # remapped DPI down
    ],
)
def test_navigation_reaches_virtual_mouse_without_proxy_or_dpi_leaks(
    virtual_mouse: tuple[VirtualMouse, FakeUInput],
    plate: PlateLayout,
    interface: str,
    scan: int,
    key: int,
    expected: int,
) -> None:
    output, device = virtual_mouse
    document = set_plate_layout(dump_toml(default_configuration()), "default", plate)
    if plate == 12:
        document = set_bindings(
            document,
            "default",
            {"dpi_up": MouseButtonAction("forward"), "dpi_down": MouseButtonAction("back")},
        )
    planner = FramePlanner(ActionDispatcher(parse_toml(document).profile("default")))
    node = EventNode("/dev/input/event5", "/sys/devices/usb", interface, "1532", "00e8")
    parser = FrameParser(node, translations_for(node.product_id, plate))
    report = RawInputEvent(0, 0, 0)
    for value in (1, 2, 0):
        parser.push(RawInputEvent(4, 4, scan))
        parser.push(RawInputEvent(1, key, value))
        frame = parser.push(report)
        assert frame is not None
        plan = planner.plan(frame)
        assert plan.forwarded_events == (report,)
        assert not plan.device_intents and not plan.key_intents
        for intent in plan.mouse_button_intents:
            output.emit(intent)
    assert device.events == [(1, expected, 1), "syn", (1, expected, 0), "syn"]


def _mouse(device: FakeUInput) -> VirtualMouse:
    return VirtualMouse(device, event_type=1, button_codes={"back": 275})
