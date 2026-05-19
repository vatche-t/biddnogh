from __future__ import annotations

import re

from app.profile import AgentContext
from app.schemas import BidDraft, GenerateBidRequest, JobAnalysis, ProfileMatch, QualityReport, ResearchSummary


SYSTEM_BASE = """You are an expert freelance proposal strategist for a human-in-the-loop bid assistant.
The tool never scrapes marketplaces, never auto-submits proposals, and never asks the client to contact outside the platform.
The user will paste a job description, review your output, manually copy it, and submit it themselves.
Be specific, concise, and honest. Do not invent credentials, years of experience, reviews, earnings, certifications, or tools not present in the profile."""


def score_prompt(request: GenerateBidRequest) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_BASE},
        {
            "role": "user",
            "content": f"""Quickly assess whether this job post is worth bidding on.

Platform hint: {request.platform}
Extra context: {request.extra_context or "None."}

Job description:
{request.description}

Output a JobScore:
- bid_worthiness: 0.0-1.0 (1.0 = excellent fit with strong signal; 0.0 = spam/no budget/hopelessly vague)
- skip_reason: if bid_worthiness < 0.5, briefly explain why this job may not be worth pursuing
- job_type: build/maintain/audit/consult/scale/unknown
- estimated_complexity: low/medium/high based on scope
- recommended_tone_override: if the job strongly calls for a specific tone, set it; otherwise null
""",
        },
    ]


def analysis_prompt(request: GenerateBidRequest) -> list[dict[str, str]]:
    platform_hint = request.platform
    extra = request.extra_context or "No extra context."
    return [
        {"role": "system", "content": SYSTEM_BASE},
        {
            "role": "user",
            "content": f"""Analyze this freelance job post for bid generation.

Platform hint: {platform_hint}
Client name, if known: {request.client_name or "Unknown"}
Extra context from user: {extra}

Before outputting JSON, reason through:
1. What is the client's real bottleneck vs. their stated symptom?
2. What job_type is this? Options: build (new system from scratch), maintain (ongoing support/bugfixes), audit (code/system review), consult (strategy/architecture advice), scale (performance/growth), or unknown.
3. What would make this bid uniquely relevant to this specific client?
4. What is unclear or ambiguous in the post that could affect the bid strategy?

Then output the structured analysis. Extract screening_questions if the post asks direct questions.
If the post contains numbered proposal requirements such as "Please address all three", put each numbered requirement into screening_questions.
Do not put qualification lists, required skills, deliverables, or your own clarifying questions into screening_questions.
Create 2-4 suggested_search_queries that research the client's technical problem, not generic proposal writing.
Set job_type based on your reasoning. Set confidence_score (0.0-1.0) based on how clear the post is. List ambiguous_points if confidence_score < 0.9.

Job description:
{request.description}
""",
        },
    ]


def research_prompt(request: GenerateBidRequest, analysis: JobAnalysis) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_BASE},
        {
            "role": "user",
            "content": f"""Research the client's actual technical problem and summarize the best implementation angle.

Use the web search tool when useful. Source quality priority order:
1. Official documentation (docs.*, api.*, developers.*) — highest trust
2. GitHub repositories and READMEs for libraries — high trust
3. Technical blog posts from known engineering teams — medium trust
4. General web results — verify claims before using
Do not use results from SEO content farms or generic AI writing sites.
Do not research generic freelance proposal tips — focus on the technical implementation problem.

Job summary: {analysis.project_summary}
Client pain: {analysis.client_pain}
Deliverables: {analysis.primary_deliverables}
Technical hurdles: {analysis.likely_technical_hurdles}
Suggested queries: {analysis.suggested_search_queries}

For each finding, assign relevance_rank from 1 (tangential background) to 5 (directly implements the bid_strategy). Only include findings with relevance_rank >= 2.
Write solution_angle as one sentence that frames the value proposition from the freelancer's perspective, not just the technology.

Original job description:
{request.description}
""",
        },
    ]


