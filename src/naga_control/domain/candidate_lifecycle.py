"""Fixed candidate lifecycle failures, separate from hardware availability."""


class CandidateWatchError(RuntimeError):
    """Never include raw transport messages, serials or physical paths."""
