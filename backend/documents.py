"""The policy wording and the claims manual, split into numbered sections."""

import re

from backend.db import DATA
from backend.models import Section

FILES = {"wording": "policy_wording.md", "manual": "claims_manual.md"}
HEADING = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)


def split(document: str) -> list[Section]:
    """Split a document at its numbered headings. The text before section 1 is 0."""
    intro, *parts = HEADING.split((DATA / FILES[document]).read_text())
    title, _, text = intro.partition("\n")
    found = [Section(document=document, section=0, title=title[2:], text=text.strip())]
    for i in range(0, len(parts), 3):
        number, title, text = parts[i : i + 3]
        found.append(
            Section(
                document=document, section=int(number), title=title, text=text.strip()
            )
        )
    return found


SECTIONS = {document: split(document) for document in FILES}
