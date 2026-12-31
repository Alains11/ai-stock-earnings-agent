from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

try:
    from .monthly_digest import run_monthly_digest
    from .share_links import create_share_link, resolve_shared_digest
    from .traces import emit_action_trace
except ImportError:
    from monthly_digest import run_monthly_digest
    from share_links import create_share_link, resolve_shared_digest
    from traces import emit_action_trace


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the financial earnings briefing workflow.")
    parser.add_argument("--input", help="Path to the input JSON file for a single-company report")
    parser.add_argument("--output", required=True, help="Path to the output Markdown report")
    parser.add_argument(
        "--monthly",
        action="store_true",
        help="Fetch and write the previous calendar month's Fortune 500 digest",
    )
    parser.add_argument(
        "--month",
        help="Month to fetch in YYYY-MM format (defaults to the previous calendar month)",
    )
    parser.add_argument(
        "--share-link",
        action="store_true",
        help="Print an expiring share link for the digest at --output (needs DIGEST_SHARE_SECRET)",
    )
    parser.add_argument("--unlock-at", help="Scheduled unlock time, ISO 8601 (e.g. 2027-01-01T12:00:00Z)")
    parser.add_argument("--share-ttl-hours", type=float, default=48, help="Share link lifetime in hours")
    parser.add_argument("--base-url", help="Base URL for the printed share link")
    parser.add_argument("--verify-share-token", help="Verify a share token against --reports-dir")
    parser.add_argument("--reports-dir", type=Path, default=Path("reports"))
    parser.add_argument(
        "--fortune500",
        type=Path,
        help="Path to a Fortune 500 CSV (ticker,company,sector)",
    )
    parser.add_argument("--model", help="Model name override (sets MODEL_NAME; registry selection still applies)")
    parser.add_argument("--registry-url", help="Loop registry base URL (sets LOOP_REGISTRY_URL)")
    parser.add_argument("--registry-file", help="Loop registry JSON file (sets LOOP_REGISTRY_FILE)")
    parser.add_argument("--trace-path", help="JSONL trace file (sets LOOP_TRACE_PATH; default traces.jsonl)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.model:
        os.environ["MODEL_NAME"] = args.model
    if args.registry_url:
        os.environ["LOOP_REGISTRY_URL"] = args.registry_url
    if args.registry_file:
        os.environ["LOOP_REGISTRY_FILE"] = args.registry_file
    if args.trace_path:
        os.environ["LOOP_TRACE_PATH"] = args.trace_path
    if args.verify_share_token:
        try:
            resolved = resolve_shared_digest(args.verify_share_token, args.reports_dir)
        except Exception as exc:
            emit_action_trace(
                "share_link.resolve_failed",
                {"error": type(exc).__name__},
                severity="warning",
            )
            raise
        emit_action_trace("share_link.resolved", {"digest": resolved.name})
        print(resolved)
        return
    output_path = Path(args.output)
    if args.share_link:
        unlock_at = (
            datetime.fromisoformat(args.unlock_at.replace("Z", "+00:00"))
            if args.unlock_at
            else None
        )
        link = create_share_link(
            output_path,
            unlock_at=unlock_at,
            ttl_hours=args.share_ttl_hours,
            base_url=args.base_url,
        )
        # Never trace the token itself, only the digest name and window.
        emit_action_trace(
            "share_link.created",
            {
                "digest": link.digest,
                "unlock_at": link.unlock_at.isoformat() if link.unlock_at else None,
                "expires_at": link.expires_at.isoformat(),
                "ttl_hours": args.share_ttl_hours,
            },
        )
        print(link.url or link.token)
        print(f"Unlocks: {link.unlock_at or 'now'}  Expires: {link.expires_at.isoformat()}")
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if args.monthly:
        if args.input:
            raise SystemExit("--input cannot be combined with --monthly")
        report = run_monthly_digest(month=args.month, fortune500_path=args.fortune500)
    else:
        if not args.input:
            raise SystemExit("--input is required unless --monthly is used")
        try:
            from .workflow import run_workflow
        except ImportError:
            from workflow import run_workflow
        input_path = Path(args.input)
        with input_path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        report = run_workflow(payload)
    output_path.write_text(report, encoding="utf-8")
    emit_action_trace(
        "digest.generated",
        {
            "output": output_path.name,
            "monthly": bool(args.monthly),
            "month": args.month,
            "bytes": len(report.encode("utf-8")),
        },
    )

    print(f"Report written to {output_path}")


if __name__ == "__main__":
    main()
