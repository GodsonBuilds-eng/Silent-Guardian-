"""Understanding replies.

Who is speaking matters as much as what they say:

* the **user** can cancel with the safe word - or send the **duress word**,
  which looks like a cancel to anyone watching but silently escalates;
* a **trusted contact** can reply YES (call police), SAFE (I've reached them)
  or STATUS (where are they now?).
"""

from __future__ import annotations

import hmac
import re
from dataclasses import dataclass
from enum import Enum

from silent_guardian.models import Contact


class Intent(str, Enum):
    SAFE_WORD = "safe_word"
    DURESS = "duress"
    ESCALATE = "escalate"
    CONTACT_SAFE = "contact_safe"
    STATUS = "status"
    UNKNOWN = "unknown"


YES_WORDS = {"yes", "y", "yes!", "police", "help", "escalate", "call police", "bẹẹni", "ee", "eh"}  # English, Yoruba, Igbo, Pidgin
SAFE_WORDS = {"safe", "found", "she is safe", "he is safe", "they are safe", "ok", "okay", "with me", "i found her", "i found him"}
STATUS_WORDS = {"status", "where", "location", "update", "?"}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s?!]", "", text.strip().lower()))


def _same_word(a: str, b: str) -> bool:
    return bool(b) and hmac.compare_digest(_norm(a).encode(), _norm(b).encode())


def same_number(a: str, b: str) -> bool:
    digits = lambda s: re.sub(r"\D", "", s)  # noqa: E731
    return bool(digits(a)) and digits(a) == digits(b)


@dataclass
class Sender:
    contact: Contact | None
    is_user: bool

    @property
    def name(self) -> str:
        return self.contact.name if self.contact else "unknown sender"


def identify(address: str, user_address: str, contacts: list[Contact]) -> Sender:
    if same_number(address, user_address):
        return Sender(Contact("user", user_address, "user"), True)
    for c in contacts:
        if same_number(address, c.address):
            return Sender(c, False)
    return Sender(None, False)


def classify(text: str, sender: Sender, safe_word: str, duress_word: str) -> Intent:
    if sender.is_user:
        if _same_word(text, duress_word):
            return Intent.DURESS
        if _same_word(text, safe_word):
            return Intent.SAFE_WORD
        return Intent.STATUS if _norm(text) in STATUS_WORDS else Intent.UNKNOWN
    if sender.contact is None:
        return Intent.UNKNOWN  # strangers cannot cancel or escalate
    t = _norm(text)
    if t in YES_WORDS or t.startswith("yes"):
        return Intent.ESCALATE
    if t in SAFE_WORDS:
        return Intent.CONTACT_SAFE
    if t in STATUS_WORDS:
        return Intent.STATUS
    return Intent.UNKNOWN
