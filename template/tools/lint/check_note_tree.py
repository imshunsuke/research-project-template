"""Verify the numbered note tree, local Markdown links, bibliography rules, and literature index."""
import argparse
from datetime import date
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

if __package__:
    from .git_paths import ensure_git_repo
    from .release_manifest import PublicLayout
else:
    from git_paths import ensure_git_repo
    from release_manifest import PublicLayout


ROOT = Path(__file__).resolve().parents[2]
LITERATURE_INDEX = "research/literature/README.md"
LITERATURE_ENTRY = re.compile(
    r"- (?P<author>[^\s\[\]](?:[^\[\]]*[^\s\[\]])?) "
    r"\((?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})\)\. "
    r"\[(?P<title>[^\[\]]+)\]\((?P<url>https?://(?:[^\s()<>]|\([^\s()<>]*\))+)\)"
)
DESTINATION = re.compile(
    r"(?:\]\(\s*|^ {0,3}\[[^\]]+\]:\s*)(?:<([^>]+)>|([^\s)]+))"
)
BIBLIOGRAPHY_HEADING = re.compile(
    r" {0,3}#{1,6}[ \t]+(?:\d+(?:\.\d+)*\.?[ \t]+)?(?:参考文献|References|Bibliography)(?:[ \t]+#+)?[ \t]*",
    re.I,
)


def read_note(name, staged, root=None):
    """Read a note from the Git index (if staged) or working tree."""
    repo_root = ROOT if root is None else root
    if staged:
        return subprocess.check_output(["git", "show", ":" + name], cwd=repo_root).decode("utf-8")
    return (repo_root / name).read_text(encoding="utf-8")


def check_literature(content, index_path=None):
    """Validate literature index headings, date order, and unique URLs."""
    literature_index = LITERATURE_INDEX if index_path is None else index_path
    headings = ["# 文献索引", "## 论文", "## 文章"]
    online = "## 在线资料（按收录日期）"
    if online in content.splitlines():
        headings.append(online)
    next_heading = 0
    errors = []
    dated_entries = []
    sources = {}

    def check_date_order():
        for previous, current in zip(dated_entries, dated_entries[1:]):
            if previous[0] < current[0]:
                errors.append(
                    f"{literature_index}:{current[1]}: list entries in descending date order; "
                    f"move this entry above line {previous[1]}"
                )
                return

    for line_no, line in enumerate(content.splitlines(), 1):
        if not line.strip():
            continue
        if next_heading < len(headings) and line == headings[next_heading]:
            if next_heading >= 2:
                check_date_order()
                dated_entries = []
            next_heading += 1
            continue
        match = LITERATURE_ENTRY.fullmatch(line) if next_heading >= 2 else None
        if not match or not match["title"].strip():
            errors.append(
                f"{literature_index}:{line_no}: invalid literature entry format; "
                "use '- Author (YYYY-MM-DD). [Title](https://example.org)'"
            )
            continue
        try:
            parsed = date.fromisoformat(match["date"])
            if not urlsplit(match["url"]).hostname:
                raise ValueError("missing link hostname")
        except ValueError:
            errors.append(
                f"{literature_index}:{line_no}: invalid calendar date or HTTP(S) URL; "
                "fix the YYYY-MM-DD date and full link"
            )
            continue
        dated_entries.append((parsed, line_no))
        source = match["url"]
        if source in sources:
            errors.append(
                f"{literature_index}:{line_no}: duplicate source URL (first listed at line {sources[source]}); "
                f"remove the duplicate entry in {literature_index}"
            )
        sources[source] = line_no
    if next_heading >= 2:
        check_date_order()
    if next_heading < len(headings):
        errors.append(
            f"{literature_index}:1: missing heading {headings[next_heading]!r}; "
            f"add {headings[next_heading]!r} in order"
        )
    return errors


def repo_file_set(staged=False, root=None):
    """Return all active repository-relative paths in the Git index (or worktree)."""
    repo_root = ROOT if root is None else root
    ensure_git_repo(repo_root)
    args = ["git", "ls-files", "-z", "--cached"]
    if not staged:
        args.extend(["--others", "--exclude-standard"])
    raw = subprocess.check_output(args, cwd=repo_root)
    files = {os.fsdecode(name) for name in raw.split(b"\0") if name}
    if not staged:
        deleted = subprocess.check_output(["git", "ls-files", "--deleted", "-z"], cwd=repo_root)
        files -= {os.fsdecode(name) for name in deleted.split(b"\0") if name}
    return files


def note_paths(staged=False, root=None):
    """Return sorted Markdown paths tracked in the index (or worktree)."""
    return sorted(name for name in repo_file_set(staged=staged, root=root) if name.lower().endswith(".md"))


