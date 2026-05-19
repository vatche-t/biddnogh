from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


Platform = Literal["auto", "upwork", "freelancer", "general"]
ResolvedPlatform = Literal["upwork", "freelancer", "general"]
Tone = Literal["direct", "warm", "technical", "premium"]
JobType = Literal["build", "maintain", "audit", "consult", "scale", "unknown"]


class GenerateBidRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "platform": "upwork",
                    "client_name": "Ayoub",
                    "tone": "technical",
                    "include_milestones": True,
                    "description": "Paste the full Upwork/Freelancer job post here...",
                    "extra_context": "Optional: mention your preferred angle, budget, or anything you want the bid to emphasize.",
                }
            ]
        }
    )

    description: str = Field(
        ...,
        min_length=30,
        max_length=30000,
        description="Paste the full job post here.",
    )
    platform: Platform = Field("auto", description="Where the job came from.")
    client_name: str | None = Field(None, description="Optional client name if visible in the job post.")
    extra_context: str | None = Field(
        None,
        description="Optional instructions for this bid, such as preferred angle, budget notes, or constraints.",
    )
    tone: Tone = Field("direct", description="Proposal tone.")
    include_milestones: bool = Field(True, description="Whether to include a milestone plan.")
    model: str | None = Field(None, description="Optional per-request model override.")


class JobAnalysis(BaseModel):
    platform: ResolvedPlatform
    project_summary: str
    client_pain: str
    primary_deliverables: list[str] = Field(default_factory=list)
    required_skills: list[str] = Field(default_factory=list)
    likely_technical_hurdles: list[str] = Field(default_factory=list)
    screening_questions: list[str] = Field(default_factory=list)
    suggested_search_queries: list[str] = Field(default_factory=list)
    bid_strategy: str
    red_flags: list[str] = Field(default_factory=list)
    job_type: JobType = "unknown"
    confidence_score: float = Field(default=1.0, ge=0.0, le=1.0)
    ambiguous_points: list[str] = Field(default_factory=list)


class ResearchFinding(BaseModel):
    title: str
    source_url: str | None = None
    takeaways: list[str] = Field(default_factory=list)
    relevance_to_job: str
    relevance_rank: int = Field(default=3, ge=1, le=5)


class ResearchSummary(BaseModel):
    searched_queries: list[str] = Field(default_factory=list)
    solution_angle: str
    findings: list[ResearchFinding] = Field(default_factory=list)
    implementation_notes: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)


class ScreeningAnswer(BaseModel):
    question: str
    answer: str


class Milestone(BaseModel):
    title: str
    deliverable: str
    estimated_time: str


class BidDraft(BaseModel):
    platform: ResolvedPlatform
    preview_hook: str
    proposal: str
    copy_ready_text: str
    screening_answers: list[ScreeningAnswer] = Field(default_factory=list)
    milestones: list[Milestone] = Field(default_factory=list)
    suggested_terms: str
    technical_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    red_flags: list[str] = Field(default_factory=list)
    research_notes: list[str] = Field(default_factory=list)
    reasoning_notes: str = ""
    profile_proof_used: list[str] = Field(default_factory=list)


class QualityReport(BaseModel):
    passed: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    score: float = Field(default=0.0, ge=0.0, le=1.0)
    revision_guidance: str = ""


class ProfileMatch(BaseModel):
    top_proof_points: list[str] = Field(default_factory=list)
    skills_gap: list[str] = Field(default_factory=list)
    suggested_angle: str = ""
    fit_score: float = Field(default=0.0, ge=0.0, le=1.0)


class JobScore(BaseModel):
    bid_worthiness: float = Field(default=1.0, ge=0.0, le=1.0)
    skip_reason: str | None = None
    job_type: JobType = "unknown"
    estimated_complexity: Literal["low", "medium", "high"] = "medium"
    recommended_tone_override: Tone | None = None


class GenerateBidResponse(BaseModel):
    status: Literal["success", "skipped"] = "success"
    skip_reason: str | None = None
    run_id: str | None = None
    analysis: JobAnalysis | None = None
    research: ResearchSummary | None = None
    bid: BidDraft | None = None
    quality: QualityReport | None = None
    match: ProfileMatch | None = None
    job_score: JobScore | None = None
    manual_submission_reminder: str = (
        "Review the proposal, adjust any personal details, copy it manually, and submit it yourself."
    )


class BidOutcomeUpdate(BaseModel):
    status: Literal["sent", "responded", "hired"]
    notes: str | None = None


class BidOutcomeResponse(BaseModel):
    run_id: str
    status: str
    notes: str | None = None
    recorded_at: str
    updated_at: str
