"""Check new and redrawn figures and tables against their editable LaTeX sources."""
import argparse
from collections import Counter, namedtuple
from functools import lru_cache
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

if __package__:
    from .git_paths import ROOT, git, paths
    from .release_manifest import MANIFEST, PublicLayout
else:
    from git_paths import ROOT, git, paths
    from release_manifest import MANIFEST, PublicLayout


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
RENDERS = {".png", ".pdf", ".svg", ".jpg", ".jpeg", ".webp", ".gif", ".eps"}
DIAGRAMS = {"mermaid", "plantuml", "dot", "graphviz", "d2"}
TABLE_RULE = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*")
TEX_TABLE = re.compile(r"\\begin\s*\{(?:tabular[x*]?|longtable)\}")
TEX_FIGURE = re.compile(r"\\(?:begin\s*\{(?:picture|tikzpicture|axis|pspicture|circuitikz)\}|tikz\b|addplot\b)")

RULES = (r"\toprule", r"\midrule", r"\bottomrule")

FENCE_OPEN = re.compile(r"^ {0,3}([\x60]{3,}|~{3,})(.*)$")
INDENTED_CODE = re.compile(r"^(?: {4}| {0,3}\t)")
REF_DEF = re.compile(r"^ {0,3}\[((?:\\.|[^\]\n])+)\]:[ \t]*(.*)$")
IMG_OPEN = re.compile(r"<img\b", re.I)
IMG_TAG = re.compile(r"""<img\b(?:[^>"']|"[^"]*"|'[^']*')*>""", re.I)
A_OPEN = re.compile(r"<a\b", re.I)
A_TAG = re.compile(r"""<a\b(?:[^>"']|"[^"]*"|'[^']*')*>""", re.I)


Visual = namedtuple("Visual", "kind name start end raw")
Caption = namedtuple("Caption", "start end command explicit_type declared_type nonempty raw")

FIGURE_ENVS = ("picture", "tikzpicture", "axis", "pspicture", "circuitikz")
TABLE_ENVS = ("tabular", "tabular*", "tabularx", "longtable")
VISUAL_ENV_KINDS = {name: "figure" for name in FIGURE_ENVS} | {name: "table" for name in TABLE_ENVS}
ENV_TOKEN = re.compile(r"\\(begin|end)\s*\{([^}]+)\}")
GROUP_TOKEN = re.compile(r"\\(begin|end)group(?![A-Za-z])")
FLOAT_START = re.compile(r"\\begin\s*\{(figure\*?|table\*?)\}")
CAPTION_SETUP_CMD = re.compile(r"\\captionsetup(?:\*)?(?![A-Za-z])")
CAPTION_CMD = re.compile(r"\\caption(of)?(\*)?(?![A-Za-z])")
CAPTION_SCAN_TOKEN = re.compile(
    r"\\captionsetup(?:\*)?(?![A-Za-z])"
    r"|\\(?:begin|end)group(?![A-Za-z])"
    r"|\\(?:begin|end)\s*\{[^}]+\}"
    r"|\\caption(?:of)?(?:\*)?(?![A-Za-z])"
    r"|[{}]"
)
VISUAL_START = re.compile(
    r"\\begin\s*\{(?P<env>tabular[x*]?|longtable|picture|tikzpicture|axis|pspicture|circuitikz)\}"
    r"|(?P<inc>\\includegraphics\*?(?![A-Za-z]))"
    r"|(?P<tikz>\\tikz(?![A-Za-z]))"
    r"|(?P<addplot>\\addplot(?![A-Za-z]))"
)
LONGTABLE_RULE = re.compile(
    r"\\(?:toprule|midrule|bottomrule|hline|endfirsthead|endhead|endfoot|endlastfoot)(?![A-Za-z])"
)
VISUAL_SPEC = {
    "figure": (
        "below the figure",
        "above the figure",
        r"\captionof{figure} or \captionof*{figure}",
    ),
    "table": (
        "above the table",
        "below the table",
        r"\captionof{table} or \captionof*{table}",
    ),
}
MD_LABEL = r"(?:图|表|Figure|Fig\.?|Table)\s*[A-Z]?\d+(?:[.-]\d+)*[A-Z]?"
MD_CAPTION = re.compile(
    rf"^\s*(?:(?:>\s*|[*_]{{1,2}}|#{{1,6}}\s+)+{MD_LABEL}(?!\d)|"
    rf"{MD_LABEL}\s*[:：.．、　]|(?:图注|表注|caption)\s*[:：])",
    re.I,
)


def _strip_comments(text):
    return re.sub(r"((?:^|[^\\])(?:\\\\)*)%[^\n]*", r"\1", text)


def _lineno_at(text, offset):
    return text.count("\n", 0, offset) + 1


def _table_data(clean):
    """Keep nested data grids and distinguish layout in the document preamble."""
    body = re.search(r"\\begin\s*\{document\}", clean)
    author_groups = []
    if body:
        for author in re.finditer(r"\\author\s*(?=\{)", clean[:body.start()]):
            _, end = _read_braced(clean, author.end())
            if end <= body.start():
                author_groups.append((author.start(), end))
    for match in TEX_TABLE.finditer(clean):
        if any(start < match.start() < end for start, end in author_groups):
            continue
        name = ENV_TOKEN.match(clean, match.start())[2]
        end = _find_matching_end(clean, name, match.end())
        if end is None:
            continue
        raw = clean[match.start():end]
        if not _is_table_layout(raw):
            yield match.start(), raw


