from __future__ import annotations

from pathlib import Path

from pfa.secrets import SecretScanner, parse_env_file, redact, sensitive_env_values

from .conftest import fake

AWS = fake("AKIA", "ABCDEFGHIJKLMNOP")
GITHUB = fake("gh" + "p_", "a1B2" * 9)
PFA = fake("pfa_", "Q" * 40)
STRIPE_LIVE = fake("sk_" + "live_", "4eC39HqLyjWDarjtT1zdp7dc")


def test_known_formats_are_found_and_never_echoed():
    text = f"key {AWS} and {GITHUB} and {PFA} and {STRIPE_LIVE}"
    findings = SecretScanner().scan(text, "b1 screen")
    kinds = {f.kind for f in findings}
    assert {"aws_access_key", "github_token", "pfa_token", "stripe_live_key"} <= kinds
    for f in findings:
        assert f.where == "b1 screen"
        # A finding is safe to print: it never holds the value itself.
        for secret in (AWS, GITHUB, PFA, STRIPE_LIVE):
            assert secret not in f.hint


def test_plain_product_copy_is_clean():
    lines = [
        "Send it, and Northwind gets a payment link right away.",
        "Invoice INV-0004 is due on December 20 for $2,400.00.",
        "Press Command K to search every customer.",
    ]
    assert SecretScanner().scan_many([(f"b{i}", t) for i, t in enumerate(lines)]) == []


def test_env_file_values_are_scanned_for(tmp_path: Path):
    (tmp_path / ".env").write_text(
        "# local settings\nexport DATABASE_PASSWORD='hunter2-but-longer'\nDEBUG=true\nAPP_NAME=Acme\n"
        "SESSION_SECRET=\"s3cr3t-session-value\"\n"
    )
    (tmp_path / ".env.example").write_text("SESSION_SECRET=placeholder-value-123\n")
    scanner = SecretScanner.for_repo(tmp_path)
    assert set(scanner.env_values) == {"DATABASE_PASSWORD", "SESSION_SECRET"}  # .example files are skipped
    findings = scanner.scan("logged in with hunter2-but-longer", "b2 screen")
    assert [f.kind for f in findings] == ["env_value:DATABASE_PASSWORD"]


def test_parse_env_file_handles_quotes_comments_and_export(tmp_path: Path):
    p = tmp_path / ".env"
    p.write_text("A=1\n# B=2\nexport C='three'\nD=\"four\"\nnot a line\n")
    assert parse_env_file(p) == {"A": "1", "C": "three", "D": "four"}


def test_sensitive_values_by_name_or_entropy():
    env = {"API_TOKEN": "abcdefgh12", "SHORT_KEY": "abc", "COLOR": "orange", "BLOB": "q8Zr2LmX0vTn5KpW9sYc3HdJ"}
    assert set(sensitive_env_values(env)) == {"API_TOKEN", "BLOB"}


def test_redact_blanks_secrets_in_logs():
    scanner = SecretScanner({"SESSION_SECRET": "s3cr3t-session-value"})
    out = redact(f"token {PFA} then s3cr3t-session-value", scanner)
    assert PFA not in out and "s3cr3t-session-value" not in out
    assert "[redacted pfa_token]" in out and "[redacted SESSION_SECRET]" in out
