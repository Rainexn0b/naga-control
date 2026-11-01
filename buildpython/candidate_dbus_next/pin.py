"""Reviewed candidate-only provenance, independent of existing dependency pins."""

import hashlib
import json
from pathlib import Path

UPSTREAM_VERSION = "0.2.3"
CANDIDATE_VERSION = "0.2.3+naga.candidate.1"
UPSTREAM_FILENAME = "dbus_next-0.2.3-py3-none-any.whl"
UPSTREAM_SIZE = 57885
UPSTREAM_SHA256 = "58948f9aff9db08316734c0be2a120f6dc502124d9642f55e90ac82ffb16a18b"
PATCH_SHA256 = "c439bb039cb43f04f74857e3995555d6a04acaf78edb5e56a4fd66cf7822cea3"
UPSTREAM_URL = (
    "https://files.pythonhosted.org/packages/d2/fc/"
    "c0a3f4c4eaa5a22fbef91713474666e13d0ea2a69c84532579490a9f2cc8/" + UPSTREAM_FILENAME
)
OLD_INFO = f"dbus_next-{UPSTREAM_VERSION}.dist-info"
NEW_INFO = f"dbus_next-{CANDIDATE_VERSION}.dist-info"
FILENAME = f"dbus_next-{CANDIDATE_VERSION}-py3-none-any.whl"
SOURCE = "dbus_next/message_bus.py"
BEFORE = (
    b"            def __exit__(self, exc_type, exc_value, tb):\n"
    b"                self._exit(exc_type, exc_value, tb)\n"
)
AFTER = BEFORE.replace(b"                self._exit(", b"                return self._exit(")
DIRECTORY = Path(__file__).parent


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def member_pins() -> dict[str, str]:
    value: dict[str, str] = json.loads((DIRECTORY / "upstream-members.json").read_text("ascii"))
    return value
