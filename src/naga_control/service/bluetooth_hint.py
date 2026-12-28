"""Optional metadata for the Device tab, independent of USB routing and input."""

import asyncio
from collections.abc import Callable, Mapping


def absent_generation(snapshot: Mapping[str, object]) -> int | None:
    """Only an unambiguous absence can be annotated with a Bluetooth hint."""
    generation = snapshot.get("generation")
    if (
        snapshot.get("status") == "absent"
        and snapshot.get("transport") is None
        and snapshot.get("error") is None
        and snapshot.get("error_code") is None
        and type(generation) is int
    ):
        return generation
    return None


class BluetoothHint:
    """Share one off-loop read across concurrent requests, never cache the result."""

    def __init__(self, probe: Callable[[], bool], *, timeout: float = 0.25) -> None:
        self._probe = probe
        self._timeout = timeout
        self._pending: asyncio.Future[bool] | None = None
        self._generation: int | None = None
        self._deadline = 0.0

    def _read(self) -> bool:
        try:
            return self._probe() is True
        except Exception:
            # Metadata errors can include private paths. Omit the optional field.
            return False

    async def check(self, generation: int) -> bool:
        loop = asyncio.get_running_loop()
        pending = self._pending
        if pending is None or pending.done():
            try:
                pending = loop.run_in_executor(None, self._read)
            except RuntimeError:
                return False
            self._pending = pending
            self._generation = generation
            self._deadline = loop.time() + self._timeout
        elif self._generation != generation:
            return False

        # A timed-out or cancelled waiter cannot stop a running thread. Keep it
        # counted until completion and discard any late observation.
        deadline = self._deadline
        if loop.time() >= deadline:
            return False
        done, _ = await asyncio.wait({pending}, timeout=deadline - loop.time())
        return bool(done) and loop.time() < deadline and pending.result()
