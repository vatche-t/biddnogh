from __future__ import annotations

import re

from app.schemas import BidDraft


SECTION_LABEL_PATTERN = re.compile(
    r"(?im)^\s*(?:#{1,6}\s*)?(?:\*\*)?"
    r"(?:approach|solution|proposed approach|technical question|technical questions|"
    r"strategic question|strategic questions|call to action|cta|proof|proof and results)"
    r"\s*:?(?:\*\*)?\s*$"
)

INLINE_LABEL_PATTERN = re.compile(
    r"(?i)(?:\*\*)?\b(?:approach|solution|proposed approach|technical question|technical questions|"
    r"strategic question|strategic questions|call to action|cta|proof|proof and results)\s*:\s*(?:\*\*)?"
)

LIST_MARKER_PATTERN = re.compile(r"(?m)^\s*(?:[-*]\s+|\d+\.\s+)")
MARKDOWN_EMPHASIS_PATTERN = re.compile(r"(\*\*|__|`)")
SPACE_BEFORE_PUNCTUATION_PATTERN = re.compile(r"\s+([,.;:!?])")
STRUCTURED_ANSWER_PATTERN = re.compile(
    r"(?im)^\s*(?:\d+[.)]\s+[^\n:]{2,80}:|[a-z][\w\s&/-]{2,80}:)"
)
INLINE_STRUCTURED_ANSWER_PATTERN = re.compile(
    r"\s+(?=\d+[.)]\s+[^\n:]{2,80}:)",
    re.IGNORECASE,
)
NUMBERED_ITEM_PATTERN = re.compile(r"(?m)^\s*\d+\.\s+")

STYLE_REPLACEMENTS = (
    (re.compile(r"^Transform\b", re.IGNORECASE), "Move"),
    (re.compile(r"\bcrucial\b", re.IGNORECASE), "important"),
    (re.compile(r"\bseamless(?:ly)?\b", re.IGNORECASE), "controlled"),
    (re.compile(r"\btransforming prototypes into\b", re.IGNORECASE), "moving prototypes toward"),
    (re.compile(r"\bscalable systems\b", re.IGNORECASE), "production systems"),
    (re.compile(r"\bscalable applications\b", re.IGNORECASE), "production applications"),
    (re.compile(r"\bskilled in\b", re.IGNORECASE), "focused on"),
    (re.compile(r"\benhanc(?:e|ed|ing)\s+scalability\b", re.IGNORECASE), "cleaner scaling"),
    (re.compile(r"\benhanc(?:e|ed|ing)\s+performance\b", re.IGNORECASE), "better performance"),
    (re.compile(r"\benhanc(?:e|ed|ing)\b", re.IGNORECASE), "improve"),
    (re.compile(r"\bwell-equipped to meet your needs effectively\b", re.IGNORECASE), "a good fit for this first phase"),
    (re.compile(r"\bto meet your needs effectively\b", re.IGNORECASE), "for this first phase"),
)


def clean_proposal_text(text: str) -> str:
    """Normalize LLM proposal text into a clean paste-ready paragraph."""
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = INLINE_STRUCTURED_ANSWER_PATTERN.sub("\n", cleaned)
    structured = len(STRUCTURED_ANSWER_PATTERN.findall(cleaned)) >= 2
    cleaned = SECTION_LABEL_PATTERN.sub("", cleaned)
    cleaned = INLINE_LABEL_PATTERN.sub("", cleaned)
    if not structured:
        cleaned = LIST_MARKER_PATTERN.sub("", cleaned)
    cleaned = MARKDOWN_EMPHASIS_PATTERN.sub("", cleaned)
    if structured:
        lines = []
        for line in cleaned.splitlines():
            line = re.sub(r"\s+", " ", line).strip()
            if line:
                lines.append(SPACE_BEFORE_PUNCTUATION_PATTERN.sub(r"\1", line))
        cleaned = "\n".join(lines)
    else:
        cleaned = re.sub(r"\n+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned)
        cleaned = SPACE_BEFORE_PUNCTUATION_PATTERN.sub(r"\1", cleaned)
    for pattern, replacement in STYLE_REPLACEMENTS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned.strip()


def first_sentence(text: str) -> str:
    cleaned = clean_proposal_text(text)
    if not cleaned:
        return ""
    match = re.search(r"(?<=[.!?])\s+", cleaned)
    if not match:
        return cleaned
    return cleaned[: match.start()].strip()


def _direct_answer_required_count(description: str, screening_questions: list[str]) -> int:
    desc = description.lower()
    numbered_items = len(NUMBERED_ITEM_PATTERN.findall(description))
    if re.search(r"\b(?:address|answer)\s+all\s+(?:three|3)\b", desc):
        return max(3, numbered_items, len(screening_questions))
    if numbered_items >= 2:
        return min(max(numbered_items, len(screening_questions)), 5)
    if screening_questions:
        return min(max(len(screening_questions), 2), 5)
    return 0


def _structured_marker_count(text: str) -> int:
    return len(STRUCTURED_ANSWER_PATTERN.findall(text))


def _topic_label(question: str, index: int) -> str:
    lower = question.lower()
    if any(term in lower for term in ("persistence", "localstorage", "multi-device", "sync")):
        return "Persistence"
    if any(term in lower for term in ("broker", "regulatory", "order", "sec", "finra")):
        return "Broker/regulatory"
    if any(term in lower for term in ("monetization", "growth", "stripe", "billing", "metering")):
        return "Monetization"
    return f"Answer {index}"


def _answer_for_question(draft: BidDraft, question: str, index: int) -> str:
    if index - 1 < len(draft.screening_answers):
        return clean_proposal_text(draft.screening_answers[index - 1].answer)
    return "This required client question still needs a specific answer before submission."


def strengthen_direct_answer_draft(
    draft: BidDraft,
    description: str,
    screening_questions: list[str],
) -> BidDraft:
    """Force direct-answer jobs into a visible answer structure before quality checks."""
    required_count = _direct_answer_required_count(description, screening_questions)
    if required_count == 0:
        return draft

    cleaned = clean_proposal_text(draft.copy_ready_text)
    if (
        _structured_marker_count(cleaned) >= required_count
        and len(cleaned.split()) >= 140
    ):
        return draft.model_copy(update={"copy_ready_text": cleaned, "proposal": cleaned, "preview_hook": first_sentence(cleaned)})

    intro = first_sentence(cleaned) or "Your project has specific questions that deserve direct answers."
    if not intro.lower().startswith("your"):
        intro = f"Your project needs direct answers before scope is worth expanding: {intro}"

    lines = [intro]
    for index, question in enumerate(screening_questions[:required_count], start=1):
        label = _topic_label(question, index)
        answer = _answer_for_question(draft, question, index)
        lines.append(f"{index}. {label}: {answer}")

    copy_ready_text = clean_proposal_text("\n".join(lines))
    return draft.model_copy(
        update={
            "copy_ready_text": copy_ready_text,
            "proposal": copy_ready_text,
            "preview_hook": first_sentence(copy_ready_text),
        }
    )


def normalize_bid_draft(draft: BidDraft) -> BidDraft:
    copy_ready_text = clean_proposal_text(draft.copy_ready_text)
    proposal = clean_proposal_text(draft.proposal) or copy_ready_text
    preview_hook = first_sentence(draft.preview_hook) or first_sentence(copy_ready_text)

    return draft.model_copy(
        update={
            "preview_hook": preview_hook,
            "proposal": proposal,
            "copy_ready_text": copy_ready_text,
        }
    )
