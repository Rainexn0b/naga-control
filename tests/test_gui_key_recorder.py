import os
from collections.abc import Iterator
from typing import cast

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from naga_control.gui.key_recorder import KeyRecorder

_CTRL_SHIFT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier


@pytest.fixture(scope="module")
def qapp() -> Iterator[QApplication]:
    app = QApplication.instance() or QApplication([])
    yield cast(QApplication, app)


def _key(
    app: QApplication,
    recorder: KeyRecorder,
    event_type: QEvent.Type,
    key: Qt.Key,
    modifiers: Qt.KeyboardModifier,
    scan: int = 0,
    keysym: int = 0,
) -> None:
    app.sendEvent(recorder, QKeyEvent(event_type, key, modifiers, scan, keysym, 0, ""))


def _recorded(recorder: KeyRecorder) -> list[tuple[str, str]]:
    recorded: list[tuple[str, str]] = []

    def store(kind: str, detail: str) -> None:
        recorded.append((kind, detail))

    recorder.recorded.connect(store)
    return recorded


@pytest.mark.parametrize(
    ("key", "scan", "keysym", "expected"),
    [
        (Qt.Key.Key_Control, 105, 0, "right_ctrl"),
        (Qt.Key.Key_Control, 97, 0, "right_ctrl"),
        (Qt.Key.Key_Control, 0, 0xFFE4, "right_ctrl"),
        (Qt.Key.Key_Control, 37, 0, "left_ctrl"),
        (Qt.Key.Key_Alt, 108, 0, "right_alt"),
        (Qt.Key.Key_Alt, 100, 0, "right_alt"),
        (Qt.Key.Key_Alt, 0, 0xFFEA, "right_alt"),
        (Qt.Key.Key_Alt, 64, 0, "left_alt"),
        (Qt.Key.Key_AltGr, 108, 0, "right_alt"),
    ],
)
def test_recording_a_modifier_alone_preserves_its_side(
    qapp: QApplication, key: Qt.Key, scan: int, keysym: int, expected: str
) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    modifier = (
        Qt.KeyboardModifier.ControlModifier
        if key == Qt.Key.Key_Control
        else Qt.KeyboardModifier.AltModifier
    )

    _key(qapp, recorder, QEvent.Type.KeyPress, key, modifier, scan, keysym)
    _key(qapp, recorder, QEvent.Type.KeyRelease, key, modifier, scan, keysym)

    assert recorded == [("key", expected)]


def test_shortcut_uses_recorded_right_control_and_left_alt(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Control,
        Qt.KeyboardModifier.ControlModifier,
        105,
    )
    both = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
    _key(qapp, recorder, QEvent.Type.KeyPress, Qt.Key.Key_Alt, both, 64)
    _key(qapp, recorder, QEvent.Type.KeyPress, Qt.Key.Key_T, both)

    assert recorded == [("key_combo", "right_ctrl+left_alt+t")]


def test_altgr_shortcut_does_not_invent_left_control(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    modifiers = (
        Qt.KeyboardModifier.ControlModifier
        | Qt.KeyboardModifier.AltModifier
        | Qt.KeyboardModifier.GroupSwitchModifier
    )
    _key(qapp, recorder, QEvent.Type.KeyPress, Qt.Key.Key_AltGr, modifiers, 108)
    _key(qapp, recorder, QEvent.Type.KeyPress, Qt.Key.Key_T, modifiers)

    assert recorded == [("key_combo", "right_alt+t")]


def test_plain_tab_records_tab_key(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Tab,
        Qt.KeyboardModifier.NoModifier,
    )

    assert recorded == [("key", "tab")]


def test_shift_tab_records_shift_tab_combo(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Backtab,
        Qt.KeyboardModifier.ShiftModifier,
    )

    assert recorded == [("key_combo", "left_shift+tab")]


def test_ctrl_shift_tab_records_ctrl_shift_tab_combo(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    _key(qapp, recorder, QEvent.Type.KeyPress, Qt.Key.Key_Backtab, modifiers)

    assert recorded == [("key_combo", "left_ctrl+left_shift+tab")]


def test_plain_left_bracket_records_left_brace(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_BracketLeft,
        Qt.KeyboardModifier.NoModifier,
    )

    assert recorded == [("key", "left_brace")]


def test_plain_right_bracket_records_right_brace(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_BracketRight,
        Qt.KeyboardModifier.NoModifier,
    )

    assert recorded == [("key", "right_brace")]


def test_ctrl_right_bracket_records_ctrl_right_brace_combo(
    qapp: QApplication,
) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_BracketRight,
        Qt.KeyboardModifier.ControlModifier,
    )

    assert recorded == [("key_combo", "left_ctrl+right_brace")]


def test_shift_left_brace_records_shift_left_brace_combo(
    qapp: QApplication,
) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_BraceLeft,
        Qt.KeyboardModifier.ShiftModifier,
    )

    assert recorded == [("key_combo", "left_shift+left_brace")]


