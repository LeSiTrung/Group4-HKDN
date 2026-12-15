"""Check tracked artifacts and subjects introduced by a push or pull request."""

import argparse
import re
import subprocess
import sys

SUBJECT = re.compile(
    r"(?:feat|fix|docs|test|perf|refactor|build|ci|chore|style|revert)"
    r"\([a-z0-9][a-z0-9./_-]*(?:,[a-z0-9][a-z0-9./_-]*)*\)!?: \S(?:.*\S)?"
)
ARTIFACTS = (
    "*.sqlite", "*.sqlite3", "*.db", "*-wal", "*-shm", "*-journal", "*.gguf",
    "*.safetensors", "*.pt", "*.pth", "*.onnx", "*.ckpt", "*.pkl",
)


def git(*args):
    return subprocess.check_output(["git", *args])


def subject_error(subject):
    if len(subject) > 72:
        return f"commit subject has {len(subject)} characters, maximum is 72"
    if not SUBJECT.fullmatch(subject):
        return "expected type(scope): description"


def violations(base=None, head="HEAD"):
    paths = git("ls-files", "-ci", "-z", "--exclude-per-directory=.gitignore",
                *("--exclude=" + pattern for pattern in ARTIFACTS))
    for path in paths.split(b"\0"):
        if path:
            yield f"Tracked local artifact: {path.decode('utf-8', 'backslashreplace')!r}"
    if base:
        commits = git("log", "--no-merges", "--format=%h%x09%s", f"{base}..{head}").decode()
        for commit in commits.splitlines():
            sha, subject = commit.split("\t", 1)
            if error := subject_error(subject):
                yield f"{sha}: {error}"
            if not git("diff-tree", "--root", "--no-commit-id", "--name-only", "-r", sha):
                yield f"{sha}: empty commit"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--subject", help="Also check a proposed commit subject before committing")
    args = parser.parse_args()
    errors = list(violations(args.base, args.head))
    if args.subject is not None and (error := subject_error(args.subject)):
        errors.append(error)
    for error in errors:
        print(error, file=sys.stderr)
    sys.exit(bool(errors))
