"""Qt-free immutable candidate presentation and explicit admission predicates."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from naga_control.domain.dock_settings import DOCK_POLL_RATES, valid_poll_rate
from naga_control.ipc.candidate_state import CandidateView


@dataclass(frozen=True, slots=True)
class CandidateToken:
    session: int
    generation: int | None

    def __post_init__(self) -> None:
        if (
            type(self.session) is not int
            or self.session < 0
            or (
                self.generation is not None
                and (type(self.generation) is not int or not 0 <= self.generation < 2**64)
            )
        ):
            raise ValueError("Invalid candidate presentation token.")


@dataclass(frozen=True, slots=True)
class CandidatePresentation:
    session: int = 0
    connected: bool = False
    busy: bool = False
    view: CandidateView | None = None
    document: str | None = None
    message: str = "Source-only candidate. Connect explicitly; no service will be started."

    @property
    def token(self) -> CandidateToken:
        return CandidateToken(self.session, None if self.view is None else self.view.generation)


class CandidateModel:
    def __init__(self) -> None:
        self.state = CandidatePresentation()
        self._listeners: list[Callable[[], None]] = []

    def listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    def publish(self, state: CandidatePresentation) -> None:
        self.state = state
        for listener in tuple(self._listeners):
            listener()

    def message(self, text: str) -> None:
        self.publish(replace(self.state, message=text))


def can_apply(view: CandidateView | None, rate: object) -> bool:
    return bool(
        view is not None
        and view.dock is not None
        and view.dock.settings_available
        and valid_poll_rate(rate)
        and rate in view.dock.supported_poll_rates
    )


def can_restore(view: CandidateView | None) -> bool:
    return bool(
        view is not None
        and view.dock is not None
        and view.dock.settings_available
        and view.dock.supported_poll_rates == DOCK_POLL_RATES
        and view.dock.polling is not None
        and view.dock.polling.requested is not None
    )