def test_plain_comma_records_comma_key(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Comma,
        Qt.KeyboardModifier.NoModifier,
    )

    assert recorded == [("key", "comma")]


def test_plain_period_records_dot_key(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Period,
        Qt.KeyboardModifier.NoModifier,
    )

    assert recorded == [("key", "dot")]


def test_ctrl_comma_records_ctrl_comma_combo(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Comma,
        Qt.KeyboardModifier.ControlModifier,
    )

    assert recorded == [("key_combo", "left_ctrl+comma")]


def test_ctrl_period_records_ctrl_dot_combo(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Period,
        Qt.KeyboardModifier.ControlModifier,
    )

    assert recorded == [("key_combo", "left_ctrl+dot")]


@pytest.mark.parametrize(
    ("key", "scan", "modifiers", "expected"),
    [
        (Qt.Key.Key_Less, 51, Qt.KeyboardModifier.ShiftModifier, "left_shift+comma"),
        (Qt.Key.Key_Less, 59, Qt.KeyboardModifier.ShiftModifier, "left_shift+comma"),
        (Qt.Key.Key_Greater, 52, Qt.KeyboardModifier.ShiftModifier, "left_shift+dot"),
        (Qt.Key.Key_Greater, 60, Qt.KeyboardModifier.ShiftModifier, "left_shift+dot"),
        (Qt.Key.Key_Less, 51, _CTRL_SHIFT, "left_ctrl+left_shift+comma"),
        (Qt.Key.Key_Greater, 52, _CTRL_SHIFT, "left_ctrl+left_shift+dot"),
        (Qt.Key.Key_Less, 0, Qt.KeyboardModifier.ShiftModifier, None),
        (Qt.Key.Key_Greater, 0, Qt.KeyboardModifier.ShiftModifier, None),
        (Qt.Key.Key_Less, 86, Qt.KeyboardModifier.ShiftModifier, None),
        (Qt.Key.Key_Greater, 86, Qt.KeyboardModifier.ShiftModifier, None),
        (Qt.Key.Key_Less, 94, Qt.KeyboardModifier.ShiftModifier, None),
        (Qt.Key.Key_Greater, 94, Qt.KeyboardModifier.ShiftModifier, None),
        (Qt.Key.Key_Less, 52, Qt.KeyboardModifier.ShiftModifier, None),
        (Qt.Key.Key_Greater, 51, Qt.KeyboardModifier.ShiftModifier, None),
        (Qt.Key.Key_Less, 51, Qt.KeyboardModifier.NoModifier, None),
        (Qt.Key.Key_Greater, 52, Qt.KeyboardModifier.NoModifier, None),
    ],
)
def test_shifted_punctuation_requires_matching_main_key_scan(
    qapp: QApplication,
    key: Qt.Key,
    scan: int,
    modifiers: Qt.KeyboardModifier,
    expected: str | None,
) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(qapp, recorder, QEvent.Type.KeyPress, key, modifiers, scan)

    if expected is None:
        assert recorded == []
        assert recorder.text() == "Unsupported key"
    else:
        assert recorded == [("key_combo", expected)]


def test_ctrl_shift_asterisk_records_ctrl_shift_8(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    _key(qapp, recorder, QEvent.Type.KeyPress, Qt.Key.Key_Asterisk, modifiers)

    assert recorded == [("key_combo", "left_ctrl+left_shift+8")]


def test_bare_shift_asterisk_records_shift_8(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Asterisk,
        Qt.KeyboardModifier.ShiftModifier,
    )

    assert recorded == [("key_combo", "left_shift+8")]


def test_shift_plus_records_shift_equal(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Plus,
        Qt.KeyboardModifier.ShiftModifier,
    )

    assert recorded == [("key_combo", "left_shift+equal")]


def test_shift_underscore_records_shift_minus(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Underscore,
        Qt.KeyboardModifier.ShiftModifier,
    )

    assert recorded == [("key_combo", "left_shift+minus")]


def test_asterisk_without_shift_stays_unsupported(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Asterisk,
        Qt.KeyboardModifier.NoModifier,
    )

    assert recorded == []
    assert recorder.text() == "Unsupported key"


def test_shift_question_stays_unsupported(qapp: QApplication) -> None:
    recorder = KeyRecorder()
    recorded = _recorded(recorder)
    recorder.click()
    _key(
        qapp,
        recorder,
        QEvent.Type.KeyPress,
        Qt.Key.Key_Question,
        Qt.KeyboardModifier.ShiftModifier,
    )

    assert recorded == []
    assert recorder.text() == "Unsupported key"
