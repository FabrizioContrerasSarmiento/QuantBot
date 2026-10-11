"""Distinguish a clean checkout from declared, dirty and unknown code identity."""

import subprocess

from app.backtesting.repository import code_identity


def test_untracked_application_file_marks_checkout_dirty(monkeypatch) -> None:
    monkeypatch.delenv("QUANTBOT_CODE_VERSION", raising=False)
    commit = "a" * 40

    def git(args, **_kwargs):
        return subprocess.CompletedProcess(
            args, 0,
            stdout=commit if "rev-parse" in args else "?? backend/app/new_strategy.py",
        )

    monkeypatch.setattr("app.backtesting.repository.subprocess.run", git)
    assert code_identity() == (commit + "-dirty", "dirty")


def test_clean_checkout_and_declared_sha_have_distinct_provenance(monkeypatch) -> None:
    monkeypatch.delenv("QUANTBOT_CODE_VERSION", raising=False)
    commit = "b" * 40

    def git(args, **_kwargs):
        return subprocess.CompletedProcess(args, 0, stdout=commit if "rev-parse" in args else "")

    monkeypatch.setattr("app.backtesting.repository.subprocess.run", git)
    assert code_identity() == (commit, "verified_checkout")
    monkeypatch.setenv("QUANTBOT_CODE_VERSION", "f" * 40)
    assert code_identity() == ("f" * 40, "declared")


def test_unavailable_git_has_unknown_provenance(monkeypatch) -> None:
    monkeypatch.delenv("QUANTBOT_CODE_VERSION", raising=False)

    def absent(*_args, **_kwargs):
        raise FileNotFoundError("git is unavailable")

    monkeypatch.setattr("app.backtesting.repository.subprocess.run", absent)
    assert code_identity() == ("unavailable", "unknown")
