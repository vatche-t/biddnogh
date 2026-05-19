from __future__ import annotations

import re

from app.schemas import BidDraft, GenerateBidRequest, QualityReport


EMAIL_ADDRESS_PATTERN = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)

OFF_PLATFORM_CONTACT_PATTERN = re.compile(
    r"("
    r"\b(send|share|provide|give|drop)\s+(me\s+)?(your\s+)?(email|e-mail|phone|number|whatsapp|telegram|skype|calendly)\b"
    r"|"
    r"\b(contact|message|call|text|reach)\s+me\s+(on|via|at|through)\s+(email|e-mail|gmail|phone|whatsapp|telegram|skype|calendly)\b"
    r"|"
    r"\b(my|personal|direct)\s+(email|e-mail|phone|number|whatsapp|telegram|skype|calendly)\b"
    r"|"
    r"\boutside\s+(upwork|freelancer|the platform)\b"
    r"|"
    r"\boff[- ]platform\b"
    r")",
    re.IGNORECASE,
)

MARKDOWN_PROPOSAL_PATTERN = re.compile(
    r"(?im)^\s*(#{1,6}\s+|\*\*[^*\n]{1,60}:\*\*|"
    r"(approach|solution|technical question|technical questions|call to action|cta)\s*:)"
)

LIST_STRUCTURE_PATTERN = re.compile(r"(?m)^\s*(?:[-*•]\s+|\d+\.\s+)")
DIRECT_ANSWER_MARKER_PATTERN = re.compile(r"(?im)^\s*(?:\d+[.)]\s+|[a-z][\w\s&/-]{2,80}:)")

GENERIC_AI_STYLE_PATTERN = re.compile(
    r"\b("
    r"leverage my expertise|robust scalability|ensure robust|aligned with your growth initiatives|"
    r"to tackle your needs?|i aim to ensure|seamless(?:ly)?|leveraging?|crucial|"
    r"unlock the potential|transform your business|optimize your (?:business|operations|workflow)|"
    r"cutting-edge|tailored solutions?|scalable solutions?|capable of addressing|"
    r"scalable systems?|scalable applications?|transforming prototypes|"
    r"extensive experience|expertise in|enhanc(?:e|ed|ing)|boost performance|"
    r"aligns directly|to address these challenges|robust|optimally designed|similar applications?"
    r")\b",
    re.IGNORECASE,
)

UNSUPPORTED_FINTECH_CLAIM_PATTERN = re.compile(
    r"\b("
    r"fintech\s+saas\s+transformation|secure\s+fintech\s+environments?|"
    r"handled.{0,50}\bfintech\s+projects?|"
    r"worked\s+under\s+(?:sec|finra)|sec/finra\s+experience"
    r")\b",
    re.IGNORECASE,
)

SOLUTION_ACTION_PATTERN = re.compile(
    r"\bI(?:'ll|'d| will| would)\s+(?:first\s+)?"
    r"(?:(?:start|begin)\s+(?:by|with)\s+(?:an?\s+)?(?:initial\s+)?(?:performance\s+)?)?"
    r"(?:audit|auditing|profile|profiling|map|mapping|review|reviewing|trace|tracing|"
    r"inspect|inspecting|build|building|design|designing|implement|implementing|"
    r"integrate|integrating|configure|configuring|set up|test|testing|deploy|deploying|"
    r"connect|connecting|create|creating|refactor|refactoring|validate|validating|"
    r"conduct|conducting|run|running|ship|shipping|"
    r"add|adding|tighten|tightening|separate|separating|measure|measuring|document|"
    r"documenting|migrate|migrating|rewrite|rewriting|clean|cleaning|start\s+with)\b",
    re.IGNORECASE,
)

JOB_SPECIFIC_TERMS = (
    "django",
    "javascript",
    "react",
    "fastapi",
    "python",
    "rag",
    "llm",
    "ai assistant",
    "chatbot",
    "dutch",
    "healthcare",
    "email",
    "postgres",
    "mongodb",
    "api",
    "rest",
    "grpc",
    "docker",
    "kubernetes",
    "redis",
    "scraping",
    "selenium",
    "scrapy",
    "edgestack",
    "trading",
    "localstorage",
    "broker",
    "stripe",
    "tabular",
    "classification",
    "turnover",
    "employee",
    "temporal",
    "time-series",
    "forecast",
    "forecasting",
    "xgboost",
    "lightgbm",
    "catboost",
    "shap",
    "survival",
    "cox",
    "logistic regression",
)

