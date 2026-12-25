"""Silent Guardian - an agentic AI that knows your normal life and gets you help
when you cannot ask for it yourself.

Public entry points:

    from silent_guardian import SilentGuardian, Settings
    guardian = SilentGuardian(Settings.from_env())
    guardian.ingest(telemetry)          # feed a GPS / phone reading
    guardian.handle_reply(sender, text) # feed an inbound WhatsApp reply
"""

__version__ = "1.0.0"

from silent_guardian.config import Settings  # noqa: E402
from silent_guardian.agent.guardian import SilentGuardian  # noqa: E402

__all__ = ["Settings", "SilentGuardian", "__version__"]