def _is_table_layout(raw):
    """Identify a caption row above two or more independent data grids."""
    grids = list(TEX_TABLE.finditer(raw))
    if len(grids) < 3:
        return False
    header = raw[:grids[1].start()]
    panels = list(re.finditer(r"\\begin\s*\{minipage\}", header))
    if len(panels) != len(grids) - 1 or len(_find_captions(header)) != len(panels):
        return False
    previous_end = 0
    for panel in panels:
        end = _find_matching_end(header, "minipage", panel.end())
        if end is None or panel.start() < previous_end:
            return False
        captions = _find_captions(header[panel.end():end])
        if len(captions) != 1 or not captions[0].nonempty:
            return False
        previous_end = end
    return True


def tex_tables(text):
    """Return a Counter of tabular/longtable data blocks with comments stripped."""
    return Counter(block for _, block in _table_data(_strip_comments(text)))


def _first_missing_booktabs_lineno(text):
    clean = _strip_comments(text)
    for pos, block in _table_data(clean):
        if not all(rule in block for rule in RULES):
            return _lineno_at(clean, pos)
    return 1


def _is_escaped(text, pos):
    backslashes = 0
    i = pos - 1
    while i >= 0 and text[i] == "\\":
        backslashes += 1
        i -= 1
    return backslashes % 2 == 1


def _skip_ws(text, pos):
    while pos < len(text) and text[pos].isspace():
        pos += 1
    return pos


def _read_bracketed(text, pos):
    if pos >= len(text) or text[pos] != "[":
        return None, pos
    depth = 0
    i = pos + 1
    while i < len(text):
        ch = text[i]
        if ch in "{}" and not _is_escaped(text, i):
            depth += 1 if ch == "{" else -1
            depth = max(depth, 0)
        elif ch == "]" and depth == 0 and not _is_escaped(text, i):
            return text[pos + 1:i], i + 1
        i += 1
    return None, pos


def _read_braced(text, pos):
    if pos >= len(text) or text[pos] != "{":
        return None, pos
    depth = 1
    i = pos + 1
    while i < len(text):
        ch = text[i]
        if ch == "{" and not _is_escaped(text, i):
            depth += 1
        elif ch == "}" and not _is_escaped(text, i):
            depth -= 1
            if depth == 0:
                return text[pos + 1:i], i + 1
        i += 1
    return None, pos


def _read_semicolon_stmt(text, pos):
    depth = 0
    i = pos
    while i < len(text):
        ch = text[i]
        if ch == "{" and not _is_escaped(text, i):
            depth += 1
        elif ch == "}" and depth > 0 and not _is_escaped(text, i):
            depth -= 1
        elif ch == ";" and depth == 0 and not _is_escaped(text, i):
            return i + 1
        i += 1
    return len(text)


def _find_matching_end(text, env_name, open_end):
    depth = 1
    for match in ENV_TOKEN.finditer(text, open_end):
        if match.group(2) == env_name:
            depth += 1 if match.group(1) == "begin" else -1
            if depth == 0:
                return match.end()
    return None


def _compact_snippet(text, limit=72):
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[:limit - 3].rstrip() + "..."


def _caption_type(caption):
    return caption.explicit_type if caption.explicit_type is not None else caption.declared_type


def _split_top_level_commas(text):
    parts = []
    start = 0
    depth = 0
    for i, ch in enumerate(text):
        if ch == "{" and not _is_escaped(text, i):
            depth += 1
        elif ch == "}" and depth > 0 and not _is_escaped(text, i):
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _extract_captionsetup_type(options_text):
    found = False
    declared = None
    for item in _split_top_level_commas(options_text):
        match = re.match(r"^\s*type\*?\s*=\s*(.*?)\s*$", item, re.S)
        if not match:
            continue
        value = match.group(1).strip()
        if value.startswith("{") and value.endswith("}"):
            value = value[1:-1].strip()
        found = True
        declared = value.lower() or None
    return found, declared


def _pop_scope(stack, kind, name=None):
    for idx in range(len(stack) - 1, 0, -1):
        if stack[idx][0] == kind and (name is None or stack[idx][1] == name):
            del stack[idx:]
            return


