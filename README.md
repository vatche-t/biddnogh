# Freelance Bid Agent

Manual, human-in-the-loop proposal generator for Upwork/Freelancer jobs.

It does **not** scrape job boards, auto-submit proposals, or interact with marketplace pages. You paste a job description, review the generated bid, then manually submit it yourself.

## Quickstart

```bash
uv sync --extra dev
cp .env.example .env
```

Add your `OPENAI_API_KEY` to `.env`, then run:

```bash
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

If you are running inside WSL and opening the app from a Windows browser, bind to all WSL interfaces:

```bash
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Then open one of these in Windows:

```text
http://localhost:8000/
http://localhost:8000/docs
http://<your-wsl-ip>:8000/
http://<your-wsl-ip>:8000/docs
```

Get your WSL IP with:

```bash
hostname -I | awk '{print $1}'
```

## Production Architecture

This is now orchestrated with LangGraph, not a loose prompt chain.

Graph:

```text
analyze -> research -> write -> quality
                         ^       |
                         |       v
                       revise <- fail
```

Reliability controls:

- LangGraph `StateGraph` gives explicit node boundaries and deterministic routing.
- SQLite checkpoints persist each graph run under a unique `run_id`.
- `durability="sync"` persists graph state before moving to the next step.
- OpenAI calls use structured Pydantic outputs.
- LLM calls retry with exponential backoff.
- Research search calls are capped.
- The quality gate can trigger limited revisions before returning.
- The final response includes `run_id` for audit/debugging.

Production environment knobs:

```text
BID_AGENT_MAX_RESEARCH_TOOL_CALLS=3
BID_AGENT_MAX_REVISIONS=2
BID_AGENT_LLM_MAX_RETRIES=2
BID_AGENT_CHECKPOINT_PATH=data/bid_agent_checkpoints.sqlite
```

## How Online Research Works

The app does not search Upwork or Freelancer. You manually paste the job post.

The agent uses a controlled research flow:

1. `analyze_job` reads the pasted job post and extracts the client's pain, deliverables, technical hurdles, and 2-4 solution-focused search queries.
2. `research_job` is the only stage allowed to use online search. It uses OpenAI hosted `web_search` and is capped by `BID_AGENT_MAX_RESEARCH_TOOL_CALLS`.
3. `write_bid` does not search. It only uses your profile, bid rules, job analysis, and research summary.
4. `quality` checks the final bid for banned phrases and off-platform contact language.

To disable online research:

```text
BID_AGENT_DISABLE_WEB_SEARCH=true
```

To limit search harder:

```text
BID_AGENT_MAX_RESEARCH_TOOL_CALLS=1
```

API docs:

```text
http://127.0.0.1:8000/docs
```

Easy paste-and-generate page:

```text
http://127.0.0.1:8000/
```

Generate a bid:

```bash
curl -X POST http://127.0.0.1:8000/generate-bid \
  -H "Content-Type: application/json" \
  -d '{"platform":"upwork","description":"Paste the full job post here..."}'
```

CLI:

```bash
uv run python -m app.cli --platform upwork --file job.txt
```

## Edit Your Profile

Update `data/my_profile.md` with your real stack, portfolio, proof, rates, and industries. The agent is instructed to avoid claiming anything that is not in that file.
