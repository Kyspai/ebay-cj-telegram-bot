from __future__ import annotations

from typing import Any, Dict, List, Optional

import requests


class TelegramClient:
    def __init__(self, bot_token: str, chat_id: str) -> None:
        self.bot_token = bot_token
        self.chat_id = str(chat_id)
        self.base_url = f"https://api.telegram.org/bot{bot_token}"

    @property
    def configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def send_order_approval(self, text: str, order_id: str) -> Optional[int]:
        if not self.configured:
            print("[DRY_RUN][TELEGRAM] Bot token/chat_id tanimli degil; mesaj konsola simule edildi.")
            print(text)
            return None

        reply_markup = {
            "inline_keyboard": [
                [
                    {"text": "✅ Onayla & CJ'ye Gönder", "callback_data": f"approve:{order_id}"},
                    {"text": "❌ Atla", "callback_data": f"skip:{order_id}"},
                ]
            ]
        }
        resp = requests.post(
            f"{self.base_url}/sendMessage",
            json={
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": reply_markup,
            },
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("result", {}).get("message_id")

    def send_notice(self, text: str) -> None:
        if not self.configured:
            print(f"[DRY_RUN][TELEGRAM] {text}")
            return
        resp = requests.post(
            f"{self.base_url}/sendMessage",
            json={
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=20,
        )
        resp.raise_for_status()

    def get_updates(self, offset: int = 0) -> List[Dict[str, Any]]:
        if not self.configured:
            return []
        resp = requests.get(
            f"{self.base_url}/getUpdates",
            params={
                "offset": offset,
                "timeout": 0,
                "allowed_updates": '["callback_query"]',
            },
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("result", [])

    def answer_callback(self, callback_query_id: str, text: str) -> None:
        if not self.configured:
            return
        requests.post(
            f"{self.base_url}/answerCallbackQuery",
            json={"callback_query_id": callback_query_id, "text": text, "show_alert": False},
            timeout=15,
        )

    def edit_message(self, message_id: int, new_text: str) -> None:
        if not self.configured:
            return
        requests.post(
            f"{self.base_url}/editMessageText",
            json={
                "chat_id": self.chat_id,
                "message_id": message_id,
                "text": new_text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