def _find_captions(text):
    captions = []
    stack = [["root", None, None]]
    pos = 0
    while True:
        match = CAPTION_SCAN_TOKEN.search(text, pos)
        if not match:
            break
        if _is_escaped(text, match.start()):
            pos = match.start() + 1
            continue
        tok = match.group(0)
        if tok == "{":
            stack.append(["brace", None, stack[-1][2]])
            pos = match.end()
        elif tok == "}":
            if stack[-1][0] == "brace":
                stack.pop()
            pos = match.end()
        elif CAPTION_SETUP_CMD.match(text, match.start()):
            cursor = _skip_ws(text, match.end())
            opt_arg, cursor = _read_bracketed(text, cursor)
            cursor = _skip_ws(text, cursor)
            opts, end_pos = _read_braced(text, cursor)
            if opts is None:
                pos = match.end()
                continue
            if opt_arg is None:
                has_type, declared = _extract_captionsetup_type(opts)
                if has_type:
                    stack[-1][2] = declared
            pos = end_pos
        elif GROUP_TOKEN.match(text, match.start()):
            grp = GROUP_TOKEN.match(text, match.start())
            if grp.group(1) == "begin":
                stack.append(["group", None, stack[-1][2]])
            else:
                _pop_scope(stack, "group")
            pos = match.end()
        elif ENV_TOKEN.match(text, match.start()):
            env = ENV_TOKEN.match(text, match.start())
            if env.group(1) == "begin":
                stack.append(["env", env.group(2), stack[-1][2]])
            else:
                _pop_scope(stack, "env", env.group(2))
            pos = match.end()
        else:
            cap_match = CAPTION_CMD.match(text, match.start())
            is_of = bool(cap_match.group(1))
            cursor = _skip_ws(text, cap_match.end())
            explicit_type = None
            if is_of:
                raw_type, cursor = _read_braced(text, cursor)
                if raw_type is None:
                    pos = cap_match.end()
                    continue
                explicit_type = raw_type.strip().lower()
                cursor = _skip_ws(text, cursor)
            _, cursor = _read_bracketed(text, cursor)
            cursor = _skip_ws(text, cursor)
            body, end_pos = _read_braced(text, cursor)
            if body is None:
                pos = cap_match.end()
                continue
            nonempty = bool(re.sub(r"[\s{}]+", "", body))
            captions.append(Caption(
                start=cap_match.start(),
                end=end_pos,
                command=cap_match.group(0),
                explicit_type=explicit_type,
                declared_type=stack[-1][2],
                nonempty=nonempty,
                raw=text[cap_match.start():end_pos],
            ))
            pos = end_pos
    return captions


def _find_visuals(text, kinds=("figure", "table")):
    visuals = []
    pos = 0
    while True:
        match = VISUAL_START.search(text, pos)
        if not match:
            break
        env = match.group("env")
        if env:
            kind = VISUAL_ENV_KINDS[env]
            end_pos = _find_matching_end(text, env, match.end())
            if end_pos is None:
                pos = match.end()
                continue
            if kind == "table" and _is_table_layout(text[match.start():end_pos]):
                pos = match.end()
                continue
            if kind in kinds:
                visuals.append(Visual(kind, env, match.start(), end_pos, text[match.start():end_pos]))
                pos = end_pos
            else:
                pos = match.end()
            continue
        if "figure" not in kinds:
            pos = match.end()
            continue
        if match.group("inc"):
            cursor = _skip_ws(text, match.end())
            _, cursor = _read_bracketed(text, cursor)
            cursor = _skip_ws(text, cursor)
            arg, end_pos = _read_braced(text, cursor)
            if arg is None:
                pos = match.end()
                continue
            visuals.append(Visual("figure", "includegraphics", match.start(), end_pos, text[match.start():end_pos]))
            pos = end_pos
        elif match.group("tikz"):
            cursor = _skip_ws(text, match.end())
            _, cursor = _read_bracketed(text, cursor)
            cursor = _skip_ws(text, cursor)
            body, end_pos = _read_braced(text, cursor)
            if body is None:
                end_pos = _read_semicolon_stmt(text, cursor)
            visuals.append(Visual("figure", "tikz", match.start(), end_pos, text[match.start():end_pos]))
            pos = end_pos
        elif match.group("addplot"):
            end_pos = _read_semicolon_stmt(text, match.end())
            visuals.append(Visual("figure", "addplot", match.start(), end_pos, text[match.start():end_pos]))
            pos = end_pos
    return visuals


def _find_floats(body):
    floats = []
    pos = 0
    while True:
        match = FLOAT_START.search(body, pos)
        if not match:
            break
        env = match.group(1)
        end_pos = _find_matching_end(body, env, match.end())
        if end_pos is None:
            pos = match.end()
            continue
        inner_end = body.rfind(r"\end", match.end(), end_pos)
        floats.append((env, match.start(), end_pos, body[match.end():inner_end]))
        pos = end_pos
    return floats


