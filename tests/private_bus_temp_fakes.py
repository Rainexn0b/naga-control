"""Short, private temp locations for isolated fake-bus tests."""

import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

PREFERRED_TEMP_ROOT = Path("/tmp/opencode")
FALLBACK_TEMP_ROOT = Path("/tmp")


@contextmanager
def private_temp_directory(
    prefix: str, *, preferred_root: Path = PREFERRED_TEMP_ROOT
) -> Generator[Path, None, None]:
    try:
        temporary = tempfile.TemporaryDirectory(prefix=prefix, dir=preferred_root)
    except OSError:
        temporary = tempfile.TemporaryDirectory(prefix=prefix, dir=FALLBACK_TEMP_ROOT)
    with temporary as directory:
        yield Path(directory)
