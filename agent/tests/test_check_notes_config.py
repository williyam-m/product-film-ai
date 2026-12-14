from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from pfa import check, notes
from pfa.config import Config, load_config, save_config

from .conftest import fake


@pytest.fixture(autouse=True)
def _no_shell_services(monkeypatch):
    """film_check also reads database and queue settings from the shell; keep the test's shell out of it."""
    for name in list(os.environ):
        if check._DATA_NAMES.search(name) or check._QUEUE_NAMES.search(name):
            monkeypatch.delenv(name)


def _row(result: dict, name: str) -> dict:
    return next(r for r in result["rows"] if r["name"] == name)


def test_local_data_and_test_keys(repo: Path):
    (repo / ".env").write_text(
        "DATABASE_URL=postgres://app:pw@localhost:5432/app\nREDIS_URL=redis://127.0.0.1:6379/0\n"
        f"STRIPE_SECRET_KEY={fake('sk_' + 'test_', 'abc123')}\n"
    )
    res = check.run_check(repo, "terminal")
    assert _row(res, "Data")["status"] == "ok"
    assert _row(res, "Queues and caches")["status"] == "ok"
    assert _row(res, "Server keys")["status"] == "check"
    assert _row(res, "Repo")["status"] == "check"  # .env is an untracked file
    assert isinstance(res["demo_port"], int)
    # Names and hosts only: no value from the env file appears anywhere in the result.
    text = check.format_check(res)
    assert "pw@" not in text and "abc123" not in text


def test_remote_database_or_live_keys_stop(repo: Path):
    (repo / ".env").write_text(
        "DATABASE_URL=postgres://app:pw@db.prod.example.com:5432/app\n"
        f"STRIPE_SECRET_KEY={fake('sk_' + 'live_', 'abc123')}\n"
    )
    res = check.run_check(repo, "terminal")
    assert _row(res, "Data")["status"] == "stop"
    assert _row(res, "Server keys")["status"] == "stop"
    assert res["overall"] == "stop"
    assert res["tell"].startswith("STOP")


def test_seed_command_detection(repo: Path):
    assert check.detect_seed_command(repo) is None
    (repo / "package.json").write_text('{"scripts": {"db:seed": "node seed.js"}}')
    assert check.detect_seed_command(repo) == "npm run db:seed"


def test_free_port_skips_busy_ports():
    port = check.free_port()
    assert not check.port_in_use(port)


def test_app_notes_are_kept_in_the_repo_and_refuse_secrets(repo: Path):
    path = notes.save_note("web", "Start: npm run dev -- --port <free port>\nSign in with $env:DEMO_PASSWORD.", "repo", str(repo))
    assert path == repo / ".pfa" / "apps" / "web.md"
    assert (repo / ".pfa" / ".gitignore").read_text() == "local/\n"
    notes.save_note("web", "My machine only.", "local", str(repo))
    found = notes.list_notes(str(repo))
    assert {(n["app"], n["keep"]) for n in found} == {("web", "repo"), ("web", "local")}
    with pytest.raises(notes.NoteError, match="secret"):
        notes.save_note("web", "token " + fake("gh" + "p_", "a1B2" * 9), "repo", str(repo))
    with pytest.raises(notes.NoteError, match="appKey"):
        notes.save_note("Bad Key!", "x", "repo", str(repo))


def test_config_file_is_private_and_env_wins(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    path = save_config(Config(token="pfa_file", api_base_url="https://films.example.com", brand_id="3"), home=home)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(home.stat().st_mode) == 0o700
    monkeypatch.setenv("PFA_HOME", str(home))
    monkeypatch.delenv("PFA_API_URL", raising=False)
    cfg = load_config()
    assert (cfg.token, cfg.api_url, cfg.brand_id) == ("pfa_file", "https://films.example.com", "3")
    monkeypatch.setenv("PFA_TOKEN", "pfa_env")
    monkeypatch.setenv("PFA_API_URL", "http://localhost:8010/")
    cfg = load_config()
    assert (cfg.token, cfg.api_url) == ("pfa_env", "http://localhost:8010")