def _check_float(env, inner_text):
    expected_kind = "figure" if env.startswith("figure") else "table"
    expected_where, wrong_where, _ = VISUAL_SPEC[expected_kind]
    visuals = _find_visuals(inner_text, kinds=(expected_kind,))
    captions = _find_captions(inner_text)
    if visuals:
        obj = f"{env} ({visuals[0].name}: {_compact_snippet(visuals[0].raw)})"
    else:
        obj = f"{env} ({_compact_snippet(inner_text)})"
    fix_cmd = rf"\caption or \captionof{{{expected_kind}}} (or starred variant)"

    issues = []
    wrong_type = [c for c in captions if _caption_type(c) is not None and _caption_type(c) != expected_kind]
    matching = [c for c in captions if _caption_type(c) is None or _caption_type(c) == expected_kind]
    valid = [c for c in matching if c.nonempty]
    empty = [c for c in matching if not c.nonempty]

    for c in wrong_type:
        cap_desc = (
            f"{c.command}{{{c.explicit_type}}}"
            if c.explicit_type is not None
            else f"{c.command} with declared type {c.declared_type}"
        )
        issues.append(
            f"{obj}: uses {cap_desc} inside {env}; "
            f"replace with a nonempty {fix_cmd} {expected_where}"
        )
    if not valid:
        if not wrong_type:
            if empty:
                issues.append(f"{obj}: has an empty caption; provide a nonempty {fix_cmd} {expected_where}")
            else:
                issues.append(f"{obj}: missing a nonempty caption; add {fix_cmd} {expected_where}")
        return issues

    if visuals:
        if expected_kind == "figure":
            last_end = max(v.end for v in visuals)
            if not any(c.start >= last_end for c in valid):
                issues.append(
                    f"{obj}: caption is placed {wrong_where}; "
                    f"move a nonempty {fix_cmd} {expected_where}"
                )
        else:
            first_start = min(v.start for v in visuals)
            if not any(c.end <= first_start for c in valid):
                issues.append(
                    f"{obj}: caption is placed {wrong_where}; "
                    f"move a nonempty {fix_cmd} {expected_where}"
                )
    return issues


def _longtable_rule_pos(visual):
    match = LONGTABLE_RULE.search(visual.raw)
    return visual.start + match.start() if match else visual.end


def _format_standalone_issue(visual, on_expected_side, caption=None):
    expected_where, wrong_where, fix_cmd = VISUAL_SPEC[visual.kind]
    if visual.name == "longtable":
        fix_cmd = rf"{fix_cmd}, or a top \caption"
    obj = f"standalone {visual.kind} ({visual.name}: {_compact_snippet(visual.raw)})"
    if caption is None:
        return f"{obj}: missing a nonempty caption; add {fix_cmd} {expected_where}"

    cap_type = _caption_type(caption)
    if cap_type is not None and cap_type != visual.kind:
        where_note = "" if on_expected_side else f" {wrong_where}"
        cap_desc = (
            f"{caption.command}{{{caption.explicit_type}}}"
            if caption.explicit_type is not None
            else f"{caption.command} with declared type {caption.declared_type}"
        )
        return (
            f"{obj}: uses {cap_desc}{where_note} instead of a {visual.kind} caption; "
            f"change it to a nonempty {fix_cmd} {expected_where}"
        )
    if not caption.nonempty:
        type_arg = f"{{{caption.explicit_type}}}" if caption.explicit_type else ""
        where_note = "" if on_expected_side else f" placed {wrong_where}"
        return (
            f"{obj}: has an empty {caption.command}{type_arg}{where_note}; "
            f"provide a nonempty {fix_cmd} {expected_where}"
        )
    if cap_type is None:
        if visual.name == "longtable" and not on_expected_side:
            return (
                f"{obj}: {caption.command} is placed {wrong_where}; "
                f"move it above the table header or use a nonempty {fix_cmd} {expected_where}"
            )
        where_note = "" if on_expected_side else f" {wrong_where}"
        return (
            f"{obj}: uses {caption.command} without an explicit {visual.kind} type{where_note}; "
            f"replace with a nonempty {fix_cmd} {expected_where}"
        )
    cap_desc = (
        f"{caption.command}{{{caption.explicit_type}}}"
        if caption.explicit_type is not None
        else f"{caption.command} (type={caption.declared_type})"
    )
    return (
        f"{obj}: {cap_desc} is placed {wrong_where}; "
        f"move a nonempty {fix_cmd} {expected_where}"
    )