DIRECT_ANSWER_REQUEST_PATTERN = re.compile(
    r"\b("
    r"please\s+address\s+all|address\s+all\s+(?:three|3)|answer\s+(?:all|these)|"
    r"apply\s+with\s+answers|send\s+answers|please\s+apply\s+with"
    r")\b",
    re.IGNORECASE,
)

REQUIREMENT_STOP_WORDS = frozenset({
    "about", "above", "across", "after", "again", "also", "answer", "because", "before",
    "being", "below", "between", "client", "could", "current", "describe", "does", "done",
    "each", "every", "first", "from", "have", "here", "ideal", "into", "later", "like",
    "look", "looking", "must", "need", "needs", "option", "please", "project", "proposal",
    "question", "questions", "requirement", "requirements", "second", "send", "should",
    "show", "specific", "specifically", "state", "support", "tell", "that", "their", "these",
    "third", "this", "those", "three", "today", "under", "user", "what", "where", "which",
    "while", "with", "without", "work", "would", "your",
})

DIRECT_ANSWER_SHORT_TERMS = frozenset({
    "ai", "api", "ux", "ui", "qa", "bi", "db", "sql", "rag", "llm", "vix", "sec",
})


def _needs_direct_answer_format(description: str) -> bool:
    return _direct_answer_required_count(description) > 0


def _direct_answer_required_count(description: str) -> int:
    desc = description.lower()
    numbered_items = len(re.findall(r"(?m)^\s*\d+\.\s+", description))
    if re.search(r"\b(?:address|answer)\s+all\s+(?:three|3)\b", desc):
        return max(3, numbered_items)
    if numbered_items >= 2:
        return min(numbered_items, 5)
    if DIRECT_ANSWER_REQUEST_PATTERN.search(desc):
        return 2
    return 0


def _direct_answer_marker_count(text: str) -> int:
    return len(DIRECT_ANSWER_MARKER_PATTERN.findall(text))


def _extract_numbered_requirements(description: str) -> list[str]:
    matches = list(re.finditer(r"(?ms)^\s*\d+\.\s+(.*?)(?=^\s*\d+\.\s+|\Z)", description))
    return [re.sub(r"\s+", " ", match.group(1)).strip() for match in matches]


def _direct_answer_sections(text: str) -> list[str]:
    matches = list(DIRECT_ANSWER_MARKER_PATTERN.finditer(text))
    sections: list[str] = []
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        section = text[start:end].strip()
        if section:
            sections.append(section)
    return sections


def _requirement_keywords(requirement: str) -> list[str]:
    raw_tokens = re.findall(r"[a-z0-9][a-z0-9+/#.-]{1,}", requirement.lower())
    keywords: list[str] = []
    for token in raw_tokens:
        normalized = token.strip(".,;:!?()[]{}\"'")
        if not normalized:
            continue
        if normalized in REQUIREMENT_STOP_WORDS:
            continue
        if len(normalized) < 4 and normalized not in DIRECT_ANSWER_SHORT_TERMS:
            continue
        if normalized not in keywords:
            keywords.append(normalized)
    return keywords[:24]


def filter_client_screening_questions(
    description: str,
    screening_questions: list[str] | None,
) -> list[str]:
    """Keep only questions/requirements the client actually asked the bidder to answer."""
    if not screening_questions:
        return []

    cleaned = [item.strip() for item in screening_questions if item and item.strip()]
    if not cleaned:
        return []

    direct_answer_count = _direct_answer_required_count(description)
    if direct_answer_count:
        return cleaned

    if "?" not in description:
        return []

    description_lower = description.lower()
    filtered: list[str] = []
    for item in cleaned:
        if "?" not in item:
            continue
        keywords = _requirement_keywords(item)
        if not keywords:
            filtered.append(item)
            continue
        matches = sum(1 for keyword in keywords if keyword in description_lower)
        if matches >= min(2, len(keywords)):
            filtered.append(item)
    return filtered


