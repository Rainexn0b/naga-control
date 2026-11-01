"""Requested-only candidate polling configuration, not legacy profile settings."""

from dataclasses import dataclass

from naga_control.domain.dock_settings import valid_poll_rate
from naga_control.domain.errors import ConfigValidationError


@dataclass(frozen=True, slots=True)
class CandidatePollingConfiguration:
    requested: int | None = None

    def __post_init__(self) -> None:
        if self.requested is not None and not valid_poll_rate(self.requested):
            raise ConfigValidationError(
                "polling.requested", "must be a known candidate integer rate"
            )


class CandidateControlError(RuntimeError):
    """Fixed public error for candidate controller operations."""


class CandidateStaleGenerationError(CandidateControlError):
    """An explicit operation must target the current application generation."""


class CandidateUnsupportedError(CandidateControlError):
    """The selected route/capabilities cannot accept the explicit request."""


class CandidateNotReadyError(CandidateControlError):
    """A live read or explicit selection is needed; bookkeeping cannot enable writes."""