def _check_standalone(remainder):
    visuals = _find_visuals(remainder, kinds=("figure", "table"))
    all_captions = _find_captions(remainder)
    if not visuals:
        if TEX_FIGURE.search(remainder) and not any(_caption_type(c) == "figure" and c.nonempty for c in all_captions):
            return [
                f"standalone figure ({_compact_snippet(remainder)}): "
                r"missing a nonempty caption; add \captionof{figure} or \captionof*{figure} below the figure"
            ]
        return []

    external = []
    longtable_caps = {}
    for cid, cap in enumerate(all_captions):
        owner = next((idx for idx, vis in enumerate(visuals) if vis.start < cap.start and cap.end < vis.end), None)
        if owner is None:
            external.append((cid, cap))
        elif visuals[owner].name == "longtable":
            longtable_caps.setdefault(owner, []).append((cid, cap))

    used = set()
    bound = set()
    for idx, vis in enumerate(visuals):
        if vis.kind == "figure":
            gap_end = visuals[idx + 1].start if idx + 1 < len(visuals) else len(remainder)
            match = next(
                (
                    (cid, cap)
                    for cid, cap in external
                    if cid not in used and vis.end <= cap.start and cap.end <= gap_end
                    and _caption_type(cap) == "figure" and cap.nonempty
                ),
                None,
            )
            if match is not None:
                used.add(match[0])
                bound.add(idx)
            continue

        if vis.name == "longtable":
            rule_pos = _longtable_rule_pos(vis)
            internal = next(
                (
                    (cid, cap)
                    for cid, cap in longtable_caps.get(idx, ())
                    if cid not in used and _caption_type(cap) in (None, "table")
                    and cap.nonempty and cap.end <= rule_pos
                ),
                None,
            )
            if internal is not None:
                used.add(internal[0])
                bound.add(idx)
                continue

        gap_start = visuals[idx - 1].end if idx > 0 else 0
        above = [
            (cid, cap)
            for cid, cap in external
            if cid not in used and gap_start <= cap.start and cap.end <= vis.start
            and _caption_type(cap) == "table" and cap.nonempty
        ]
        if above:
            used.add(above[-1][0])
            bound.add(idx)

    unmatched = [idx for idx in range(len(visuals)) if idx not in bound]
    if not unmatched:
        return []

    def unused_in(span):
        return [(cid, cap) for cid, cap in external if cid not in used and span[0] <= cap.start and cap.end <= span[1]]

    def pick_nearest(vis, candidates):
        return candidates[0] if vis.kind == "figure" else candidates[-1]

    explained = {}
    for idx in unmatched:
        vis = visuals[idx]
        before_gap = (visuals[idx - 1].end if idx > 0 else 0, vis.start)
        after_gap = (vis.end, visuals[idx + 1].start if idx + 1 < len(visuals) else len(remainder))
        expected_gap = after_gap if vis.kind == "figure" else before_gap
        opposite_gap = before_gap if vis.kind == "figure" else after_gap

        if vis.name == "longtable":
            internal_unused = [(cid, cap) for cid, cap in longtable_caps.get(idx, ()) if cid not in used]
            if internal_unused:
                cid, cap = internal_unused[0]
                used.add(cid)
                on_top = cap.end <= _longtable_rule_pos(vis)
                explained[idx] = _format_standalone_issue(vis, on_expected_side=on_top, caption=cap)
                continue

        expected_candidates = unused_in(expected_gap)
        if expected_candidates:
            cid, cap = pick_nearest(vis, expected_candidates)
            used.add(cid)
            explained[idx] = _format_standalone_issue(vis, on_expected_side=True, caption=cap)
            continue

        same_type_opposite = [
            (cid, cap) for cid, cap in unused_in(opposite_gap) if _caption_type(cap) == vis.kind
        ]
        if same_type_opposite:
            cid, cap = pick_nearest(vis, same_type_opposite)
            used.add(cid)
            explained[idx] = _format_standalone_issue(vis, on_expected_side=False, caption=cap)

    for idx in unmatched:
        if idx in explained:
            continue
        vis = visuals[idx]
        opposite_gap = (
            (visuals[idx - 1].end if idx > 0 else 0, vis.start)
            if vis.kind == "figure"
            else (vis.end, visuals[idx + 1].start if idx + 1 < len(visuals) else len(remainder))
        )
        other_opposite = unused_in(opposite_gap)
        if other_opposite:
            cid, cap = pick_nearest(vis, other_opposite)
            used.add(cid)
            explained[idx] = _format_standalone_issue(vis, on_expected_side=False, caption=cap)
        else:
            explained[idx] = _format_standalone_issue(vis, on_expected_side=True, caption=None)

    return [explained[idx] for idx in unmatched]


def missing_captions(text):
    """Count caption errors for floats and standalone TeX figures and tables."""
    body = _strip_comments(text)
    body = re.split(r"\\begin\s*\{document\}", body, maxsplit=1)[-1]
    body = re.split(r"\\end\s*\{document\}", body, maxsplit=1)[0]

    issues = Counter()
    floats = _find_floats(body)
    pieces = []
    cursor = 0
    for env, start, end, inner_text in floats:
        for issue in _check_float(env, inner_text):
            issues[issue] += 1
        pieces.append(body[cursor:start])
        pieces.append(re.sub(r"[^\n]", " ", body[start:end]))
        cursor = end
    pieces.append(body[cursor:])
    remainder = "".join(pieces)

    for issue in _check_standalone(remainder):
        issues[issue] += 1
    return issues


def is_document(asset, tex):
    """Return True if asset is a compiled multi-section TeX document PDF."""
    return (
        Path(asset).suffix.lower() == ".pdf"
        and not {"figures", "tables"} & set(Path(asset).parts)
        and r"\documentclass" in tex
        and re.search(r"\\(?:(?:section|chapter)\*?|input|include)\s*\{", tex)
    )


def _normalize_label(label):
    return " ".join(label.split()).casefold()


def _parse_ref_dest(rest):
    if rest.startswith("<"):
        match = re.match(r'^<([^>\n]+)>(?:\s+(?:"[^"]*"|\'[^\']*\'|\([^)]*\)))?\s*$', rest)
        return match.group(1).strip() if match else None
    match = re.match(r'^(\S+?)(?:\s+(?:"[^"]*"|\'[^\']*\'|\([^)]*\)))?\s*$', rest)
    return match.group(1) if match else None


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


def _fence_open(line):
    match = FENCE_OPEN.match(line)
    if not match:
        return None
    delimiter, info = match.groups()
    if delimiter[0] == "`" and "`" in info:
        return None
    return delimiter, info


def _has_unclosed_tag(text, open_re, full_re):
    last = None
    for match in open_re.finditer(text):
        last = match
    return last is not None and full_re.match(text, last.start()) is None


