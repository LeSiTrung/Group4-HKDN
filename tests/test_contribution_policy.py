import subprocess

import pytest

from scripts.check_contributions import subject_error, violations


@pytest.mark.parametrize("subject", [
    "fix: add scope", "bad(api): update", "feat(,db): update", "fix(api): ",
])
def test_rejects_malformed_subject(subject):
    assert subject_error(subject)


def test_subject_length_limit():
    subject = "feat(deploy): ".ljust(72, "x")
    assert subject_error(subject) is None
    assert subject_error(subject + "x") == "commit subject has 73 characters, maximum is 72"


def test_policy_on_real_index_and_commit_range(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        return subprocess.check_output(["git", *args]).decode().strip()

    git("init", "-b", "main")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("config", "commit.gpgsign", "false")
    (tmp_path / ".gitignore").write_text(".env*\n!.env.example\n")
    (tmp_path / ".env.example").touch()
    git("add", ".")
    git("commit", "-m", "historical subject")
    base = git("rev-parse", "HEAD")
    git("switch", "-c", "work")
    (tmp_path / "app.py").touch()
    git("add", ".")
    git("commit", "-m", "fix(search,api): restore matching")
    git("switch", "main")
    git("merge", "--no-ff", "--no-edit", "work")
    assert list(violations(base)) == []
    git("commit", "--allow-empty", "-m", "chore(db): " + "x" * 75)
    assert len(list(violations(base))) == 2
    (tmp_path / ".env.local").touch()
    (tmp_path / "readers.sqlite3").touch()
    git("add", "-f", ".env.local", "readers.sqlite3")
    assert list(violations()) == [
        "Tracked local artifact: '.env.local'", "Tracked local artifact: 'readers.sqlite3'",
    ]