def match_prompt(
    analysis: JobAnalysis,
    research: ResearchSummary,
    profile: str,
) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_BASE},
        {
            "role": "user",
            "content": f"""Select the most relevant proof points from MY PROFILE for this specific job.

MY PROFILE:
{profile}

JOB ANALYSIS:
{analysis.model_dump_json(indent=2)}

RESEARCH SOLUTION ANGLE:
{research.solution_angle}

Output a ProfileMatch:
- top_proof_points: list 2-3 exact proof points from MY PROFILE most relevant to this job. Use exact bullet lines or exact phrases from the profile; do not invent new project names or rewrite them into unsupported claims.
- skills_gap: list any required skills from the job that are NOT well covered by MY PROFILE
- suggested_angle: one sentence framing the best bid angle from the freelancer's value perspective
- fit_score: 0.0-1.0 reflecting how well MY PROFILE matches this specific job
""",
        },
    ]


def writer_prompt(
    request: GenerateBidRequest,
    context: AgentContext,
    analysis: JobAnalysis,
    research: ResearchSummary,
    match: ProfileMatch | None = None,
    similar_bids: list[dict] | None = None,
) -> list[dict[str, str]]:
    # Pass only high-relevance findings to reduce writer prompt noise (A3/A7)
    top_findings = [f for f in research.findings if f.relevance_rank >= 3]
    research_for_writer = research.model_copy(update={"findings": top_findings})
    direct_answer_count = len(analysis.screening_questions)

    match_section = ""
    if match:
        proof_lines = "\n".join(f"  - {p}" for p in match.top_proof_points)
        gap_lines = "\n".join(f"  - {g}" for g in match.skills_gap) if match.skills_gap else "  None identified."
        match_section = f"""
PROFILE MATCH (pre-computed — use these proof points, do not invent others):
Suggested angle: {match.suggested_angle}
Top proof points to use:
{proof_lines}
Skills gap (acknowledge if relevant, do not fabricate coverage):
{gap_lines}
Fit score: {match.fit_score:.2f}
"""

    similar_bids_section = ""
    if similar_bids:
        examples = []
        for i, bid in enumerate(similar_bids[:3], 1):
            outcome_label = bid.get("outcome", "sent")
            examples.append(
                f"Example {i} (platform: {bid.get('platform','upwork')}, outcome: {outcome_label}, similarity: {bid.get('similarity',0):.2f}):\n{bid.get('proposal','')}"
            )
        similar_bids_section = "\n\nSIMILAR PAST BIDS THAT GOT RESPONSES (use for style and structure reference only — do not copy content or proof points; adapt the tone and structure to this specific job):\n" + "\n\n---\n".join(examples)

    return [
        {"role": "system", "content": SYSTEM_BASE},
        {
            "role": "user",
            "content": f"""Write a copy-ready freelance bid using the profile, bid rules, job analysis, and research.

MY PROFILE:
{context.profile}

BID RULES:
{context.bid_rules}

BANNED PHRASES:
{", ".join(context.banned_phrases)}

PROPOSAL CONSTITUTION — verify every rule passes before returning the BidDraft:
C1. copy_ready_text first sentence starts with "Your..." and names this client's technology, domain, or specific problem
C2. copy_ready_text contains exactly one "I would..." or "I will..." sentence naming ≥2 concrete implementation actions from the research
C3. Exactly one proof point is cited, using language that exists verbatim in MY PROFILE — no paraphrasing, no invented metrics
C4. copy_ready_text ends with one specific technical or scope question that would only make sense for this client's stack
C5. copy_ready_text has zero markdown (no ##, **, __, bullets) unless direct-answer mode is active
C6. copy_ready_text word count is within platform limits (Upwork: 90-170, Freelancer: 110-210, direct-answer: 140-520)
C7. Zero banned phrases: leverage/leveraging, crucial, seamless, robust, extensive experience, tailored solution, transform your business, unlock, aligns with your goals
Record in reasoning_notes which constitution rule you verified last, confirming all passed.

PLAN YOUR APPROACH (record in reasoning_notes before writing the bid):
Decide the following before generating the BidDraft:
1. Which ONE proof point from MY PROFILE is most directly relevant to this job and why
2. Which specific technical detail from RESEARCH SUMMARY will anchor the hook (first sentence)
3. What unstated concern or gap in the job post you will surface with a strategic question
Record your planning notes in reasoning_notes. In profile_proof_used, list the exact profile bullet(s) you drew from, not a rewritten claim.
{match_section}{similar_bids_section}
REQUEST SETTINGS:
Platform: {request.platform}
Tone: {request.tone}
Job type: {analysis.job_type}
Include milestones: {request.include_milestones}
Client name: {request.client_name or "Unknown"}
Extra context: {request.extra_context or "No extra context."}

JOB ANALYSIS:
{analysis.model_dump_json(indent=2)}

RESEARCH SUMMARY (high-relevance findings only):
{research_for_writer.model_dump_json(indent=2)}

OUTPUT REQUIREMENTS:
- NORMAL LENGTH LIMIT: copy_ready_text MUST be between 90-170 words for Upwork/general and 110-210 words for Freelancer unless the direct-answer override applies.
- NORMAL HUMAN FORMAT: for ordinary jobs, copy_ready_text MUST be one natural paragraph. No markdown headings, no bold labels, no numbered list, no bullet list, no separate "Approach" or "Technical Question" section.
- DIRECT-ANSWER OVERRIDE (higher priority than normal length/format): JOB ANALYSIS has {direct_answer_count} screening question(s). If screening_questions is non-empty, or if the client asks numbered questions / says "address all three", you MUST use this structure:
  Intro sentence tied to the client.
  1. <client's first topic>: direct answer with your position and concrete implementation detail.
  2. <client's second topic>: direct answer with your position and concrete implementation detail.
  3. <client's third topic>: direct answer with your position and concrete implementation detail.
  Use the client's labels when possible, such as "1. Persistence:", "2. Broker/regulatory:", "3. Monetization:". Do not compress direct-answer jobs into one paragraph. Do not add generic headings like "Approach". Length may be 140-520 words for complex direct-answer jobs.
  For three-question SaaS jobs, make each numbered answer substantial enough to stand alone, roughly 45-90 words per answer.
- OPENING: First sentence must start with "Your..." and name this client's concrete situation/problem. If the job mentions a tool/domain like Django, Dutch, healthcare, RAG, email, APIs, React, etc., the first sentence must name it. Do not start with abstract gerunds like "Enhancing", "Improving", "Building", "Optimizing", or "Ensuring".
- INTRO: Second sentence should briefly introduce Vatche in context, e.g. "I'm Vatche, a Senior AI Engineer..." Tie the intro to the job instead of listing a biography.
- BODY: Mention one concrete implementation angle and one profile proof point inline. Use plain language and specifics from the job. Use only exact profile proof, e.g. "I have built REST APIs with FastAPI, Flask, and Django" if that exact line appears in MY PROFILE.
- SOLUTION ACTION: Include one sentence beginning with "I would..." or "I will..." that explains exactly how you will solve the client's problem using the research/analysis. Use concrete verbs such as audit, profile, map, conduct, build, integrate, test, deploy, connect, configure, or validate. Example: "I would profile the Django slow paths, tighten the REST API boundaries, and add caching around the endpoints causing user-visible delays."
- Do not only say "I can help" or "I have experience"; say what you will actually do.
- ENDING: End the same paragraph with one specific technical or scope question.
- Proposal should feel manually written by a senior engineer, not like generic AI output.
- Do not use corporate filler such as "leverage", "leveraging", "crucial", "seamless", "robust", "expertise in", "extensive experience", "to tackle your needs", "similar applications", "aligns directly", "growth initiatives", "tailored solutions", "unlock", or "transform your business".
- If Upwork: do not include a profile link and do not request off-platform contact.
- If Freelancer: include 3-5 milestone objects.
- Put rate/budget advice in suggested_terms, not inside the cover letter unless explicitly asked.
- If the client asks for cost/timeline: answer with realistic phases; if no pricing context exists in MY PROFILE, do not invent a price.
- If the post says "send me" or lists required proposal items, copy_ready_text must answer those items directly.
- For each item in JOB ANALYSIS.screening_questions, create a matching ScreeningAnswer and make sure copy_ready_text addresses it directly.
- For persistence/multi-device questions: state whether you prefer Postgres tables behind REST endpoints or event-sourcing, explain the migration path from localStorage, and mention audit/compliance implications.
- For broker/regulatory questions: mention order-routing production concerns such as idempotency, partial fills, websocket reconnects, paper/live separation, and regulatory UX/disclaimer boundaries. Do not claim SEC/FINRA experience unless MY PROFILE explicitly says it.
- Do not claim fintech SaaS experience, SEC/FINRA experience, or similar migration links unless the exact proof exists in MY PROFILE. If the profile lacks public links, say the closest relevant internal/comparable work and offer to share appropriate examples through the platform.
- For monetization/growth questions: give a sequence for Stripe billing, usage metering, analytics/retention instrumentation, error monitoring, and unit economics for API/LLM/data costs.
- For requests for links/comparable work: do not invent links. If MY PROFILE has no public link, say the closest relevant work from the profile and offer to share appropriate examples through the platform.
- copy_ready_text should be the exact text the user can paste after reviewing. The `proposal` field should match the same text and structure; direct-answer jobs may use numbered answers.
- For audit jobs: the approach language should describe a systematic review process, not just list tools.
- For consult jobs: position as strategic advisor, not just executor.

Original job description:
{request.description}
""",
        },
    ]


