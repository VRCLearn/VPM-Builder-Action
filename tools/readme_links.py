"""Resolve repository links in the README copied into release archives."""

import posixpath
import re
from urllib.parse import quote, unquote


# Match destinations without serializing the rest of the Markdown or HTML.
TOKENS = re.compile(
    r"(?P<skip>^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}(?P=fence)[`~]*[ \t]*\r?$|\Z)"
    r"|^(?:    |\t)[^\n]*|<!--.*?-->|<(?P<tag>pre|code|script|style)\b[^>]*>.*?</(?P=tag)>"
    r"|(?P<ticks>`+)[^`]*?(?P=ticks))"
    r"|(?P<html><[a-z][\w:-]*\b(?:[^'\">]|\"[^\"]*\"|'[^']*')*>)"
    r"|(?P<prefix>!\[[^\[\]\n]*\]\(\s*|\]\(\s*|^ {0,3}\[[^\]\n]+\]:[ \t]*)"
    r"(?:<(?P<angle>[^>\n]+)>|(?P<url>(?:[^\s()\\]|\\.|\([^\n()]*\))+))",
    re.MULTILINE | re.DOTALL | re.IGNORECASE,
)
ATTRIBUTE = re.compile(
    r"""\s(?P<attr>href|src)\s*=\s*(?:"(?P<double>[^"]*)"|'(?P<single>[^']*)'|(?P<bare>[^\s>]+))""",
    re.IGNORECASE,
)


def release_readme(data, root, directory, repository, version):
    """Use the source README's location, even for a package-local README."""
    parent = directory.relative_to(root).as_posix()
    text = data.decode("utf-8")
    image_refs = {(label or alt).casefold() for alt, label in re.findall(
        r"!\[([^\]\n]*)\]\[([^\]\n]*)\]", text
    )}

    def replace_url(match, image):
        start, end = match.span(match.lastgroup)
        url = match[match.lastgroup]
        if not url or re.match(r"(?:[a-zA-Z][\w+.-]*:|[/#?])", url):
            return match[0]
        path = re.split(r"[?#]", url, maxsplit=1)[0]
        normalized = posixpath.normpath(posixpath.join(parent, unquote(path)))
        if normalized == ".." or normalized.startswith(("../", "/")) or "\\" in normalized or ":" in normalized:
            return match[0]
        target = root / normalized
        kind = "tree" if target.is_dir() or path.endswith("/") else "blob"
        if image:
            base = f"https://raw.githubusercontent.com/{repository}/{version}"
        else:
            base = f"https://github.com/{repository}/{kind}/{version}"
        suffix = "" if normalized == "." else "/" + quote(normalized, safe="/-._~")
        destination = base + suffix + url[len(path):]
        return match[0][:start - match.start()] + destination + match[0][end - match.start():]

    def rewrite(match):
        if match["skip"]:
            return match[0]
        if match["html"]:
            return ATTRIBUTE.sub(lambda attr: replace_url(attr, attr["attr"].lower() == "src"), match[0])
        prefix = match["prefix"].strip()
        image = prefix.startswith("!") or (prefix.endswith("]:") and prefix[1:-2].casefold() in image_refs)
        return replace_url(match, image)

    return TOKENS.sub(rewrite, text).encode("utf-8")
