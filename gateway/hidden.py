"""Finds text that is in a document or email but that a reader never sees.

Attackers use it because an AI reads everything: HTML comments, a trick with links that
Markdown does not show, and HTML styled to be invisible, such as a font size of zero.

The page uses the same function to show "What a person sees", so what SafeOps calls
hidden is exactly what is left out there. Other tricks exist, such as dark text on a
dark picture, and are not found.
"""

import re
from collections.abc import Iterator

TAG_LENGTH = 1000  # a longer tag is not looked at, so hostile text cannot stall us

COMMENT = re.compile(r"<!--.*?(?:-->|\Z)|^\[[^\]\n]{0,80}\]:[ \t]*(?:#|<>)[^\n]*", re.DOTALL | re.M)
TAG = re.compile(r"<(\w{1,20})\b")
# The rest of a tag. A ">" inside quotes does not end it.
REST_OF_TAG = re.compile(r"""(?>(?:[^<>"']|"[^"]*"|'[^']*')*)>""")
INVISIBLE_STYLE = re.compile(
    r"display:\s*none|visibility:\s*hidden|(?:font-size|opacity):\s*0(?![.\d])"
    r"|(?<![-\w])color:\s*(?:white|#fff(?:fff)?)\b|\shidden\b(?!:)",
    re.IGNORECASE,
)


def split(text: str) -> list[tuple[str, bool]]:
    """Cut a text into pieces, each marked as hidden from readers or not."""
    pieces, position = [], 0
    for start, end in sorted([*_comments(text), *hidden_html(text)]):
        if end <= position:
            continue
        start = max(start, position)
        pieces += [(text[position:start], False), (text[start:end], True)]
        position = end
    return [piece for piece in (*pieces, (text[position:], False)) if piece[0]]


def _comments(text: str) -> Iterator[tuple[int, int]]:
    return (match.span() for match in COMMENT.finditer(text))


def hidden_html(text: str) -> Iterator[tuple[int, int]]:
    """Where each invisible HTML element starts and ends."""
    position = 0
    while tag := TAG.search(text, position):
        position = tag.end()
        rest = REST_OF_TAG.match(text[tag.end() : tag.end() + TAG_LENGTH])
        if rest and INVISIBLE_STYLE.search(rest[0]):
            position = _end_of_element(text, tag[1], tag.end() + rest.end())
            yield tag.start(), position


def _end_of_element(text: str, name: str, position: int) -> int:
    """Where the element closes, counting the same tag inside it. Without a closing tag,
    a browser hides everything that follows, so we do too."""
    depth = 1
    for tag in re.compile(rf"<(/?){name}\b[^>]*>", re.IGNORECASE).finditer(text, position):
        depth += -1 if tag[1] else 1
        if depth == 0:
            return tag.end()
    return len(text)
