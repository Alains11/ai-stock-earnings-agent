from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

try:
    from .monthly_digest import run_monthly_digest
    from .share_links import create_share_link, resolve_shared_digest
except ImportError:
    from monthly_digest import run_monthly_digest
    from share_links import create_share_link, resolve_shared_digest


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
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.verify_share_token:
        print(resolve_shared_digest(args.verify_share_token, args.reports_dir))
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

    print(f"Report written to {output_path}")


if __name__ == "__main__":
    main()