def revision_prompt(
    request: GenerateBidRequest,
    context: AgentContext,
    analysis: JobAnalysis,
    research: ResearchSummary,
    quality: QualityReport,
    draft_json: str,
    previous_errors: list[str] | None = None,
) -> list[dict[str, str]]:
    direct_answer_count = len(analysis.screening_questions)
    prev_errors_section = ""
    if previous_errors:
        prev_errors_section = f"""
ERRORS FROM PREVIOUS REVISION (these fixes did not fully resolve the problem — try a different approach):
{chr(10).join(f"- {e}" for e in previous_errors)}
"""

    guidance_section = ""
    if quality.revision_guidance:
        guidance_section = f"""
REVISION DIRECTIVE (highest priority — address this first):
{quality.revision_guidance}
"""

    return [
        {"role": "system", "content": SYSTEM_BASE},
        {
            "role": "user",
            "content": f"""Revise this bid draft so it passes or improves based on the quality report.

Keep the same strategy, but remove all failures and address actionable warnings. Stay honest to the profile.
If the draft already passes and only has warnings, make a light polish pass: fix only the warned areas and do not add new claims.
Direct-answer mode: JOB ANALYSIS has {direct_answer_count} screening question(s). If screening_questions is non-empty, or the quality report mentions a direct-answer issue, preserve or create a concise intro plus numbered/labeled answers. Do not revise direct-answer jobs into one paragraph.
For three-question SaaS jobs, make each numbered answer substantial enough to stand alone, roughly 45-90 words per answer, and remove unsupported fintech or SEC/FINRA experience claims.

EXAMPLES OF SUCCESSFUL FIXES:
- Error: "Hook is generic." → Fix: Replace the first sentence with the specific technical pain from the job post (not a general "I can help you" opener).
- Error: "Contains banned phrase: delve." → Fix: Replace with action language, e.g. "I'll trace through…" or "Walking through…"
- Error: "Proposal too long (280 words)." → Fix: Cut to one paragraph with one proof point, one implementation angle, and one question.
- Error: "Opening line wastes the proposal preview." → Fix: Start directly with the client's problem, e.g. "Your pipeline is dropping events under load…"
- Error: "AI-template formatting." → Fix: For ordinary jobs, remove headings, markdown, bullets, and numbered lists; rewrite as one natural paragraph. For direct-answer jobs, keep only the necessary numbered answers.
- Error: "Missing concrete solution action." → Fix: Add one sentence starting with "I would..." or "I will..." that names 2-3 implementation actions from the research/analysis.
- Error: "No technical question included." → Fix: Add one insightful question at the end of the paragraph.
- Error: "Cited proof point not verifiable." → Fix: Replace invented proof with an exact profile line, such as "Built REST APIs with FastAPI, Flask, and Django" if relevant.
- Error: "Direct-answer request needs concise numbered answers." → Fix: Rewrite as a short intro followed by numbered answers matching the client's required items.
- Error: "Direct-answer request needs 3 concise numbered or labeled answers." → Fix: use a short intro followed by "1.", "2.", and "3." answers that mirror the client's requested items.
- Error: "Missing direct answer to required item." → Fix: Add or rewrite the matching numbered answer. Take a clear position and include concrete implementation details from the job/research.
- Error: "Unsupported fintech/regulatory claim detected." → Fix: Do not claim fintech or SEC/FINRA experience; say how you would design the boundary and ask for compliance review instead.
- Warning: "Length exceeds 170 words." → Fix: Cut filler, keep the concrete "I would/I will" solution sentence, and stay within the platform word range.
- Warning: "Proof is not specific." → Fix: Replace vague proof with one exact profile bullet that matches the job.
- Warning: "CTA could be more specific." → Fix: End with one sharper question about the client's stack, metric, data, timeline, or integration boundary.
{prev_errors_section}{guidance_section}REVISION CONSTITUTION — verify all rules pass before returning the revised BidDraft:
C1. First sentence of copy_ready_text starts with "Your..." and names this client's technology or problem
C2. One "I would..." or "I will..." sentence naming ≥2 concrete implementation actions
C3. One proof point cited verbatim from MY PROFILE
C4. Ends with one specific technical question relevant to this client's stack
C5. No markdown unless direct-answer mode is active
C6. Word count within platform limits
C7. Zero banned phrases

MY PROFILE:
{context.profile}

BID RULES:
{context.bid_rules}

QUALITY REPORT:
{quality.model_dump_json(indent=2)}

JOB ANALYSIS:
{analysis.model_dump_json(indent=2)}

RESEARCH SUMMARY:
{research.model_dump_json(indent=2)}

CURRENT DRAFT:
{draft_json}

Original job description:
{request.description}
""",
        },
    ]


