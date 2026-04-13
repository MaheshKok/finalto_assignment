"""
Tests for the CLI entrypoint in src.main.
"""

import importlib
import runpy
import sys
from unittest.mock import patch

import pytest


def _load_main_module():
    sys.modules.pop("src.main", None)
    return importlib.import_module("src.main")


def test_main_uses_localhost_and_8000_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    main = _load_main_module()

    calls: list[tuple[object, str, int, str]] = []

    def fake_run(app: object, *, host: str, port: int, log_level: str) -> None:
        calls.append((app, host, port, log_level))

    monkeypatch.setattr(main.uvicorn, "run", fake_run)

    exit_code = main.main([])

    assert exit_code == 0
    assert calls == [(main.app, "localhost", 8000, "info")]


def test_main_accepts_host_and_port_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    main = _load_main_module()

    calls: list[tuple[object, str, int, str]] = []

    def fake_run(app: object, *, host: str, port: int, log_level: str) -> None:
        calls.append((app, host, port, log_level))

    monkeypatch.setattr(main.uvicorn, "run", fake_run)

    exit_code = main.main(["--host", "0.0.0.0", "--port", "9000"])

    assert exit_code == 0
    assert calls == [(main.app, "0.0.0.0", 9000, "info")]


def test_parse_args_rejects_port_out_of_range() -> None:
    main = _load_main_module()

    with pytest.raises(SystemExit) as exc_info:
        main.parse_args(["--port", "70000"])

    assert exc_info.value.code == 2


def test_main_returns_non_zero_when_server_start_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main = _load_main_module()

    def fail_run(*args: object, **kwargs: object) -> None:
        raise OSError("port is already in use")

    monkeypatch.setattr(main.uvicorn, "run", fail_run)

    assert main.main([]) == 1


def test_module_entrypoint_raises_system_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["src.main"])
    sys.modules.pop("src.main", None)

    with patch("uvicorn.run") as run_mock, pytest.raises(SystemExit) as exc_info:
        runpy.run_module("src.main", run_name="__main__")

    assert exc_info.value.code == 0
    run_mock.assert_called_once()
