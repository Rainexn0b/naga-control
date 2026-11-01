"""Source-only entry admission; no default launcher, activation or hardware."""

from types import SimpleNamespace

import pytest
from candidate_startup_fakes import ADDRESS

from naga_control.gui import candidate_runner as gui
from naga_control.ipc.candidate_preflight import CandidateStartupError
from naga_control.service import candidate_runner as service


@pytest.mark.parametrize("kind", ["service", "gui"])
@pytest.mark.parametrize("argv", [[], ["--candidate"], ["--address", ADDRESS]])
def test_candidate_entry_requires_both_flags_before_runner_construction(
    monkeypatch: pytest.MonkeyPatch, kind: str, argv: list[str]
) -> None:
    calls: list[bool] = []

    def forbidden(**_kwargs: object) -> None:
        calls.append(True)
        raise AssertionError("Missing explicit intent must not construct a runner")

    module = service if kind == "service" else gui
    monkeypatch.setattr(
        module, "CandidateServiceRunner" if kind == "service" else "CandidateGuiRunner", forbidden
    )
    with pytest.raises(SystemExit) as raised:
        module.main(argv)
    assert raised.value.code == 2 and not calls


@pytest.mark.parametrize("kind", ["service", "gui"])
def test_entry_startup_error_is_fixed_without_private_payload(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, kind: str
) -> None:
    def failed() -> int:
        raise CandidateStartupError("NAGATEST /private startup data")

    def factory(**kwargs: object) -> SimpleNamespace:
        assert kwargs["candidate"] is True and kwargs["address"] == ADDRESS
        return SimpleNamespace(run=failed)

    module = service if kind == "service" else gui
    monkeypatch.setattr(
        module, "CandidateServiceRunner" if kind == "service" else "CandidateGuiRunner", factory
    )
    assert module.main(["--candidate", "--address", ADDRESS]) == 1
    assert "NAGATEST" not in caplog.text and "could not start" in caplog.text