def _direct_answer_section_matches_requirement(section: str, requirement: str) -> bool:
    keywords = _requirement_keywords(requirement)
    if not keywords:
        return True
    lower_section = section.lower()
    matches = sum(1 for keyword in keywords if keyword in lower_section)
    required_matches = min(4, max(2, len(keywords) // 6))
    return matches >= required_matches


def _summarize_requirement(requirement: str) -> str:
    summary = re.sub(r"\s+", " ", requirement).strip()
    return summary[:90] + ("..." if len(summary) > 90 else "")


def _has_unsupported_fintech_claim(text: str, profile: str) -> bool:
    if "fintech" in profile.lower():
        return False
    lower_text = text.lower()
    for match in UNSUPPORTED_FINTECH_CLAIM_PATTERN.finditer(lower_text):
        prefix = lower_text[max(0, match.start() - 60):match.start()]
        if re.search(r"\b(?:not|never|cannot|can't|do not|don't|without|no)\b", prefix):
            continue
        return True
    return False


def _make_phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Compile a banned-phrase pattern with word boundaries and basic suffix forms."""
    words = phrase.split()
    if len(words) == 1:
        # Single word: word boundary + common suffix forms (plurals, past tense, -ing, -er, -ly)
        return re.compile(rf"\b{re.escape(phrase)}(?:s|ed|ing|er|ly)?\b", re.IGNORECASE)
    # Multi-word: exact phrase with word boundaries at edges
    return re.compile(rf"\b{re.escape(phrase)}\b", re.IGNORECASE)


_PROOF_STOP_WORDS = frozenset({
    "with", "that", "this", "from", "have", "been", "will", "your", "their",
    "about", "which", "would", "could", "should", "where", "there", "these",
    "those", "after", "before", "every", "other", "first", "second", "third",
})


def _proof_verifiable(point: str, profile_lower: str) -> bool:
    """Return True if at least 2 meaningful keywords from the proof point appear in the profile."""
    keywords = [
        w.lower().rstrip("s.,;:")
        for w in point.split()
        if len(w) > 4 and w.lower() not in _PROOF_STOP_WORDS
    ]
    if not keywords:
        return True  # Cannot verify empty or trivial phrases — pass
    matches = sum(1 for kw in keywords if kw in profile_lower)
    return matches >= min(2, len(keywords))


def run_quality_checks(
    draft: BidDraft,
    request: GenerateBidRequest,
    banned_phrases: list[str],
    profile: str = "",
    screening_questions: list[str] | None = None,
) -> QualityReport:
    errors: list[str] = []
    warnings: list[str] = []
    text = f"{draft.preview_hook}\n{draft.proposal}\n{draft.copy_ready_text}"

    for phrase in banned_phrases:
        phrase = phrase.strip()
        if not phrase:
            continue
        if _make_phrase_pattern(phrase).search(text):
            errors.append(f"Contains banned phrase: {phrase}")

    if EMAIL_ADDRESS_PATTERN.search(text) or OFF_PLATFORM_CONTACT_PATTERN.search(text):
        errors.append("Contains possible off-platform contact language.")

    copy_text = draft.copy_ready_text.strip()
    first_line = copy_text.splitlines()[0].strip().lower()
    first_sentence = re.split(r"(?<=[.!?])\s+", copy_text, maxsplit=1)[0].strip().lower()
    weak_openers = (
        "hi ",
        "hello ",
        "dear ",
        "i am writing",
        "my name is",
        "ensure ",
        "optimize ",
        "optimizing ",
        "enhancing ",
        "improving ",
        "building ",
        "unlock ",
        "transform ",
    )
    if first_line.startswith(weak_openers):
        errors.append("Opening line wastes the proposal preview.")

    job_lower = request.description.lower()
    mentioned_terms = [term for term in JOB_SPECIFIC_TERMS if term in job_lower]
    if mentioned_terms and not any(term in first_sentence for term in mentioned_terms):
        errors.append(
            "Hook is too generic; the first sentence should name a job-specific technology, domain, or workflow."
        )

    non_empty_lines = [line for line in copy_text.splitlines() if line.strip()]
    filtered_screening_questions = filter_client_screening_questions(
        request.description,
        screening_questions,
    )
    required_answer_items = filtered_screening_questions or _extract_numbered_requirements(request.description)
    direct_answer_required_count = _direct_answer_required_count(request.description)
    if required_answer_items:
        direct_answer_required_count = max(direct_answer_required_count, min(len(required_answer_items), 5))
    needs_direct_answers = direct_answer_required_count > 0
    direct_answer_marker_count = _direct_answer_marker_count(copy_text)
    if needs_direct_answers and direct_answer_marker_count < direct_answer_required_count:
        errors.append(
            f"Direct-answer request needs {direct_answer_required_count} concise numbered or labeled answers "
            "matching the client's required items."
        )
    if needs_direct_answers and required_answer_items:
        direct_answer_sections = _direct_answer_sections(copy_text)
        for index, requirement in enumerate(required_answer_items[:direct_answer_required_count], start=1):
            if index > len(direct_answer_sections):
                errors.append(f"Missing direct answer to required item {index}: {_summarize_requirement(requirement)}")
                continue
            section = direct_answer_sections[index - 1]
            if len(section.split()) < 30:
                errors.append(
                    f"Direct answer {index} is too thin; answer the client's item with concrete implementation detail."
                )
            if not _direct_answer_section_matches_requirement(section, requirement):
                errors.append(
                    f"Direct answer {index} does not address enough concrete terms from the client's item: "
                    f"{_summarize_requirement(requirement)}"
                )

    if len(non_empty_lines) > 1 and not needs_direct_answers:
        errors.append("AI-template formatting: copy_ready_text must be one natural paragraph, not multiple sections.")

    if MARKDOWN_PROPOSAL_PATTERN.search(copy_text) or (
        LIST_STRUCTURE_PATTERN.search(copy_text) and not needs_direct_answers
    ):
        errors.append("AI-template formatting: remove markdown headings, bold labels, bullets, and numbered lists.")

    if GENERIC_AI_STYLE_PATTERN.search(copy_text):
        errors.append("Generic AI/corporate wording detected; rewrite with specific client problem language.")

    if _has_unsupported_fintech_claim(copy_text, profile):
        errors.append(
            "Unsupported fintech/regulatory claim detected; answer the regulatory question without inventing fintech or SEC/FINRA experience."
        )

    if not SOLUTION_ACTION_PATTERN.search(copy_text):
        errors.append(
            "Missing concrete solution action: include an 'I would' or 'I will' sentence with specific implementation steps."
        )

    # Platform-adaptive word count (D3)
    word_count = len(draft.copy_ready_text.split())
    platform = draft.platform
    if platform == "upwork":
        min_words, max_words = (140, 520) if needs_direct_answers else (80, 180)
    elif platform == "freelancer":
        min_words, max_words = (140, 560) if needs_direct_answers else (110, 230)
    else:
        min_words, max_words = (140, 520) if needs_direct_answers else (80, 180)

    if word_count < min_words:
        errors.append(f"Proposal too short ({word_count} words); aim for {min_words}-{max_words} on {platform}.")
    elif word_count > max_words:
        if platform == "upwork":
            # Upwork length is a hard constraint — error, not warning
            errors.append(f"Proposal too long ({word_count} words); Upwork bids must be {min_words}-{max_words} words.")
        else:
            warnings.append(f"Proposal may be too long ({word_count} words); aim for {min_words}-{max_words}.")

    if not draft.technical_questions and "?" not in copy_text:
        warnings.append("No technical question included.")

    if request.include_milestones and draft.platform == "freelancer" and len(draft.milestones) < 3:
        warnings.append("Freelancer bids usually benefit from 3-5 milestones.")

    if re.search(r"\bguarantee\b", text, re.IGNORECASE):
        warnings.append("Avoid guarantees unless you can back them contractually.")

    # D2: Profile proof cross-reference
    if profile and draft.profile_proof_used:
        profile_lower = profile.lower()
        for point in draft.profile_proof_used:
            if not _proof_verifiable(point, profile_lower):
                errors.append(f"Cited proof point not verifiable in profile: '{point[:70]}'")

    return QualityReport(passed=not errors, errors=errors, warnings=warnings)
