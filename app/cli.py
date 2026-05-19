from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.agent import BidAgent, pretty_response
from app.schemas import GenerateBidRequest


def _read_job_text(args: argparse.Namespace) -> str:
    if args.file:
        return Path(args.file).read_text(encoding="utf-8")
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise SystemExit("Provide --file job.txt or pipe a job description into stdin.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a manual freelance bid.")
    parser.add_argument("--file", help="Path to a text file containing the job description.")
    parser.add_argument("--platform", default="auto", choices=["auto", "upwork", "freelancer", "general"])
    parser.add_argument("--client-name", default=None)
    parser.add_argument("--extra-context", default=None)
    parser.add_argument("--tone", default="direct", choices=["direct", "warm", "technical", "premium"])
    parser.add_argument("--model", default=None)
    parser.add_argument("--no-milestones", action="store_true")
    args = parser.parse_args()

    job_text = _read_job_text(args)
    request = GenerateBidRequest(
        description=job_text,
        platform=args.platform,
        client_name=args.client_name,
        extra_context=args.extra_context,
        tone=args.tone,
        include_milestones=not args.no_milestones,
        model=args.model,
    )
    response = BidAgent().generate_bid(request)
    print(pretty_response(response))


if __name__ == "__main__":
    main()

