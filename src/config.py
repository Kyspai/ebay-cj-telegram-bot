from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

import yaml


def _to_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    dry_run: bool
    config_path: Path

    # Telegram
    telegram_bot_token: str
    telegram_chat_id: str

    # eBay API
    ebay_client_id: str
    ebay_client_secret: str
    ebay_refresh_token: str
    ebay_env: str  # "production" or "sandbox"

    # CJdropshipping Open API
    cj_api_key: str

    # Private GitHub Gist for stateless persistence (safe for public repos)
    state_gist_id: str
    state_gist_token: str
    state_file_path: Path

    # Optional: allow automated order creation only when explicitly enabled
    allow_cj_order_submit: bool


def load_settings() -> Settings:
    return Settings(
        dry_run=_to_bool(os.getenv("DRY_RUN"), default=True),
        config_path=Path(os.getenv("CONFIG_PATH", "config.yaml")),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        ebay_client_id=os.getenv("EBAY_CLIENT_ID", "").strip(),
        ebay_client_secret=os.getenv("EBAY_CLIENT_SECRET", "").strip(),
        ebay_refresh_token=os.getenv("EBAY_REFRESH_TOKEN", "").strip(),
        ebay_env=os.getenv("EBAY_ENV", "production").strip().lower(),
        cj_api_key=os.getenv("CJ_API_KEY", "").strip(),
        state_gist_id=os.getenv("STATE_GIST_ID", "").strip(),
        state_gist_token=os.getenv("STATE_GIST_TOKEN", "").strip(),
        state_file_path=Path(os.getenv("STATE_FILE_PATH", "state.json")),
        allow_cj_order_submit=_to_bool(os.getenv("ALLOW_CJ_ORDER_SUBMIT"), default=False),
    )


def load_product_config(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Config dosyasi bulunamadi: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if "defaults" not in data:
        data["defaults"] = {}
    if "products" not in data:
        data["products"] = {}
    return data