def _find_closing_bracket(text, open_pos):
    depth = 1
    i = open_pos + 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _read_inline_dest(text, pos):
    n = len(text)
    if pos >= n or text[pos] != "(":
        return None, pos
    i = pos + 1
    while i < n and text[i] in (" ", "\t"):
        i += 1
    if i >= n:
        return None, pos
    if text[i] == "<":
        end_angle = i + 1
        while end_angle < n and text[end_angle] not in (">", "\n"):
            if text[end_angle] == "\\" and end_angle + 1 < n:
                end_angle += 2
                continue
            end_angle += 1
        if end_angle >= n or text[end_angle] != ">":
            return None, pos
        dest = text[i + 1:end_angle].strip()
        i = end_angle + 1
    else:
        start = i
        depth = 0
        while i < n:
            ch = text[i]
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch in (" ", "\t", "\n"):
                break
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    dest = text[start:i]
                    return (dest, i + 1) if dest else (None, pos)
                depth -= 1
            i += 1
        dest = text[start:i]
    if not dest:
        return None, pos
    while i < n and text[i] in (" ", "\t"):
        i += 1
    if i < n and text[i] in ('"', "'", "("):
        quote = ")" if text[i] == "(" else text[i]
        i += 1
        while i < n and text[i] != quote:
            if text[i] == "\\" and i + 1 < n:
                i += 2
                continue
            if text[i] == "\n":
                return None, pos
            i += 1
        if i >= n or text[i] != quote:
            return None, pos
        i += 1
        while i < n and text[i] in (" ", "\t"):
            i += 1
    if i < n and text[i] == ")":
        return dest, i + 1
    return None, pos


def _scan_links_and_images(text):
    items = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\" and i + 1 < n:
            i += 2
            continue
        is_image = text[i] == "!" and i + 1 < n and text[i + 1] == "["
        if is_image:
            bracket_pos = i + 1
        elif text[i] == "[":
            bracket_pos = i
        else:
            i += 1
            continue
        if bracket_pos + 1 < n and text[bracket_pos + 1] == "[":
            close_wiki = text.find("]]", bracket_pos + 2)
            if close_wiki != -1:
                target = text[bracket_pos + 2:close_wiki].split("|", 1)[0].strip()
                if target:
                    items.append(("image" if is_image else "wikilink", target))
                i = close_wiki + 2
                continue
        close_pos = _find_closing_bracket(text, bracket_pos)
        if close_pos == -1:
            i = bracket_pos + 1
            continue
        inner = text[bracket_pos + 1:close_pos]
        after = close_pos + 1
        if after < n and text[after] == "(":
            dest, end_pos = _read_inline_dest(text, after)
            if dest is not None:
                items.append(("image" if is_image else "link", dest))
                items.extend(_scan_links_and_images(inner))
                i = end_pos
                continue
        if after < n and text[after] == "[":
            ref_close = _find_closing_bracket(text, after)
            if ref_close != -1:
                ref_label = text[after + 1:ref_close]
                label = ref_label if ref_label else inner
                if label.strip():
                    items.append(("ref_image" if is_image else "ref_link", label))
                items.extend(_scan_links_and_images(inner))
                i = ref_close + 1
                continue
        if inner.strip():
            items.append(("ref_image" if is_image else "ref_link", inner))
        items.extend(_scan_links_and_images(inner))
        i = after
    return items


class _HtmlLinks(HTMLParser):
    def __init__(self, lines):
        super().__init__()
        self.lines = lines
        self.items = []
        self.containers = []
        self.feed("\n".join(lines))
        self.close()

    def handle_starttag(self, tag, attrs):
        line = self.getpos()[0]
        if not self.containers and INDENTED_CODE.match(self.lines[line - 1]):
            return
        if tag in {"div", "p", "picture", "a", "details", "figure"}:
            self.containers.append(tag)
        if tag in {"img", "a"}:
            attribute = "src" if tag == "img" else "href"
            target = (dict(attrs).get(attribute) or "").strip()
            if target:
                self.items.append((line, "image" if tag == "img" else "link", target))

    def handle_endtag(self, tag):
        if tag in self.containers:
            self.containers.remove(tag)


