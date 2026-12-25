"""Runtime configuration, read from environment variables (and ``.env``).

Every value has a safe default so the demo runs with zero setup. See
``.env.example`` for the full list.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from silent_guardian.models import Contact

try:  # python-dotenv is optional at import time
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _float(value: str | None, default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except ValueError:
        return default


def _list(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return list(default)
    return [v.strip() for v in value.split(",") if v.strip()]


DEFAULT_CONTACTS = [
    Contact("Mum", "whatsapp:+2348000000000"),
    Contact("Brother", "whatsapp:+2348000000001"),
    Contact("Friend", "whatsapp:+2348000000002"),
]


@dataclass
class Settings:
    # --- who we protect --------------------------------------------------
    user_name: str = "Amara"
    user_address: str = "whatsapp:+2348099999999"
    country: str = "NG"
    trusted_contacts: list[Contact] = field(default_factory=lambda: list(DEFAULT_CONTACTS))
    authority: Contact | None = None   # police / security desk that gets YES escalations

    # --- verification ----------------------------------------------------
    safe_word: str = "Mango"
    duress_word: str = "Pawpaw"        # looks like a cancel, secretly escalates

    # --- decision thresholds --------------------------------------------
    alert_threshold: float = 0.80
    watch_threshold: float = 0.40
    instant_alert_threshold: float = 0.92
    alert_persistence: int = 2         # consecutive ALERT-level readings before acting
    min_learning_days: int = 5
    update_interval_min: float = 10.0  # how often to send live updates during an incident

    # --- plumbing --------------------------------------------------------
    data_dir: Path = Path(".guardian")
    channels: list[str] = field(default_factory=lambda: ["console"])
    public_base_url: str = "http://localhost:8080"
    narrator: str = "template"         # template | claude
    claude_model: str = "claude-opus-5-5"
    disabled_detectors: list[str] = field(default_factory=list)

    # --- integrations ----------------------------------------------------
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_number: str = "whatsapp:+14155238886"
    twilio_sms_number: str = ""
    validate_twilio_signature: bool = True
    webhook_url: str = ""
    ingest_token: str = ""

    @property
    def db_path(self) -> Path:
        return self.data_dir / "memory.db"

    @property
    def timelines_dir(self) -> Path:
        return self.data_dir / "timelines"

    @property
    def maps_dir(self) -> Path:
        return self.data_dir / "maps"

    def with_overrides(self, **kwargs) -> "Settings":
        return replace(self, **kwargs)

    @classmethod
    def from_env(cls, env_file: str | os.PathLike | None = ".env") -> "Settings":
        if load_dotenv is not None and env_file and Path(env_file).exists():
            load_dotenv(env_file, override=False)
        e = os.environ.get

        contacts: list[Contact] = []
        for i in range(1, 10):
            addr = e(f"TRUSTED_CONTACT_{i}")
            if addr:
                contacts.append(Contact(e(f"TRUSTED_CONTACT_{i}_NAME", f"Contact {i}"), addr))
        authority = None
        if e("AUTHORITY_CONTACT"):
            authority = Contact(e("AUTHORITY_NAME", "Police"), e("AUTHORITY_CONTACT"), "authority")

        d = cls()
        return cls(
            user_name=e("USER_NAME", d.user_name),
            user_address=e("USER_PHONE", d.user_address),
            country=e("COUNTRY", d.country).upper(),
            trusted_contacts=contacts or list(DEFAULT_CONTACTS),
            authority=authority,
            safe_word=e("SAFE_WORD", d.safe_word),
            duress_word=e("DURESS_WORD", d.duress_word),
            alert_threshold=_float(e("ALERT_THRESHOLD"), d.alert_threshold),
            watch_threshold=_float(e("WATCH_THRESHOLD"), d.watch_threshold),
            instant_alert_threshold=_float(e("INSTANT_ALERT_THRESHOLD"), d.instant_alert_threshold),
            alert_persistence=int(_float(e("ALERT_PERSISTENCE"), d.alert_persistence)),
            min_learning_days=int(_float(e("MIN_LEARNING_DAYS"), d.min_learning_days)),
            update_interval_min=_float(e("UPDATE_INTERVAL_MIN"), d.update_interval_min),
            data_dir=Path(e("GUARDIAN_DATA_DIR", str(d.data_dir))),
            channels=_list(e("ALERT_CHANNELS"), d.channels),
            public_base_url=e("PUBLIC_BASE_URL", d.public_base_url).rstrip("/"),
            narrator=e("NARRATOR", d.narrator).lower(),
            claude_model=e("CLAUDE_MODEL", d.claude_model),
            disabled_detectors=_list(e("DISABLED_DETECTORS"), []),
            twilio_account_sid=e("TWILIO_ACCOUNT_SID", ""),
            twilio_auth_token=e("TWILIO_AUTH_TOKEN", ""),
            twilio_whatsapp_number=e("TWILIO_WHATSAPP_NUMBER", d.twilio_whatsapp_number),
            twilio_sms_number=e("TWILIO_SMS_NUMBER", ""),
            validate_twilio_signature=_bool(e("VALIDATE_TWILIO_SIGNATURE"), True),
            webhook_url=e("WEBHOOK_URL", ""),
            ingest_token=e("INGEST_TOKEN", ""),
        )


# Emergency numbers included in escalation messages. Add your country here.
EMERGENCY_NUMBERS: dict[str, dict[str, str]] = {
    "NG": {"National Emergency": "112", "Police": "199"},
    "AE": {"Police": "999", "Ambulance": "998", "Dubai Police (non-emergency)": "901"},
    "GH": {"Police": "191", "Emergency": "112"},
    "KE": {"Police / Emergency": "999 / 112"},
    "ZA": {"Police": "10111", "Emergency (mobile)": "112"},
    "GB": {"Emergency": "999"},
    "US": {"Emergency": "911"},
}