def local_target(note, destination, boundary_root, repo_root):
    """Resolve a Markdown link target or return None for external/anchor links."""
    url = urlsplit(destination)
    if url.scheme in {"http", "https", "mailto", "tel"} or url.netloc:
        return None
    if not url.path and not url.scheme:
        return None
    if url.scheme:
        raise ValueError(
            f"unsupported local link scheme {url.scheme!r}; use a relative file path or HTTP(S) URL"
        )
    raw = unquote(url.path)
    target = (note.parent / raw).resolve()
    if Path(raw).is_absolute() or not target.is_relative_to(boundary_root.resolve()):
        rel_boundary = boundary_root.relative_to(repo_root).as_posix() if boundary_root != repo_root else "."
        raise ValueError(
            f"local link leaves {rel_boundary}/: {destination}; use a relative path inside {rel_boundary}/"
        )
    return target


def target_exists(target, resolved_root, files=None, *, image=False):
    """Use the live filesystem for local work and exact Git paths for the index or a release."""
    if files is None:
        return target.is_file() if image else target.exists()
    rel = target.relative_to(resolved_root).as_posix()
    if rel in files:
        return True
    return not image and (rel == "." or any(item.startswith(rel + "/") for item in files))


def _strip_inline_code(line):
    out = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "\\" and i + 1 < n:
            out.append(line[i:i + 2])
            i += 2
            continue
        if line[i] != "`":
            out.append(line[i])
            i += 1
            continue
        j = i
        while j < n and line[j] == "`":
            j += 1
        run = j - i
        k = j
        matched_end = None
        while k < n:
            if line[k] != "`":
                k += 1
                continue
            m = k
            while m < n and line[m] == "`":
                m += 1
            if m - k == run:
                matched_end = m
                break
            k = m
        if matched_end is not None:
            i = matched_end
        else:
            out.append(line[i:j])
            i = j
    return "".join(out)