def markdown_visuals(text, *, links_only=False):
    """Read Markdown and HTML links, preserving whole table blocks only for source checks."""
    lines = text.splitlines()
    definitions = {}
    items = []
    html_lines = [""] * len(lines)
    i = 0
    while i < len(lines):
        start = i
        line = lines[i]
        i += 1
        fence = _fence_open(line)
        if fence:
            delimiter, info = fence
            close = re.compile(r"^ {0,3}" + delimiter[0] + "{" + str(len(delimiter)) + r",}[ \t]*$")
            while i < len(lines) and not close.fullmatch(lines[i]):
                i += 1
            i = min(i + 1, len(lines))
            if info.strip().lower() in DIAGRAMS:
                items.append((start + 1, "diagram", "\n".join(lines[start:i])))
            continue
        if INDENTED_CODE.match(line):
            html_lines[start] = _strip_inline_code(line)
            continue
        if not links_only and "|" in line and i < len(lines) and TABLE_RULE.fullmatch(lines[i]) and "|" in lines[i]:
            i += 1
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                i += 1
            items.append((start + 1, "table", "\n".join(lines[start:i])))
            continue
        ref_def = REF_DEF.match(line)
        if ref_def:
            label, rest = ref_def.groups()
            rest = rest.strip()
            used_next = False
            if not rest and i < len(lines) and lines[i].strip():
                if not _fence_open(lines[i]) and not REF_DEF.match(lines[i]):
                    rest = lines[i].strip()
                    used_next = True
            dest = _parse_ref_dest(rest) if rest else None
            if dest:
                definitions.setdefault(_normalize_label(label), (start + 1, dest))
                if used_next:
                    i += 1
                continue
        cleaned = _strip_inline_code(line)
        if MD_CAPTION.match(cleaned) or re.search(r"<(?:figcaption|caption)\b", cleaned, re.I):
            items.append((start + 1, "caption", cleaned))
        while (_has_unclosed_tag(cleaned, IMG_OPEN, IMG_TAG)
               or _has_unclosed_tag(cleaned, A_OPEN, A_TAG)) and i < len(lines):
            next_line = lines[i]
            if not next_line.strip() or _fence_open(next_line):
                break
            cleaned += "\n" + _strip_inline_code(next_line)
            i += 1
        if re.search(r"<(?:table|svg|canvas)\b", cleaned, re.I):
            items.append((start + 1, "inline graphic or table", cleaned))
        html_lines[start:i] = cleaned.split("\n")
        stripped_tags = A_TAG.sub("", IMG_TAG.sub("X", cleaned))
        for kind, target in _scan_links_and_images(stripped_tags):
            items.append((start + 1, kind, target))
    items.extend(_HtmlLinks(html_lines).items)
    referenced = set()
    for line_no, kind, value in items:
        if kind in {"ref_image", "ref_link"}:
            label = _normalize_label(value)
            if label in definitions:
                referenced.add(label)
                yield line_no, "image" if kind == "ref_image" else "link", definitions[label][1]
        elif not links_only or kind in {"link", "image"}:
            yield line_no, "link" if kind == "wikilink" else kind, value
    if links_only:
        for label, (line_no, target) in definitions.items():
            if label not in referenced:
                yield line_no, "link", target


def _is_literature_pdf(path):
    return path.is_relative_to(Path("research/literature")) and path.suffix.lower() == ".pdf"


def _has_head(repo_root):
    return subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"],
        cwd=repo_root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode == 0


