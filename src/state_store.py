from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import requests

GIST_FILENAME = "ebay_cj_bot_state.json"


def _empty_state() -> Dict[str, Any]:
    return {
        "telegram_offset": 0,
        "orders": {},
    }


def mask_id(value: str) -> str:
    """Public repo loglari icin ID maskeleme (PII sizintisini engeller)."""
    if not value:
        return "***"
    if len(value) <= 6:
        return f"***{value[-2:]}"
    return f"{value[:3]}***{value[-3:]}"


class StateStore:
    """
    Durum saklama katmani:
    - STATE_GIST_ID ve STATE_GIST_TOKEN varsa PRIVATE GitHub Gist kullanir (public repo icin guvenli).
    - Yoksa lokal state.json dosyasini kullanir (.gitignore icindedir).
    """

    def __init__(self, gist_id: str, gist_token: str, local_path: Path) -> None:
        self.gist_id = gist_id
        self.gist_token = gist_token
        self.local_path = local_path
        self.use_gist = bool(gist_id and gist_token)

    def _gist_headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.gist_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def load(self) -> Dict[str, Any]:
        if self.use_gist:
            resp = requests.get(
                f"https://api.github.com/gists/{self.gist_id}",
                headers=self._gist_headers(),
                timeout=20,
            )
            resp.raise_for_status()
            payload = resp.json()
            files = payload.get("files", {})
            raw = files.get(GIST_FILENAME, {}).get("content", "")
            if not raw.strip():
                return _empty_state()
            return {**_empty_state(), **json.loads(raw.lstrip("\ufeff"))}

        if self.local_path.exists():
            raw = self.local_path.read_text(encoding="utf-8-sig")
            if raw.strip():
                return {**_empty_state(), **json.loads(raw)}
        return _empty_state()

    def save(self, state: Dict[str, Any]) -> None:
        serialized = json.dumps(state, ensure_ascii=False, indent=2)
        if self.use_gist:
            resp = requests.patch(
                f"https://api.github.com/gists/{self.gist_id}",
                headers=self._gist_headers(),
                json={
                    "files": {
                        GIST_FILENAME: {
                            "content": serialized,
                        }
                    }
                },
                timeout=20,
            )
            resp.raise_for_status()
            return

        self.local_path.write_text(serialized, encoding="utf-8")
