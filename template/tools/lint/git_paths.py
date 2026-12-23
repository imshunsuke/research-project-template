"""Read Git output and NUL-delimited paths for repository checks."""
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
NOT_GIT_REPOSITORY_MESSAGE = (
    "当前目录不是 Git 仓库\n"
    "需要先运行 git init，或者从模板初始化项目\n"
    "当前检查因此没有继续执行"
)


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
    stderr = probe.stderr or ""
    if "not a git repository" in stderr.lower() and not (repo_root / ".git").exists():
        raise ValueError(NOT_GIT_REPOSITORY_MESSAGE)
    if stderr:
        sys.stderr.write(stderr)
    raise subprocess.CalledProcessError(
        probe.returncode,
        probe.args,
        output=probe.stdout,
        stderr=probe.stderr,
    )


def git(*args, cwd=None):
    """Run a Git command from the repository root and return stdout bytes."""
    repo_root = ROOT if cwd is None else cwd
    ensure_git_repo(repo_root)
    return subprocess.check_output(["git", *args], cwd=repo_root)


def paths(*args, cwd=None):
    """Run a NUL-delimited Git command and return decoded repository paths."""
    return {os.fsdecode(item) for item in git(*args, cwd=cwd).split(b"\0") if item}
