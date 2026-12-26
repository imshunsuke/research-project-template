"""Check Markdown internal links plus image and attachment targets."""
import argparse
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

if __package__:
    from .check_note_tree import local_target, read_note, repo_file_set, target_exists
    from .check_visual_sources import markdown_visuals
    from .git_paths import ensure_git_repo
    from .release_manifest import PublicLayout
else:
    from check_note_tree import local_target, read_note, repo_file_set, target_exists
    from check_visual_sources import markdown_visuals
    from git_paths import ensure_git_repo
    from release_manifest import PublicLayout


ROOT = Path(__file__).resolve().parents[2]
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".tif", ".tiff", ".ico"}
ATTACHMENT_SUFFIXES = {
    ".pdf",
    ".csv",
    ".tsv",
    ".json",
    ".yaml",
    ".yml",
    ".zip",
    ".txt",
    ".tex",
    ".bib",
    ".xlsx",
    ".docx",
    ".pptx",
}


def classify(destination, is_image_syntax):
    """Return image, attachment, or markdown for a local destination."""
    suffix = Path(unquote(urlsplit(destination).path)).suffix.lower()
    if is_image_syntax or suffix in IMAGE_SUFFIXES:
        return "image"
    if suffix in ATTACHMENT_SUFFIXES:
        return "attachment"
    return "markdown"


def check(staged=False, root=None):
    """Return error lines for broken Markdown, image, and attachment links."""
    repo_root = ROOT if root is None else Path(root)
    ensure_git_repo(repo_root)
    return check_files(repo_root, repo_file_set(staged=staged, root=repo_root), staged)


def check_files(repo_root, repo_files, staged=False, *, snapshot=False):
    """Check links against a worktree, staged index, or standalone snapshot."""
    resolved_root = repo_root.resolve()
    targets = repo_files if staged or snapshot else None
    public = None if snapshot else PublicLayout(repo_files, lambda name: read_note(name, staged, root=repo_root))
    errors = []
    checked = 0
    for name in sorted(item for item in repo_files if item.lower().endswith((".md", ".markdown"))):
        path = repo_root / name
        if not staged and not path.is_file():
            continue
        content = read_note(name, staged, root=repo_root)
        for line_no, syntax, dest in markdown_visuals(content, links_only=True):
            is_image = syntax == "image"
            try:
                if public and name in public.pages:
                    if public.resolve(name, dest, image=is_image):
                        checked += 1
                    continue
                target = local_target(path, dest, resolved_root, resolved_root)
            except ValueError as error:
                errors.append(f"{name}:{line_no}: {error}")
                continue
            if target is None:
                continue
            checked += 1
            if not target_exists(target, resolved_root, targets, image=is_image):
                kind = classify(dest, is_image)
                rel_target = target.relative_to(resolved_root).as_posix()
                label = "Markdown" if kind == "markdown" else kind
                hint = "link" if kind == "markdown" else kind
                errors.append(
                    f"{name}:{line_no}: broken {label} link {dest!r} (resolved to {rel_target}); "
                    f"add {rel_target} or fix the {hint} path"
                )
    return errors, checked


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="read Markdown from the Git index")
    args = parser.parse_args(argv)
    try:
        errors, checked = check(staged=args.staged)
    except ValueError as error:
        sys.exit(str(error))
    if errors:
        sys.exit("\n".join(errors))
    print(f"OK: {checked} local Markdown, image, and attachment links")


if __name__ == "__main__":
    main()
