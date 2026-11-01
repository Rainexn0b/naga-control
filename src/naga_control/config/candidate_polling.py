"""Strict in-memory TOML codec; no default path, file I/O, migration or overlay."""

import tomllib
from typing import cast

import tomli_w

from naga_control.domain.candidate_polling import CandidatePollingConfiguration
from naga_control.domain.errors import ConfigValidationError

MAX_DOCUMENT_BYTES = 4096


def parse_candidate_polling(document: str) -> CandidatePollingConfiguration:
    if type(document) is not str or len(document) > MAX_DOCUMENT_BYTES:
        raise ConfigValidationError("document", "must be a bounded candidate TOML string")
    try:
        size = len(document.encode("utf-8"))
    except UnicodeError:
        raise ConfigValidationError("document", "invalid candidate TOML text") from None
    if size > MAX_DOCUMENT_BYTES:
        raise ConfigValidationError("document", "must be a bounded candidate TOML string")
    try:
        value = cast(dict[str, object], tomllib.loads(document))
    except (tomllib.TOMLDecodeError, ValueError):
        raise ConfigValidationError("document", "invalid candidate TOML") from None
    if set(value) != {"schema_version", "polling"}:
        raise ConfigValidationError("document", "requires exactly schema_version and polling")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise ConfigValidationError("schema_version", "must be integer 1")
    raw = value["polling"]
    if type(raw) is not dict:
        raise ConfigValidationError("polling", "must be a table")
    polling = cast(dict[str, object], raw)
    if set(polling) - {"requested"}:
        raise ConfigValidationError("polling", "contains unsupported fields")
    rate = polling.get("requested")
    return CandidatePollingConfiguration(cast(int | None, rate))


def dump_candidate_polling(configuration: CandidatePollingConfiguration) -> str:
    polling = {} if configuration.requested is None else {"requested": configuration.requested}
    return tomli_w.dumps({"schema_version": 1, "polling": polling})
