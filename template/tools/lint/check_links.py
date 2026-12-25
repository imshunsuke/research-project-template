"""Check Markdown internal links plus image and attachment targets."""
import argparse
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

if __package__:
    from .check_note_tree import DESTINATION, local_target, prose_lines, read_note, repo_file_set
    from .git_paths import ensure_git_repo
else:
    from check_note_tree import DESTINATION, local_target, prose_lines, read_note, repo_file_set
    from git_paths import ensure_git_repo


ROOT = Path(__file__).resolve().parents[2]
IMAGE_LINK = re.compile(r"!\[[^\]]*\]\(\s*(?:<([^>]+)>|([^\s)]+))")
WIKI_EMBED = re.compile(r"!\[\[([^\]]+)\]\]")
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


def check_files(repo_root, repo_files, staged=False):
    """Check links against a worktree, staged index, or standalone snapshot."""
    resolved_root = repo_root.resolve()
    errors = []
    checked = 0
    for name in sorted(item for item in repo_files if item.lower().endswith(".md")):
        path = repo_root / name
        if not staged and not path.is_file():
            continue
        content = read_note(name, staged, root=repo_root)
        for line_no, line in prose_lines(content):
            destinations = []
            for match in IMAGE_LINK.finditer(line):
                destinations.append((match[1] or match[2], True))
            for match in WIKI_EMBED.finditer(line):
                destinations.append((match[1].split("|")[0].split("#")[0].strip(), True))
            for match in DESTINATION.finditer(line):
                dest = match[1] or match[2]
                if dest and not any(dest == existing for existing, _ in destinations):
                    destinations.append((dest, False))
            for dest, is_image in destinations:
                if not dest:
                    continue
                try:
                    target = local_target(path, dest, resolved_root, resolved_root)
                except ValueError as error:
                    errors.append(f"{name}:{line_no}: {error}")
                    continue
                if target is None:
                    continue
                checked += 1
                kind = classify(dest, is_image)
                rel_target = target.relative_to(resolved_root).as_posix()
                exists = target.exists() if not staged else (
                    rel_target in repo_files
                    or any(item.startswith(rel_target.rstrip("/") + "/") for item in repo_files)
                )
                if exists:
                    continue
                if kind == "image":
                    errors.append(
                        f"{name}:{line_no}: broken image link {dest!r} (resolved to {rel_target}); "
                        f"add {rel_target} or fix the image path"
                    )
                elif kind == "attachment":
                    errors.append(
                        f"{name}:{line_no}: broken attachment link {dest!r} (resolved to {rel_target}); "
                        f"add {rel_target} or fix the attachment path"
                    )
                else:
                    errors.append(
                        f"{name}:{line_no}: broken Markdown link {dest!r} (resolved to {rel_target}); "
                        f"create {rel_target} or fix the link path"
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
