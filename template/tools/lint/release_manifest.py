"""Resolve reviewed public paths independently of the private checkout."""
from pathlib import PurePosixPath
import posixpath
import unicodedata
from urllib.parse import unquote, urlsplit


MANIFEST = "tools/release-files.txt"
PRIVATE_NAMES = {
    "agents.md", "agents.override.md", "claude.md", "claude.local.md",
    ".git", ".githooks", ".claude", ".codex", ".agents", ".cursor", ".cursorrules",
    ".copier-answers.yml", ".copier-answers.yaml", ".obsidian", "obsidian.yaml",
}


def path_key(name):
    """Reject ambiguous and internal paths, including renamed collaboration files."""
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or ".." in path.parts or path.as_posix() != name
            or any(char in name for char in "\\:*?[]<>|\"") or not name.isprintable()):
        raise ValueError(f"expected an exact relative file path, got {name!r}")
    key = unicodedata.normalize("NFC", name).casefold()
    if key == "docs/handoff.json" or key.startswith("experiments/manifests/"):
        raise ValueError(f"private recovery metadata {name!r} cannot be released")
    for part in key.split("/"):
        if part.endswith((".", " ")) or part.startswith(" "):
            raise ValueError(f"invalid path component in {name!r}")
        if (part in PRIVATE_NAMES or part == ".env"
                or part.startswith(".env.") and part != ".env.example"):
            raise ValueError(f"private path {name!r} cannot be released")
    return key


def parse_manifest(text):
    """Map public destinations to their exact source files."""
    files = {}
    keys = set()
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        source, separator, target = line.partition(" -> ")
        if not separator:
            target = source
        try:
            path_key(source)
            key = path_key(target)
            if key in keys:
                raise ValueError(f"duplicate public path {target!r}")
            keys.add(key)
            files[target] = source
        except ValueError as error:
            raise ValueError(f"{MANIFEST}:{number}: {error}") from error
    if not files:
        raise ValueError(f"{MANIFEST}: list at least one reviewed file")
    return files


class PublicLayout:
    """Resolve public drafts against the manifest from the same Git view as their content."""

    def __init__(self, files, read):
        self.files = files
        self.sources = parse_manifest(read(MANIFEST)) if MANIFEST in files else {}
        self.pages = {}
        for target, source in self.sources.items():
            if source.startswith("docs/public/") and source.lower().endswith((".md", ".markdown")):
                self.pages.setdefault(source, []).append(target)

    def resolve(self, source, destination, *, image):
        """Return the internal files backing a draft link at every published location."""
        url = urlsplit(destination)
        if url.netloc or url.scheme in {"http", "https", "mailto", "tel"} or not (url.path or url.scheme):
            return set()
        raw = unquote(url.path)
        if url.scheme or raw.startswith("/") or "\\" in raw:
            raise ValueError(f"use a relative public path for {destination!r}")
        matches = set()
        for page in self.pages[source]:
            target = posixpath.normpath(posixpath.join(posixpath.dirname(page), raw))
            if target == ".." or target.startswith("../"):
                raise ValueError(f"local link leaves the public tree from {page}: {destination!r}")
            if target not in self.sources:
                if not image and (target == "." or any(p.startswith(target + "/") for p in self.sources)):
                    continue
                raise ValueError(f"{page} links to unpublished {target!r}. Review {MANIFEST} or fix the link")
            original = self.sources[target]
            if original not in self.files:
                raise ValueError(f"{MANIFEST} maps missing source {original!r} to {target!r}")
            matches.add(original)
        return matches