def check(base, revision, root=None, check_all=False):
    """Return sorted error strings for visual assets lacking editable LaTeX sources."""
    repo_root = ROOT if root is None else root
    if __package__:
        from .git_paths import ensure_git_repo
    else:
        from git_paths import ensure_git_repo
    ensure_git_repo(repo_root)
    if revision and revision != ":":
        files = paths("ls-tree", "-rz", "--name-only", revision, cwd=repo_root)
    else:
        args = ["ls-files", "--cached", "-z"]
        if revision is None:
            args.extend(["--others", "--exclude-standard"])
        files = paths(*args, cwd=repo_root)
        if revision is None:
            files -= paths("ls-files", "--deleted", "-z", cwd=repo_root)

    if check_all:
        changed = set(files)
        old_files = set()
    else:
        diff = ["diff", "--no-renames", "--name-only", "-z"]
        revisions = ["--cached", base] if revision == ":" else [base, revision] if revision else [base]
        changed = paths(*diff, *revisions, "--", cwd=repo_root)
        if revision is None:
            changed |= paths("ls-files", "--others", "--exclude-standard", "-z", cwd=repo_root)
        old_files = paths("ls-tree", "-rz", "--name-only", base, cwd=repo_root)

    errors = set()
    checked_sources = set()

    @lru_cache(maxsize=None)
    def read(rev, name):
        if rev is None:
            return (repo_root / name).read_text(encoding="utf-8")
        prefix = "" if rev == ":" else rev
        return git("show", f"{prefix}:{name}", cwd=repo_root).decode("utf-8")

    def check_new_tex_tables(name, tex_text):
        old = tex_tables(read(base, name)) if name in old_files else Counter()
        for block in tex_tables(tex_text) - old:
            if not all(rule in block for rule in RULES):
                lineno = _first_missing_booktabs_lineno(tex_text)
                errors.add(
                    f"{name}:{lineno}: use booktabs rules (\\toprule, \\midrule, \\bottomrule) in the new or redrawn table"
                )

    def source_check(asset, ref_loc=None):
        if asset in checked_sources:
            return
        checked_sources.add(asset)
        asset_path = Path(asset)
        if _is_literature_pdf(asset_path):
            return
        source = asset_path.with_suffix(".tex").as_posix()
        if source not in files:
            loc = ref_loc or f"{asset}:1"
            errors.add(
                f"{loc}: missing editable LaTeX source {source} for {asset}; "
                f"create {source} and compile {asset} from it"
            )
            return
        tex = _strip_comments(read(revision, source))
        if is_document(asset, tex):
            check_new_tex_tables(source, tex)
            return
        for issue in missing_captions(tex):
            errors.add(f"{source}:1: {issue}")
        if TEX_TABLE.search(tex):
            blocks = tex_tables(tex)
            if not blocks or any(not all(rule in block for rule in RULES) for block in blocks):
                lineno = _first_missing_booktabs_lineno(tex)
                errors.add(
                    f"{source}:{lineno}: use booktabs rules (\\toprule, \\midrule, \\bottomrule) in the table source"
                )
        elif not TEX_FIGURE.search(tex):
            errors.add(
                f"{source}:1: expected editable LaTeX figure or table content; "
                "add a figure/table environment matching the rendered asset"
            )

    public = PublicLayout(files, lambda name: read(revision, name))
    remapped_pages = public.pages.keys() & files if MANIFEST in changed else set()
    changed.update(remapped_pages)

    def local_render_assets(md_path, value, kind, line):
        url = urlsplit(value)
        if url.scheme or url.netloc or not url.path:
            return set(), bool(url.scheme or url.netloc)
        asset = Path(os.path.normpath(md_path.parent / unquote(url.path))).as_posix()
        if Path(asset).suffix.lower() not in RENDERS:
            return set(), False
        name = md_path.as_posix()
        if name in public.pages:
            try:
                return public.resolve(name, value, image=kind == "image"), False
            except ValueError as error:
                errors.add(f"{name}:{line}: {error}")
                return set(), False
        return {asset}, False

    deleted_renders = {
        name for name in changed
        if name not in files
        and Path(name).suffix.lower() in RENDERS
    }

    for name in sorted(changed):
        path = Path(name)
        ext = path.suffix.lower()
        if _is_literature_pdf(path):
            continue
        if ext == ".tex":
            if name in files:
                tex = read(revision, name)
                check_new_tex_tables(name, tex)
                previous = missing_captions(read(base, name)) if name in old_files else Counter()
                for issue in missing_captions(tex) - previous:
                    errors.add(f"{name}:1: {issue}")
            for suffix in RENDERS:
                sibling = path.with_suffix(suffix).as_posix()
                if sibling in files:
                    source_check(sibling)
            continue
        if name not in files:
            continue
        if ext in RENDERS:
            source_check(name)
        elif ext in {".mmd", ".mermaid", ".puml", ".dot", ".d2"}:
            errors.add(f"{name}:1: author the diagram in LaTeX (.tex) instead of {ext}")
        elif ext in {".md", ".markdown"}:
            previous = Counter((kind, value) for _, kind, value in markdown_visuals(read(base, name))) if name in old_files else Counter()
            for line, kind, value in markdown_visuals(read(revision, name)):
                key = kind, value
                is_baseline = bool(previous[key])
                if is_baseline:
                    previous[key] -= 1
                if kind == "caption":
                    if not is_baseline:
                        errors.add(
                            f"{name}:{line}: move the caption into the LaTeX source and recompile the visual"
                        )
                    continue
                if kind in {"diagram", "table", "inline graphic or table"}:
                    if not is_baseline:
                        errors.add(
                            f"{name}:{line}: replace the Markdown {kind} with a rendered LaTeX figure/table and .tex source"
                        )
                    continue
                if kind not in {"image", "link"}:
                    continue
                assets, is_external = local_render_assets(path, value, kind, line)
                if is_external:
                    if kind == "image" and not is_baseline:
                        errors.add(
                            f"{name}:{line}: use a repository-local LaTeX figure and .tex source instead of external image {value!r}"
                        )
                    continue
                for asset in assets:
                    if asset not in files:
                        errors.add(
                            f"{name}:{line}: missing rendered figure or table {asset}; "
                            "compile the figure/table or fix the link path"
                        )
                    elif kind == "image" and (not is_baseline or name in remapped_pages):
                        source_check(asset, ref_loc=f"{name}:{line}")

    if deleted_renders:
        for md_name in sorted(files):
            if md_name in changed:
                continue
            md_path = Path(md_name)
            if md_path.suffix.lower() not in {".md", ".markdown"}:
                continue
            for line, kind, value in markdown_visuals(read(revision, md_name)):
                if kind not in {"image", "link"}:
                    continue
                assets, _ = local_render_assets(md_path, value, kind, line)
                for asset in assets & deleted_renders:
                    errors.add(
                        f"{md_name}:{line}: missing rendered figure or table {asset}; "
                        "restore the asset or remove the stale reference"
                    )
    return sorted(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--staged", action="store_true")
    modes.add_argument("--merge-request", action="store_true")
    modes.add_argument("--all", action="store_true", help="check all repository files against visual source rules")
    options = parser.parse_args()
    if options.merge_request:
        baseline = os.environ["CI_MERGE_REQUEST_DIFF_BASE_SHA"]
        target = os.environ.get("CI_MERGE_REQUEST_SOURCE_BRANCH_SHA") or os.environ["CI_COMMIT_SHA"]
    else:
        baseline = "HEAD" if _has_head(ROOT) else EMPTY_TREE
        target = ":" if options.staged else None
    try:
        failures = check(baseline, target, check_all=options.all)
    except ValueError as error:
        sys.exit(str(error))
    if failures:
        sys.exit("\n".join(failures))
    print("OK: changed figures and tables have editable LaTeX sources")