def prose_lines(content):
    """Yield (1-based line_no, line_without_inline_code) outside code blocks."""
    fence_char = None
    fence_len = 0
    for line_no, line in enumerate(content.splitlines(), 1):
        if fence_char is not None:
            if re.match(rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$", line):
                fence_char = None
                fence_len = 0
            continue
        if re.match(r"^(?: {4}| {0,3}\t)", line):
            continue
        opener = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if opener:
            delimiter, info = opener.groups()
            if delimiter[0] != "`" or "`" not in info:
                fence_char = delimiter[0]
                fence_len = len(delimiter)
                continue
        yield line_no, _strip_inline_code(line)


def check(staged=False, root=None):
    """Validate note tree hierarchy, local links, and bibliography rules."""
    repo_root = ROOT if root is None else root
    resolved_root = repo_root.resolve()
    repo_files = repo_file_set(staged=staged, root=repo_root)
    public = PublicLayout(repo_files, lambda name: read_note(name, staged, root=repo_root))
    names = sorted(name for name in repo_files if name.lower().endswith(".md") and name not in public.pages)
    notes = {}
    all_md_stems = {}
    ids = {}
    errors = []

    for name in names:
        path = repo_root / name
        if not staged and not path.is_file():
            continue
        all_md_stems.setdefault(path.stem, set()).add(name)
        if name == LITERATURE_INDEX:
            errors.extend(check_literature(read_note(name, staged, root=repo_root)))
        if name.startswith("research/notes/"):
            for line_no, line in prose_lines(read_note(name, staged, root=repo_root)):
                if BIBLIOGRAPHY_HEADING.fullmatch(line):
                    errors.append(
                        f"{name}:{line_no}: bibliography heading is not allowed in notes; "
                        f"move references to {LITERATURE_INDEX}"
                    )
        match = re.fullmatch(r"(\d+(?:\.\d+)*) .+", path.stem)
        if match:
            number = match[1]
            if number.count(".") >= 3:
                errors.append(
                    f"{name}:1: note number {number} exceeds the maximum of 3 levels; "
                    "flatten the note hierarchy to at most 3 levels (e.g., 1.1.1)"
                )
            if number in ids:
                raise ValueError(
                    f"{name}:1: duplicate note number {number} (also used by {ids[number]}); "
                    "assign a unique note number"
                )
            ids[number] = name
            notes[path.stem] = number

    if ids and "1" not in ids:
        raise ValueError(
            "README.md:1: missing root note matching '1 <Title>.md'; "
            "create a root numbered note (for example, '1 Overview.md') at the repository root"
        )

    numbered_files = {(repo_root / name).resolve(): number for number, name in ids.items()}
    owner_dirs = {path.parent: number for path, number in numbered_files.items()}
    edges = set()

    for name in names:
        path = repo_root / name
        if not staged and not path.is_file():
            continue
        content = read_note(name, staged, root=repo_root)
        stem_match = re.fullmatch(r"(\d+(?:\.\d+)*) .+", path.stem)
        number = stem_match[1] if stem_match else None
        is_numbered = number is not None and ids.get(number) == name
        boundary = path.parent if is_numbered else resolved_root

        for line_no, line in prose_lines(content):
            for match in DESTINATION.finditer(line):
                dest = match[1] or match[2]
                try:
                    target = local_target(path, dest, boundary, resolved_root)
                    if target is None:
                        continue
                    if not target_exists(target, resolved_root, repo_files if staged else None):
                        rel_target = target.relative_to(resolved_root).as_posix()
                        raise ValueError(
                            f"broken local link {dest!r} (resolved to {rel_target}); "
                            f"fix the path or create {rel_target}"
                        )
                    if is_numbered:
                        if target in numbered_files:
                            other = numbered_files[target]
                            if number != other.rpartition(".")[0] and other != number.rpartition(".")[0]:
                                raise ValueError(
                                    f"link skips note hierarchy ({target.name}); "
                                    "link only between immediate parent and child notes"
                                )
                            edges.add(frozenset((number, other)))
                        else:
                            owner = next((owner_dirs[d] for d in (target, *target.parents) if d in owner_dirs), "1")
                            if owner != number:
                                raise ValueError(
                                    f"{target.name} belongs under {Path(ids[owner]).name}; "
                                    f"move the link to {ids[owner]}"
                                )
                            if number == "1":
                                raise ValueError(
                                    "root note links only to its immediate child notes; "
                                    "move supporting links into a child note"
                                )
                except ValueError as error:
                    errors.append(f"{name}:{line_no}: {error}")

            for link in re.findall(r"\[\[([^\]]+)\]\]", line):
                target_name = link.split("|")[0].split("#")[0].strip()
                if not target_name:
                    continue
                if is_numbered:
                    child = notes.get(Path(target_name.removesuffix(".md")).name)
                    if child in (None, number) or not (
                        number == child.rpartition(".")[0] or child == number.rpartition(".")[0]
                    ):
                        errors.append(
                            f"{name}:{line_no}: invalid wikilink [[{link}]]; "
                            "wikilinks in numbered notes must point to an immediate parent or child note"
                        )
                    else:
                        parent, descendant = sorted((number, child), key=lambda n: n.count("."))
                        if not Path(ids[descendant]).parent.is_relative_to(Path(ids[parent]).parent):
                            errors.append(
                                f"{name}:{line_no}: child note outside parent directory ([[{link}]]); "
                                f"place {ids[descendant]} inside {Path(ids[parent]).parent}/"
                            )
                        if "/" in target_name:
                            ref = Path(target_name.removesuffix(".md") + ".md")
                            candidates = [(repo_root / ref).resolve(), (repo_root / name).parent.joinpath(ref).resolve()]
                            if (repo_root / ids[child]).resolve() not in candidates:
                                errors.append(
                                    f"{name}:{line_no}: incorrect numbered note path ([[{link}]]); "
                                    f"link to {ids[child]}"
                                )
                        edges.add(frozenset((number, child)))
                else:
                    stem = Path(target_name.removesuffix(".md")).name
                    if "/" in target_name:
                        ref = target_name.removesuffix(".md") + ".md"
                        if ref not in repo_files and (path.parent / ref).resolve().relative_to(resolved_root).as_posix() not in repo_files:
                            errors.append(
                                f"{name}:{line_no}: broken wikilink [[{link}]]; "
                                "fix the path or create the target note"
                            )
                    elif stem not in all_md_stems:
                        errors.append(
                            f"{name}:{line_no}: broken wikilink [[{link}]]; "
                            "fix the note name or create the target note"
                        )

    for number in ids.keys() - {"1"}:
        parent = number.rpartition(".")[0]
        if parent not in ids:
            errors.append(
                f"{ids[number]}:1: missing parent note for {number} (expected '{parent} <Title>.md'); "
                f"create '{parent} <Title>.md' or renumber {ids[number]}"
            )
        elif frozenset((number, parent)) not in edges:
            parent_stem = Path(ids[parent]).stem
            errors.append(
                f"{ids[number]}:1: missing parent link with {parent!r}; "
                f"add [[{parent_stem}]] or a relative link between {ids[parent]} and {ids[number]}"
            )

    if errors:
        raise ValueError("\n".join(errors))
    print(f"OK: {len(ids)} numbered notes, {len(edges)} parent-child edges", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="read notes from the Git index")
    args = parser.parse_args()
    try:
        check(args.staged)
    except ValueError as error:
        sys.exit(str(error))
    except subprocess.CalledProcessError as error:
        sys.exit(error.stderr.decode("utf-8", "replace") if error.stderr else str(error))
