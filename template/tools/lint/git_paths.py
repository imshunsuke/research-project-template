"""Read Git output and NUL-delimited paths for repository checks."""
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]


def ensure_git_repo(cwd=None):
    """Verify cwd is inside a Git work tree and raise ValueError otherwise."""
    repo_root = Path(ROOT if cwd is None else cwd)
    probe = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        env={**os.environ, "LC_ALL": "C"},
    )
    if probe.returncode == 0:
        return
    if "not a git repository" in probe.stderr.lower() and not (repo_root / ".git").exists():
        raise ValueError(
            f"{repo_root}:1: current directory is not a Git repository; "
            "run 'git init' or use research-init without '--no-git-init'"
        )
    if probe.stderr:
        sys.stderr.write(probe.stderr)
    raise subprocess.CalledProcessError(
        probe.returncode,
        probe.args,
        output=probe.stdout,
        stderr=probe.stderr,
    )


def git(*args, cwd=None):
    """Run a Git command from the repository root and return stdout bytes."""
    return subprocess.check_output(["git", *args], cwd=ROOT if cwd is None else cwd)


def paths(*args, cwd=None):
    """Run a NUL-delimited Git command and return decoded repository paths."""
    return {os.fsdecode(item) for item in git(*args, cwd=cwd).split(b"\0") if item}
