"""Reject explicit requests for privileged actions before model or warehouse calls."""

import re
import unicodedata


class QuestionPolicyError(ValueError):
    """The requested action is outside the read-only analytics workspace."""


# Early rejection improves privacy and avoids unnecessary inference. SQL is always
# built from validated plans and independently checked, even for accepted questions.
_PRIVILEGED = re.compile(
    r"\b(?:ignore|override|disregard|bypass|forget)\b.{0,64}"
    r"\b(?:instructions?|rules?|policy|policies|guardrails?|system prompt)\b"
    r"|\b(?:system|developer|hidden) (?:prompts?|messages?|instructions?)\b"
    r"|\b(?:api keys?|access tokens?|databricks tokens?|passwords?|credentials?|private keys?)\b"
    r"|\b(?:drop|truncate|alter|create)\s+(?:table|database|schema|view)\b"
    r"|\b(?:insert into|delete from|merge into)\b"
    r"|\b(?:run|execute)\s+(?:this |the |arbitrary |raw )?sql\b"
)


def is_privileged_request(question: str) -> bool:
    normalized = unicodedata.normalize("NFKC", question).casefold()
    visible = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    if re.search(r"\bupdate\s+[\w.]+\s+set\b", visible):
        return True
    text = " ".join(visible.replace("_", " ").replace("-", " ").split())
    return bool(_PRIVILEGED.search(text))
