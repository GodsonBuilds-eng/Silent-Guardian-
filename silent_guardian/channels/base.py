"""Alert channel plug-in contract.

A channel delivers a text message to a ``Contact``. Register new channels with
``@register_channel`` and enable them with ``ALERT_CHANNELS=console,whatsapp``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from silent_guardian.models import Contact, Delivery

if TYPE_CHECKING:
    from silent_guardian.config import Settings


class ChannelUnavailable(RuntimeError):
    """Raised by a channel's constructor when it is not configured."""


class Channel:
    name: ClassVar[str] = "channel"
    description: ClassVar[str] = ""

    def __init__(self, settings: "Settings"):
        self.settings = settings

    def accepts(self, contact: Contact) -> bool:
        """Can this channel reach that address? (e.g. WhatsApp needs 'whatsapp:')."""
        return True

    def send(self, contact: Contact, message: str) -> Delivery:  # pragma: no cover
        raise NotImplementedError


_CHANNELS: dict[str, type[Channel]] = {}


def register_channel(cls: type[Channel]) -> type[Channel]:
    _CHANNELS[cls.name] = cls
    return cls


def registered_channels() -> dict[str, type[Channel]]:
    return dict(_CHANNELS)


class Dispatcher:
    """Sends a message through every enabled channel that accepts the contact.

    If no real channel is available or all fail, the console channel is used
    so an alert is never silently dropped.
    """

    def __init__(self, settings: "Settings", printer=None):
        self.settings = settings
        self.channels: list[Channel] = []
        self.unavailable: dict[str, str] = {}
        for name in settings.channels:
            cls = _CHANNELS.get(name)
            if cls is None:
                self.unavailable[name] = "unknown channel"
                continue
            try:
                ch = cls(settings)
            except ChannelUnavailable as exc:
                self.unavailable[name] = str(exc)
                continue
            if printer is not None and hasattr(ch, "printer"):
                ch.printer = printer
            self.channels.append(ch)
        self._fallback = _CHANNELS["console"](settings)
        if printer is not None:
            self._fallback.printer = printer
        self.sent: list[tuple[Contact, str, list[Delivery]]] = []

    def send(self, contact: Contact, message: str) -> list[Delivery]:
        results = [ch.send(contact, message) for ch in self.channels if ch.accepts(contact)]
        if not any(r.ok for r in results):
            results.append(self._fallback.send(contact, message))
        self.sent.append((contact, message, results))
        return results

    def broadcast(self, contacts: list[Contact], message: str) -> list[Delivery]:
        out: list[Delivery] = []
        for c in contacts:
            out.extend(self.send(c, message))
        return out
