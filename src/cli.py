from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from src.config import CrewConfig
from src.orchestrator import ReviewOrchestrator
from src.repository import prepare_local_repository


async def _run_review(args: argparse.Namespace) -> int:
    config = CrewConfig.from_env()
    orchestrator = ReviewOrchestrator(config)
    prepared = prepare_local_repository(Path(args.repo), args.base, args.head)
    try:
        snapshot = prepared.build_snapshot(
            title=f"Local review: {args.base}...{args.head}",
            body="Local CLI review",
            repo_name=Path(args.repo).resolve().name,
        )
        agents, _, estimate = orchestrator.estimate_cost(snapshot)
        print(
            f"Estimated cost: ${estimate.estimated_usd:.4f} "
            f"({estimate.input_tokens} input tokens, {estimate.output_tokens} output tokens) "
            f"across {len(agents)} agents."
        )
        review = await orchestrator.review_pr(snapshot)
        print("")
        print(review.markdown)
        print("")
        print(
            f"Actual estimated spend: ${review.cost_estimate.estimated_usd:.4f} "
            f"({review.cost_estimate.input_tokens} input tokens, {review.cost_estimate.output_tokens} output tokens)."
        )
        return 0
    finally:
        prepared.cleanup()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="crew", description="Multi-agent code review crew.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    review = subparsers.add_parser("review", help="Review a local repo diff.")
    review.add_argument("--repo", required=True, help="Path to the checked-out repository.")
    review.add_argument("--base", required=True, help="Base ref, branch, or commit.")
    review.add_argument("--head", required=True, help="Head ref, branch, or commit.")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "review":
        return asyncio.run(_run_review(args))
    parser.error(f"Unsupported command: {args.command}")
    return 2