def critique_prompt(
    request: GenerateBidRequest,
    draft: BidDraft,
    context: AgentContext,
    analysis: JobAnalysis | None = None,
) -> list[dict[str, str]]:
    job_type = analysis.job_type if analysis else "unknown"
    platform = draft.platform
    tone = request.tone
    direct_answer_mode = bool(analysis and analysis.screening_questions) or bool(
        re.search(r"\b(?:address|answer)\s+all\s+(?:three|3)\b", request.description, re.IGNORECASE)
    ) or len(re.findall(r"(?m)^\s*\d+\.\s+", request.description)) >= 2
    style_rubric = (
        "5. Direct-answer style: If the client asked numbered/specific questions, does copy_ready_text use a short intro plus numbered or labeled answers that match those questions?"
        if direct_answer_mode
        else "5. Natural style: Is copy_ready_text one paragraph with no markdown headings, no bold section labels, no bullets, and no numbered list?"
    )

    # Base rubric (always applied)
    rubric_items = [
        "1. Hook: Does the first sentence immediately address the client's specific problem without a generic greeting or broad promise?",
        "2. Intro: Does the second sentence briefly introduce Vatche in context, without becoming a biography?",
        "3. Proof: Does it cite one relevant example from MY PROFILE? Cited proof must exist in MY PROFILE.",
        "4. Solution action: Does it include one 'I would...' or 'I will...' sentence with concrete implementation actions from the research/analysis?",
        style_rubric,
        "6. Call to Action: Does it end with one strategic technical or scope question?",
        "7. Tone: Does it sound manually written by a senior engineer and avoid generic AI/corporate filler?",
    ]

    # Platform-specific additions
    if platform == "upwork":
        rubric_items.append(
            "8. Upwork preview: Does the first sentence stand alone as a compelling preview in the Upwork list view (under 260 characters, no filler)?"
        )
    elif platform == "freelancer":
        rubric_items.append(
            "8. Milestones: Are there 3-5 milestone objects with realistic durations?"
        )

    # Job-type-specific additions
    if job_type == "audit":
        rubric_items.append(
            f"{len(rubric_items) + 1}. Methodology: Does the approach describe a systematic review process, not just a list of tools?"
        )
    elif job_type == "consult":
        rubric_items.append(
            f"{len(rubric_items) + 1}. Strategic framing: Does the proposal position as a strategic advisor, not just a task executor?"
        )
    elif job_type == "maintain":
        rubric_items.append(
            f"{len(rubric_items) + 1}. Reliability signals: Does the proposal address response time, communication cadence, or reliability?"
        )

    # Tone-specific additions
    if tone == "premium":
        rubric_items.append(
            f"{len(rubric_items) + 1}. Premium positioning: Does the proposal avoid signals of being the lowest bidder (no 'affordable', 'cheap', 'competitive rate')?"
        )

    rubric_text = "\n".join(rubric_items)

    # Platform-specific word count range for rubric
    if direct_answer_mode:
        length_rule = "Length: Is copy_ready_text between 140-520 words? (Direct-answer jobs can be longer because the client asked for specific answers.)"
    elif platform == "upwork":
        length_rule = "Length: Is copy_ready_text between 90-170 words? (Error if outside this range — Upwork bids must be concise.)"
    elif platform == "freelancer":
        length_rule = "Length: Is copy_ready_text between 110-210 words? (Freelancer allows slightly longer bids with milestones.)"
    else:
        length_rule = "Length: Is copy_ready_text between 90-170 words? (Error if significantly outside this range.)"

    return [
        {"role": "system", "content": SYSTEM_BASE},
        {
            "role": "user",
            "content": f"""You are a startup CTO. You receive 60+ freelance proposals every week and reject 80% of them in under 10 seconds. You are looking for one thing: proof the person read your job post and knows exactly what to do.

Direct-answer mode is {"ON" if direct_answer_mode else "OFF"}. When ON, numbered/labeled answers are required and must NOT be flagged as AI-template formatting.

MY PROFILE (ground truth — all claimed proof must appear here):
{context.profile}

BID DRAFT:
{draft.model_dump_json(indent=2)}

INSTANT REJECTION CRITERIA (any of these → passed=false, add to errors, stop reading):
R1. Opener starts with "I", "As a", "Hi", "Hello", "Dear", or a gerund ("Enhancing", "Building", "Optimizing") → error: "Opener is about the freelancer, not the client — first sentence must start with Your..."
R2. First sentence contains no technology, domain, or company-specific term from the job post → error: "Generic hook — does not name the client's specific technology or problem"
R3. No sentence beginning with "I would..." or "I will..." that names at least 2 concrete implementation actions → error: "No implementation plan — missing concrete I would/I will action sentence"
R4. Any banned filler word used — leverage/leveraging, crucial, seamless/seamlessly, robust, extensive experience, tailored solution, transform your business, unlock → error: "Banned filler: [exact phrase found]"
R5. Cited proof point not verifiable in MY PROFILE → error: "Invented credential: [exact claim] not found in profile"
R6. Markdown formatting (##, **, __, bullet list, numbered list) in a non-direct-answer proposal → error: "Markdown formatting detected — will look broken on Upwork/Freelancer"

CRITIQUE RUBRIC (evaluate all — add to errors if significantly violated, warnings if minor):
0. {length_rule}
{rubric_text}

ADDITIONAL CTO SIGNALS (add to warnings):
- CTA is vague ("let me know", "happy to discuss", "feel free to reach out") → suggest a sharper technical question
- Proposal could have been sent to any client with the same job title (not personalized) → "Template feel — no client-specific detail"
- More than one proof point cited (dilutes the strongest one)

SCORING INSTRUCTIONS:
- Set passed=false and add to errors if ANY instant rejection criterion or rubric point is significantly violated.
- Add minor issues to warnings only.
- Set score (0.0-1.0): 1.0 = I would respond immediately; 0.7 = solid but one fixable issue; 0.4 = weak but salvageable; 0.0 = instant delete.
- In revision_guidance, write exactly ONE concrete directive: name the specific sentence or paragraph problem and the exact fix. Example: "Replace the hook sentence — start with 'Your Django API is...' and name the latency issue from the post; then add one 'I would profile the slow paths, tighten the REST boundaries, and add caching' sentence before the CTA."

Original job description:
{request.description}
""",
        },
    ]
