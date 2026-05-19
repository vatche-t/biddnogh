from __future__ import annotations

import json
import logging
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel

from app.agent import BidAgent
from app.costs import CostTracker
from app.outcomes import OutcomeTracker
from app.quality import run_quality_checks
from app.schemas import (
    BidDraft,
    BidOutcomeUpdate,
    BidOutcomeResponse,
    GenerateBidRequest,
    GenerateBidResponse,
    QualityReport,
)
from app.workflow import build_bid_workflow, state_to_response

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"
INDEX_HTML = TEMPLATE_DIR / "index.html"


app = FastAPI(
    title="Freelance Bid Agent API",
    description="Manual proposal generator. Paste a job post, review the output, and submit it yourself.",
    version="0.1.0",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@lru_cache(maxsize=1)
def get_agent() -> BidAgent:
    return BidAgent()


@lru_cache(maxsize=1)
def get_outcome_tracker() -> OutcomeTracker:
    from app.config import get_settings
    return OutcomeTracker(get_settings().costs_db_path.parent / "bid_outcomes.sqlite")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def home() -> HTMLResponse:
    return HTMLResponse(INDEX_HTML.read_text(encoding="utf-8"))


@app.post("/generate-bid", response_model=GenerateBidResponse)
async def generate_bid(
    request: GenerateBidRequest,
    agent: Annotated[BidAgent, Depends(get_agent)],
) -> GenerateBidResponse:
    return await run_in_threadpool(agent.generate_bid, request)


@app.post("/generate-bid/stream")
async def generate_bid_stream(
    request: GenerateBidRequest,
    agent: Annotated[BidAgent, Depends(get_agent)],
) -> StreamingResponse:
    async def event_generator():
        run_id = str(uuid.uuid4())
        initial_input = {"request": request.model_dump(), "run_id": run_id, "revision_count": 0}
        accumulated: dict = dict(initial_input)
        try:
            agent.settings.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            async with AsyncSqliteSaver.from_conn_string(str(agent.settings.checkpoint_path)) as checkpointer:
                await checkpointer.setup()
                workflow = build_bid_workflow(agent).compile(checkpointer=checkpointer)
                last_heartbeat = time.monotonic()
                async for update in workflow.astream(
                    initial_input,
                    {
                        "configurable": {"thread_id": run_id},
                        "metadata": {
                            "run_id": run_id,
                            "prompt_version": agent.prompt_version,
                            "platform": request.platform,
                            "model": request.model or agent.settings.model,
                        },
                    },
                    stream_mode="updates",
                    durability="sync",
                ):
                    for node_name, node_output in update.items():
                        accumulated.update(node_output)
                        data = json.dumps(
                            {"event": "node_complete", "node": node_name, "payload": node_output}
                        )
                        yield f"data: {data}\n\n"
                    if time.monotonic() - last_heartbeat > 15:
                        yield ": heartbeat\n\n"
                        last_heartbeat = time.monotonic()

                final_response = state_to_response(accumulated)
                agent._run_logger.log(accumulated, prompt_version=agent.prompt_version)
                if final_response.status == "success" and final_response.bid:
                    await run_in_threadpool(
                        agent.rag.store,
                        run_id=run_id,
                        job_text=request.description,
                        proposal=final_response.bid.copy_ready_text,
                        platform=final_response.bid.platform,
                    )
                yield (
                    "data: "
                    f"{json.dumps({'event': 'done', 'run_id': run_id, 'payload': final_response.model_dump()})}"
                    "\n\n"
                )
        except Exception as exc:
            logger.error("generate_bid_stream error run_id=%s: %r", run_id, exc)
            yield f"data: {json.dumps({'event': 'error', 'message': str(exc)})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/runs")
async def get_runs(limit: int = 50) -> list[dict]:
    from app.config import get_settings

    log_path = get_settings().log_path
    if not log_path.exists():
        return []

    lines = log_path.read_text(encoding="utf-8").splitlines()
    entries = []
    for line in lines[-limit:]:
        try:
            entries.append(json.loads(line))
        except Exception:
            pass
    return list(reversed(entries))


@app.post("/bids/{run_id}/outcome", response_model=BidOutcomeResponse)
async def set_bid_outcome(
    run_id: str,
    body: BidOutcomeUpdate,
    tracker: Annotated[OutcomeTracker, Depends(get_outcome_tracker)],
    agent: Annotated[BidAgent, Depends(get_agent)],
) -> BidOutcomeResponse:
    result = tracker.upsert(run_id, body.status, body.notes)
    # Update RAG store outcome so future retrievals are filtered correctly
    agent.rag.update_outcome(run_id, body.status)
    return BidOutcomeResponse(**result)


@app.get("/costs")
async def get_costs(limit: int = 20) -> list[dict]:
    from app.config import get_settings
    import sqlite3
    db_path = get_settings().costs_db_path
    if not db_path.exists():
        return []
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM bid_costs ORDER BY recorded_at DESC LIMIT ?", (limit,)
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception as exc:
        logger.warning("get_costs error: %r", exc)
        return []


class ReCritiqueRequest(BaseModel):
    text: str
    platform: str = "upwork"
    description: str = ""


@app.post("/re-critique", response_model=QualityReport)
async def re_critique(
    body: ReCritiqueRequest,
    agent: Annotated[BidAgent, Depends(get_agent)],
) -> QualityReport:
    draft = BidDraft(
        platform=body.platform,
        preview_hook=body.text[:120],
        proposal=body.text,
        copy_ready_text=body.text,
        suggested_terms="",
    )
    request = GenerateBidRequest(
        description=body.description if len(body.description) >= 30 else body.description.ljust(30),
        platform=body.platform,
    )
    report = run_quality_checks(
        draft,
        request,
        agent.context.banned_phrases,
        agent.context.profile,
    )
    if report.passed and report.score == 0:
        report.score = 1.0
    return report


class ProviderOverride(BaseModel):
    provider: str  # "openai" or "gemini"


@app.get("/provider")
async def get_provider(agent: Annotated[BidAgent, Depends(get_agent)]) -> dict:
    return {
        "active_provider": agent.active_provider,
        "openai_model": agent.settings.model,
        "gemini_fallback_model": agent.settings.gemini_fallback_model,
        "gemini_available": bool(agent.settings.gemini_api_key),
    }


@app.post("/provider")
async def set_provider(
    body: ProviderOverride,
    agent: Annotated[BidAgent, Depends(get_agent)],
) -> dict:
    agent.set_provider(body.provider)
    return {"active_provider": agent.active_provider}
