"""Example plug-in channel: Telegram bot.

Enable it:
    GUARDIAN_PLUGINS=examples.plugins.telegram_channel
    TELEGRAM_BOT_TOKEN=123456:ABC...
    ALERT_CHANNELS=console,telegram
    TRUSTED_CONTACT_4=telegram:<chat id>
    TRUSTED_CONTACT_4_NAME=Uncle
"""

from __future__ import annotations

import json
import os
import urllib.request

from silent_guardian.channels import Channel, ChannelUnavailable, register_channel
from silent_guardian.models import Contact, Delivery


@register_channel
class TelegramChannel(Channel):
    name = "telegram"
    description = "Telegram Bot API (contacts addressed as telegram:<chat_id>)."

    def __init__(self, settings):
        super().__init__(settings)
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        if not self.token:
            raise ChannelUnavailable("TELEGRAM_BOT_TOKEN not set")

    def accepts(self, contact: Contact) -> bool:
        return contact.address.startswith("telegram:")

    def send(self, contact: Contact, message: str) -> Delivery:
        chat_id = contact.address.removeprefix("telegram:")
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            data=json.dumps({"chat_id": chat_id, "text": message}).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return Delivery(self.name, contact.masked, resp.status == 200, f"HTTP {resp.status}")
        except Exception as exc:
            return Delivery(self.name, contact.masked, False, str(exc))
