from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

try:
    from .model_registry import DEFAULT_MODEL, select_model_info
except ImportError:
    from model_registry import DEFAULT_MODEL, select_model_info

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def get_model_config() -> dict:
    provider = os.getenv("LLM_PROVIDER", "ollama").lower()
    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    # Registry-driven selection (LOOP_REGISTRY_URL / LOOP_REGISTRY_FILE,
    # gate-passed/promoted only) with MODEL_NAME / DEFAULT_MODEL fallback.
    # No registry configured -> the current default, no I/O.
    selection = select_model_info(default=os.getenv("MODEL_NAME", DEFAULT_MODEL))
    return {
        "provider": provider,
        "model_name": selection["model"],
        "model_source": selection["source"],
        "base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        "api_key": api_key,
        "user_agent": os.getenv("SEC_USER_AGENT", "CopilotResearchAgent contact@example.com"),
    }


def get_market_data_config() -> dict:
    return {
        "finnhub_api_key": os.getenv("FINNHUB_API_KEY"),
    }
