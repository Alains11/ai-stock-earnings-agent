"""Unit tests for sector analytics and digest formatting.

Run: python -m pytest tests/ -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from digest_generator import _fmt_money, _fmt_num, _fmt_pct, build_markdown_digest
from fortune500 import fortune500_lookup, load_fortune500
from sector_analytics import (
    build_digest_records,
    compute_beat_rates,
    notable_misses,
    sector_breakdown,
    top_outperformers,
)

LOOKUP = {
    "AAPL": {"company": "Apple", "sector": "Technology"},
    "JPM": {"company": "JPMorgan Chase", "sector": "Financials"},
}
ENTRIES = [
    {"symbol": "aapl", "date": "2026-01-30", "quarter": 1, "year": 2026,
     "epsActual": 2.2, "epsEstimate": 2.0, "revenueActual": 110.0, "revenueEstimate": 100.0},
    {"symbol": "JPM", "date": "2026-01-14", "quarter": 4, "year": 2025,
     "epsActual": 3.6, "epsEstimate": 4.0, "revenueActual": 90.0, "revenueEstimate": 100.0},
    {"symbol": "ZZZZ", "epsActual": 1.0, "epsEstimate": 1.0},
]


def test_build_digest_records_filters_and_computes_surprise():
    records = build_digest_records(ENTRIES, LOOKUP)
    assert [r["ticker"] for r in records] == ["AAPL", "JPM"]
    assert records[0]["company"] == "Apple"
    assert abs(records[0]["eps_surprise_pct"] - 10.0) < 1e-9
    assert abs(records[1]["revenue_surprise_pct"] + 10.0) < 1e-9


def test_compute_beat_rates():
    rates = compute_beat_rates(build_digest_records(ENTRIES, LOOKUP))
    assert rates["companies_reporting"] == 2
    assert rates["eps_beat_rate_pct"] == 50.0
    assert rates["revenue_beat_rate_pct"] == 50.0


def test_compute_beat_rates_empty():
    rates = compute_beat_rates([])
    assert rates["companies_reporting"] == 0
    assert rates["eps_beat_rate_pct"] is None


def test_top_outperformers_and_misses():
    records = build_digest_records(ENTRIES, LOOKUP)
    assert top_outperformers(records, n=1)[0]["ticker"] == "AAPL"
    assert [r["ticker"] for r in notable_misses(records)] == ["JPM"]


def test_sector_breakdown_counts():
    breakdown = sector_breakdown(build_digest_records(ENTRIES, LOOKUP))
    assert breakdown["Technology"]["company_count"] == 1
    assert breakdown["Financials"]["eps_beat_rate_pct"] == 0.0


def test_formatters_handle_none():
    assert _fmt_pct(None) == "N/A"
    assert _fmt_pct(1.234) == "+1.23%"
    assert _fmt_num(None) == "N/A"
    assert _fmt_money(1234.5) == "$1,234" or _fmt_money(1234.5) == "$1,235"


def test_markdown_digest_mentions_companies():
    records = build_digest_records(ENTRIES, LOOKUP)
    digest = build_markdown_digest("January 2026", records, compute_beat_rates(records), sector_breakdown(records))
    assert "Apple" in digest
    assert "January 2026" in digest


def test_fortune500_sample_loads():
    rows = load_fortune500()
    assert rows and all("ticker" in r for r in rows)
    assert "AAPL" in fortune500_lookup()
