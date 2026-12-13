import os
import re
import subprocess
from pathlib import Path

from agent_reliability_lab.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]
SCAN = ROOT / "scripts" / "check_privacy.sh"


def subcommands() -> set[str]:
    parser = build_parser()
    action = next(a for a in parser._actions if a.__class__.__name__ == "_SubParsersAction")
    return set(action.choices)


def test_readme_commands_exist():
    text = (ROOT / "README.md").read_text()
    used = set(re.findall(r"\barl ([a-z][a-z-]*)", text))
    assert used, "README should show arl commands"
    assert used <= subcommands(), used - subcommands()


def test_governance_has_limitations_section():
    text = (ROOT / "GOVERNANCE.md").read_text()
    assert "## Limitations" in text
    assert "not within the scope of this guidance" in text


def test_privacy_scan_clean():
    result = subprocess.run(["bash", str(SCAN), str(ROOT)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def _repo_with(tmp_path, content: str) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    (repo / "f.md").write_text(content)
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
    subprocess.run(["git", "add", "f.md"], cwd=repo, check=True, env=env)
    return repo


def test_privacy_scan_catches_personal_email_and_paths(tmp_path):
    # built from pieces so the samples themselves never appear in a tracked file
    samples = ("write to someone@" + "gm" + "ail.com", "see /Us" + "ers/someone/notes", "key sk-" + "ant-abc123")
    for leak in samples:
        repo = _repo_with(tmp_path / leak.split()[0], leak)
        result = subprocess.run(
            ["bash", str(SCAN), str(repo)],
            capture_output=True,
            text=True,
            env={**os.environ, "ARL_PRIVATE_PATTERNS": "/nonexistent"},
        )
        assert result.returncode == 1, leak


def test_privacy_scan_allows_reserved_and_noreply_emails(tmp_path):
    repo = _repo_with(tmp_path, "ada@example.com and 1+x@users.noreply.github.com")
    result = subprocess.run(
        ["bash", str(SCAN), str(repo)],
        capture_output=True,
        text=True,
        env={**os.environ, "ARL_PRIVATE_PATTERNS": "/nonexistent"},
    )
    assert result.returncode == 0, result.stdout


def test_privacy_scan_uses_private_patterns_file(tmp_path):
    patterns = tmp_path / "patterns.txt"
    patterns.write_text("zebra topic\n")
    repo = _repo_with(tmp_path, "this mentions a Zebra Topic")
    result = subprocess.run(
        ["bash", str(SCAN), str(repo)],
        capture_output=True,
        text=True,
        env={**os.environ, "ARL_PRIVATE_PATTERNS": str(patterns)},
    )
    assert result.returncode == 1
    assert "zebra" not in result.stdout.lower(), "the scan must not echo private patterns"
