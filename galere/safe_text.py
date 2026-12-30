"""Filter configuration, including raw YAML comments, before persistence."""

import re

from .logs import ENCODED_KEY
from .store import ValidationFailure

_SECRET = re.compile(
    r"-----BEGIN [\w ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|(?<![a-z0-9])sk-)[A-Za-z0-9_-]{18,}"
    r"|https?://[^/\s]+:[^/\s]+@",
    re.I,
)


def public(text):
    if _SECRET.search(text) or ENCODED_KEY.search(text):
        raise ValidationFailure(
            "This looks like a credential.",
            "This looks like a credential. Remove it before saving. For GitHub keys use Import .pem in GitHub access.",
        )
    return text
