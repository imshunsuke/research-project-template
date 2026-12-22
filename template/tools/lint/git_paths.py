"""Read Git output and NUL-delimited paths for repository checks."""
import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def git(*args, cwd=None):
    """Run a Git command from the repository root and return stdout bytes."""
    return subprocess.check_output(["git", *args], cwd=ROOT if cwd is None else cwd)


def paths(*args, cwd=None):
    """Run a NUL-delimited Git command and return decoded repository paths."""
    return {os.fsdecode(item) for item in git(*args, cwd=cwd).split(b"\0") if item}
