"""The documents the agents read: the policy wording and the claims manual by
numbered section, and the agents' own instructions."""

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.db import DATA
from backend.models import Instructions, Section, SectionTitle

router = APIRouter()

FILES = {"wording": "policy_wording.md", "manual": "claims_manual.md"}
HEADING = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)
INSTRUCTIONS = Path(__file__).parent / "instructions"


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


@router.get("/api/documents", operation_id="list_sections")
def list_sections() -> list[SectionTitle]:
    """List the numbered sections of the policy wording and the claims manual."""
    return [
        SectionTitle(document=s.document, section=s.section, title=s.title)
        for sections in SECTIONS.values()
        for s in sections
    ]


@router.get("/api/documents/{document}/sections/{section}", operation_id="read_section")
def read_section(document: str, section: int) -> Section:
    """Read one section of the policy wording or the claims manual."""
    found = [s for s in SECTIONS.get(document, []) if s.section == section]
    if not found:
        raise HTTPException(404, f"No section {section} in {document}")
    return found[0]


@router.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the agent's instructions for running the queue and for working a claim."""
    return Instructions(
        queue=(INSTRUCTIONS / "queue.md").read_text(),
        claim=(INSTRUCTIONS / "claim.md").read_text(),
    )
