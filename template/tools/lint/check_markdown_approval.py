"""Check explicit approvals for newly added Markdown paths."""
import argparse
import os
from pathlib import Path
import sys

if __package__:
    from .git_paths import ROOT, ensure_git_repo, git, paths
else:
    from git_paths import ROOT, ensure_git_repo, git, paths


def check(staged=False, merge_request=False, root=None, approval_override=None):
    """Return error lines for unapproved newly added Markdown files."""
    repo_root = ROOT if root is None else root
    ensure_git_repo(repo_root)
    diff = ["diff", "--no-renames", "--diff-filter=A", "--name-only", "-z"]
    if merge_request:
        base = os.environ["CI_MERGE_REQUEST_DIFF_BASE_SHA"]
        head = os.environ.get("CI_MERGE_REQUEST_SOURCE_BRANCH_SHA") or os.environ["CI_COMMIT_SHA"]
        added = paths(*diff, base, head, "--", cwd=repo_root)
        approval_file = approval_override or os.environ.get("APPROVED_MARKDOWN_PATHS_FILE")
        hint = "register approved paths in CI variable APPROVED_MARKDOWN_PATHS_FILE"
    else:
        added = paths(*diff, "--cached", "--", cwd=repo_root)
        if not staged:
            added |= paths("ls-files", "--others", "--exclude-standard", "-z", cwd=repo_root)
        local_rel = os.fsdecode(git("rev-parse", "--git-path", "info/approved-markdown-paths", cwd=repo_root)).rstrip("\n")
        local_file = Path(local_rel)
        if not local_file.is_absolute():
            local_file = repo_root / local_file
        approval_file = approval_override or (local_file if local_file.exists() else None)
        hint = f"register approved paths in {local_rel} after explicit user approval"

    approved = set(Path(approval_file).read_text(encoding="utf-8").splitlines()) if approval_file else set()
    missing = sorted(p for p in added - approved if p.lower().endswith((".md", ".markdown")))
    return [
        f"{path}:1: unapproved new Markdown path; {hint}"
        for path in missing
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check explicit approvals for new Markdown paths.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--staged", action="store_true")
    mode.add_argument("--merge-request", action="store_true")
    args = parser.parse_args(argv)
    try:
        errors = check(staged=args.staged, merge_request=args.merge_request)
    except ValueError as error:
        sys.exit(str(error))
    if errors:
        sys.exit("\n".join(errors))
    print("OK: Markdown path approvals")


if __name__ == "__main__":
    main()
