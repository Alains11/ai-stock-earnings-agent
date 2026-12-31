# Fortune 500 Monthly Earnings Agent

This agent fetches monthly earnings releases, matches them to the companies in
`data/fortune500.csv`, calculates EPS and revenue beats versus consensus, and
writes a Markdown digest with sector breakdowns.

## Setup

Install the project's Python dependencies, then set a Finnhub API key:

```sh
export FINNHUB_API_KEY="your-key"
```

Replace the starter CSV with the current Fortune 500 list. It must contain
`ticker`, `company`, and `sector` columns.

## Run a monthly digest

The default is the previous completed calendar month:

```sh
cd /path/to/ai-earnings-reporter-agent
python app.py --monthly --output reports/latest.md
```

To backfill a specific month:

```sh
python app.py --monthly --month 2026-08 --output reports/2026-08.md
```

Schedule the command with cron, GitHub Actions, or another job scheduler on the
first day of each month. Finnhub is the source for actual and consensus
earnings values; missing API data is reported as an empty digest rather than
fabricated.

## Development

```sh
pip install pytest
python -m pytest tests/ -q
pre-commit install  # optional: run hooks on commit
```

## Share links and scheduled unlock

Mint an anyone-with-the-link share token for a generated digest. It unlocks
at the scheduled time and expires 48 hours after unlock (configurable):

```sh
export DIGEST_SHARE_SECRET=<your-secret>
python app.py --output reports/2026-12.md --share-link \
  --unlock-at 2027-01-01T12:00:00Z --base-url https://example.com
python app.py --output unused --verify-share-token <token> --reports-dir reports
```

Tokens are HMAC-SHA256 signed (stdlib only, see `share_links.py`); locked or
expired links are rejected, and only the digest file name is carried.
