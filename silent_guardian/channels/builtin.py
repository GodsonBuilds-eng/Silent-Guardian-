"""Built-in channels: console, outbox file, Twilio WhatsApp, Twilio SMS, webhook."""

from __future__ import annotations

import json
import logging
import urllib.request
from datetime import datetime

from silent_guardian.channels.base import Channel, ChannelUnavailable, register_channel
from silent_guardian.models import Contact, Delivery

log = logging.getLogger(__name__)


@register_channel
class ConsoleChannel(Channel):
    name = "console"
    description = "Prints messages to the terminal (demo / development)."
    printer = None  # optional callable(contact, message) injected by the UI

    def send(self, contact: Contact, message: str) -> Delivery:
        if self.printer:
            self.printer(contact, message)
        else:
            print(f"\n--> [{contact.name} {contact.masked}]\n{message}\n")
        return Delivery(self.name, contact.masked, True, "printed")


@register_channel
class OutboxChannel(Channel):
    name = "outbox"
    description = "Appends every message as JSON to <data_dir>/outbox.jsonl (audit trail, tests)."

    def send(self, contact: Contact, message: str) -> Delivery:
        path = self.settings.data_dir / "outbox.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": datetime.now().isoformat(), "to": contact.address,
                                "name": contact.name, "message": message}) + "\n")
        return Delivery(self.name, contact.masked, True, str(path))


class _TwilioChannel(Channel):
    prefix = ""

    def __init__(self, settings):
        super().__init__(settings)
        if not settings.twilio_account_sid or not settings.twilio_auth_token:
            raise ChannelUnavailable("TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN not set")
        try:
            from twilio.rest import Client
        except ImportError as exc:  # pragma: no cover
            raise ChannelUnavailable("pip install twilio") from exc
        self.client = Client(settings.twilio_account_sid, settings.twilio_auth_token)

    def _from(self) -> str:  # pragma: no cover
        raise NotImplementedError

    def _to(self, contact: Contact) -> str:
        return contact.address

    def send(self, contact: Contact, message: str) -> Delivery:
        try:
            msg = self.client.messages.create(from_=self._from(), to=self._to(contact), body=message[:1600])
            return Delivery(self.name, contact.masked, True, msg.sid)
        except Exception as exc:
            log.error("%s delivery to %s failed: %s", self.name, contact.masked, exc)
            return Delivery(self.name, contact.masked, False, str(exc))


@register_channel
class WhatsAppChannel(_TwilioChannel):
    name = "whatsapp"
    description = "WhatsApp via the Twilio API (sandbox or approved sender)."

    def accepts(self, contact: Contact) -> bool:
        return contact.address.startswith("whatsapp:")

    def _from(self) -> str:
        return self.settings.twilio_whatsapp_number


@register_channel
class SMSChannel(_TwilioChannel):
    name = "sms"
    description = "Plain SMS via Twilio - reaches phones with no data connection."

    def __init__(self, settings):
        super().__init__(settings)
        if not settings.twilio_sms_number:
            raise ChannelUnavailable("TWILIO_SMS_NUMBER not set")

    def _from(self) -> str:
        return self.settings.twilio_sms_number

    def _to(self, contact: Contact) -> str:
        return contact.address.removeprefix("whatsapp:")


@register_channel
class WebhookChannel(Channel):
    name = "webhook"
    description = "POSTs JSON {to, name, role, message} to WEBHOOK_URL (Slack, n8n, a control room)."

    def __init__(self, settings):
        super().__init__(settings)
        if not settings.webhook_url:
            raise ChannelUnavailable("WEBHOOK_URL not set")

    def send(self, contact: Contact, message: str) -> Delivery:
        body = json.dumps({"to": contact.address, "name": contact.name, "role": contact.role,
                           "message": message, "text": message}).encode()
        req = urllib.request.Request(self.settings.webhook_url, data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return Delivery(self.name, contact.masked, 200 <= resp.status < 300, f"HTTP {resp.status}")
        except Exception as exc:
            return Delivery(self.name, contact.masked, False, str(exc))
