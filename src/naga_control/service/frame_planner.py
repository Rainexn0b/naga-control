"""Create frame-ordered forwarding plans without performing output I/O."""

import logging
from collections.abc import Collection
from dataclasses import dataclass

from naga_control.adapters.evdev.frames import (
    EV_KEY,
    EV_MSC,
    EV_REL,
    MSC_SCAN,
    REL_HWHEEL,
    REL_HWHEEL_HI_RES,
    LogicalControlEvent,
    ParsedFrame,
    RawInputEvent,
)
from naga_control.domain.intents import (
    ActionIntent,
    DeviceActionIntent,
    KeyOutputIntent,
    MouseButtonOutputIntent,
)
from naga_control.service.action_dispatcher import ActionDispatcher

logger = logging.getLogger(__name__)

_TILT_DIRECTION = {"wheel_tilt_left": -1, "wheel_tilt_right": 1}
_HORIZONTAL_STEPS = {REL_HWHEEL: 1, REL_HWHEEL_HI_RES: 120}


@dataclass(frozen=True, slots=True)
class ForwardingPlan:
    forwarded_events: tuple[RawInputEvent, ...]
    key_intents: tuple[KeyOutputIntent, ...] = ()
    mouse_button_intents: tuple[MouseButtonOutputIntent, ...] = ()
    device_intents: tuple[DeviceActionIntent, ...] = ()
    resync_required: bool = False
    active_key_codes: tuple[int, ...] = ()
    active_abs_values: tuple[tuple[int, int], ...] = ()
    flush_outputs: bool = False
    unsafe: bool = False


class FramePlanner:
    """Suppress only handled scan/key pairs and retain all unrelated source events."""

    def __init__(
        self, dispatcher: ActionDispatcher, *, relative_axes: Collection[object] = ()
    ) -> None:
        self._dispatcher = dispatcher
        self._wheel_steps = tuple(
            (axis, step) for axis, step in _HORIZONTAL_STEPS.items() if axis in relative_axes
        )

    def release_all(self) -> tuple[ActionIntent, ...]:
        """Clear resolved held actions during source or output failure cleanup."""
        return self._dispatcher.release_all()

    def plan(self, frame: ParsedFrame) -> ForwardingPlan:
        logger.debug(
            "frame events=%d controls=%s reset=%s",
            len(frame.events),
            [control.control_id for control in frame.controls],
            frame.resync_required,
        )
        if not _has_valid_provenance(frame):
            return self._unsafe_plan(frame, self._dispatcher.release_all())

        replacements: dict[int, tuple[RawInputEvent, ...]] = {}
        intents: list[ActionIntent] = []
        for control in frame.controls:
            result = self._dispatcher.dispatch(control.control_id, control.value)
            intents.extend(result.intents)
            if result.unsafe:
                return self._make_plan(frame, intents, replacements, unsafe=True)

            replacement = () if result.handled else self._tilt_events(frame, control)
            if replacement is not None:
                replacements[control.key_event_index] = replacement
                if control.scan_event_index is not None:
                    replacements[control.scan_event_index] = ()

        intents.extend(self._dispatcher.release_controls(frame.reset_controls))
        return self._make_plan(frame, intents, replacements)

    def _tilt_events(
        self, frame: ParsedFrame, control: LogicalControlEvent
    ) -> tuple[RawInputEvent, ...] | None:
        """Restore driver-mode F15/F16 to horizontal scroll; None keeps the raw event."""
        direction = _TILT_DIRECTION.get(control.control_id)
        if direction is None or not self._wheel_steps:
            return None
        if control.value == 0:
            return ()
        # Prefer native scroll if the same frame already contains a horizontal delta.
        if any(e.event_type == EV_REL and e.code in _HORIZONTAL_STEPS for e in frame.events):
            return ()
        return tuple(
            RawInputEvent(EV_REL, axis, direction * step) for axis, step in self._wheel_steps
        )

    def _unsafe_plan(self, frame: ParsedFrame, intents: tuple[ActionIntent, ...]) -> ForwardingPlan:
        return self._make_plan(frame, intents, {}, unsafe=True)

    def _make_plan(
        self,
        frame: ParsedFrame,
        intents: list[ActionIntent] | tuple[ActionIntent, ...],
        replacements: dict[int, tuple[RawInputEvent, ...]],
        *,
        unsafe: bool = False,
    ) -> ForwardingPlan:
        keys, mouse_buttons, devices = _split_intents(intents)
        events = frame.events
        if replacements:
            events = tuple(
                output
                for index, event in enumerate(events)
                for output in replacements.get(index, (event,))
            )
        return ForwardingPlan(
            forwarded_events=events,
            key_intents=keys,
            mouse_button_intents=mouse_buttons,
            device_intents=devices,
            resync_required=frame.resync_required,
            active_key_codes=frame.active_key_codes,
            active_abs_values=frame.active_abs_values,
            flush_outputs=bool(frame.events) or bool(keys) or bool(mouse_buttons),
            unsafe=unsafe,
        )


def _has_valid_provenance(frame: ParsedFrame) -> bool:
    seen_keys: set[int] = set()
    for control in frame.controls:
        if control.key_event_index in seen_keys or not _is_key(frame.events, control):
            return False
        seen_keys.add(control.key_event_index)
        if control.scan_event_index is not None and not _is_scan(frame.events, control):
            return False
    return True


def _is_key(events: tuple[RawInputEvent, ...], control: LogicalControlEvent) -> bool:
    return (
        0 <= control.key_event_index < len(events)
        and events[control.key_event_index].event_type == EV_KEY
    )


def _is_scan(events: tuple[RawInputEvent, ...], control: LogicalControlEvent) -> bool:
    index = control.scan_event_index
    return (
        index is not None
        and 0 <= index < control.key_event_index
        and events[index].event_type == EV_MSC
        and events[index].code == MSC_SCAN
    )


def _split_intents(
    intents: list[ActionIntent] | tuple[ActionIntent, ...],
) -> tuple[
    tuple[KeyOutputIntent, ...],
    tuple[MouseButtonOutputIntent, ...],
    tuple[DeviceActionIntent, ...],
]:
    keys: list[KeyOutputIntent] = []
    mouse_buttons: list[MouseButtonOutputIntent] = []
    devices: list[DeviceActionIntent] = []
    for intent in intents:
        if isinstance(intent, KeyOutputIntent):
            keys.append(intent)
        elif isinstance(intent, MouseButtonOutputIntent):
            mouse_buttons.append(intent)
        else:
            devices.append(intent)
    return tuple(keys), tuple(mouse_buttons), tuple(devices)
