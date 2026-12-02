r"""! @file
@brief Hierarchical keywords: read the keyword paths a file carries (Lightroom
lr:hierarchicalSubject "A|B|C", digiKam:TagsList "A/B/C", MWG mwg-kw:Hierarchy
structs) and the path helpers the tag tree uses. Pure functions, no app state.

Hierarchies come from import only: the keyword paths a file carries (written by
Lightroom, digiKam, other MWG tools) or a move in the tag browser. A tag typed in
the app is one tag whatever it holds: "AC/DC" and "24/7" are tags, not paths.

The app's path form (tag_tree.path, tagpath:, the tag browser) joins segments with
"/" and escapes a "/" or "\" inside a segment with a backslash, so a Lightroom
keyword "Music|AC/DC" is the node AC/DC under Music ("Music/AC\/DC"), never three
levels. A typed path may also use Lightroom's "|" between segments (then "/" is
just a character): tagpath:"Music|AC/DC".
"""

## @brief The raw-XMP keys a hierarchy is read from.
LR_KEY = "Xmp.lr.hierarchicalSubject"
DIGIKAM_KEY = "Xmp.digiKam.TagsList"
_MWG_KW = "Xmp.mwg-kw.Keywords/mwg-kw:Hierarchy"
_KW_LEAF = "/mwg-kw:Keyword"
_KW_APPLIED = "/mwg-kw:Applied"
_KW_CHILD = "/mwg-kw:Children["


def _as_list(v):
    """! @brief A raw XMP value as a list of strings."""
    if v is None:
        return []
    items = v if isinstance(v, (list, tuple)) else [v]
    return [str(x) for x in items if str(x).strip()]


def segments(text, seps=("|", "/", "\\")):
    """! @brief Split a keyword path on any of `seps` into stripped, non-empty segments."""
    s = str(text or "")
    for sep in seps[1:]:
        s = s.replace(sep, seps[0])
    return [p.strip() for p in s.split(seps[0]) if p.strip()]


def lr_segments(text):
    """! @brief Segments of a Lightroom path (separator "|" only)."""
    return segments(text, ("|",))


def digikam_segments(text):
    """! @brief Segments of a digiKam path ("/" or a backslash)."""
    return segments(text, ("/", "\\"))


def esc(seg):
    """! @brief One segment in the app's path form: "/" and "\" escaped."""
    return str(seg).replace("\\", "\\\\").replace("/", "\\/")


def join(segs):
    """! @brief The app's form of a path: escaped segments joined with "/"."""
    return "/".join(esc(s) for s in segs)


def split(path):
    """! @brief The segments of a path in the app's form (undoes join)."""
    out, cur, i, s = [], [], 0, str(path or "")
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            cur.append(s[i + 1]); i += 2
            continue
        if c == "/":
            out.append("".join(cur)); cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    return [p.strip() for p in out if p.strip()]


def leaf(path):
    """! @brief The last segment of a path in the app's form."""
    segs = split(path)
    return segs[-1] if segs else ""


def to_lr(segs):
    """! @brief The Lightroom form of a path: "A|B|C"."""
    return "|".join(segs)


def norm_path(text):
    r"""! @brief A typed path in the app's form, or "": "a/b" (the app's form, "\/" a
    slash inside a segment) or Lightroom's "a|b" (then "/" is part of a segment)."""
    t = str(text or "").strip()
    if "|" in t and "\\" not in t:
        return join(lr_segments(t))
    return join(split(t))


def mwg_paths(raw):
    """! @brief Keyword paths of the mwg-kw:Hierarchy tree: every leaf, plus every node
    marked Applied. @return [[segment, ...], ...].
    """
    names = {}
    for k, v in (raw or {}).items():
        if k.startswith(_MWG_KW) and k.endswith(_KW_LEAF):
            s = str(v).strip()
            if s:
                names[k[:-len(_KW_LEAF)]] = s
    if not names:
        return []
    has_child = set()
    for node in names:
        i = node.rfind(_KW_CHILD)
        if i > 0:
            has_child.add(node[:i])
    out = []
    for node in sorted(names):
        applied = str((raw or {}).get(node + _KW_APPLIED, "")).strip().lower() in ("true", "1")
        if node in has_child and not applied:
            continue
        chain, cur = [], node
        while cur:
            if cur not in names:
                chain = []
                break
            chain.append(names[cur])
            i = cur.rfind(_KW_CHILD)
            cur = cur[:i] if i > 0 else ""
        if chain:
            out.append(list(reversed(chain)))
    return out


def paths_from_xmp(raw):
    """! @brief Every keyword path a file's XMP carries (Lightroom, digiKam, MWG),
    de-duplicated by their "/" form, single-segment entries included.
    @return [[segment, ...], ...] in source order.
    """
    found = []
    for v in _as_list((raw or {}).get(LR_KEY)):
        found.append(lr_segments(v))
    for v in _as_list((raw or {}).get(DIGIKAM_KEY)):
        found.append(digikam_segments(v))
    found += mwg_paths(raw)
    seen, out = set(), []
    for segs in found:
        key = join(segs).lower()
        if segs and key not in seen:
            seen.add(key)
            out.append(segs)
    return out


def under(path, node):
    """! @brief True when `path` is `node` or below it (app forms, case-insensitive)."""
    p, n = [x.lower() for x in split(path)], [x.lower() for x in split(node)]
    return bool(n) and p[:len(n)] == n


def moved(path, src, dst):
    """! @brief `path` with its `src` prefix replaced by `dst` (app forms, `dst` the
    node's new full path), or None when it is not under `src`.
    """
    if not under(path, src):
        return None
    return join(split(dst) + split(path)[len(split(src)):])
