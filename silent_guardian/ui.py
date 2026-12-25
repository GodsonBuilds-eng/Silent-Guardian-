"""Terminal presentation (uses ``rich`` when installed, plain text otherwise)."""

from __future__ import annotations

import time

from silent_guardian.models import Assessment, Contact, Decision

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.markup import escape
    from rich.text import Text

    console = Console(highlight=False)
    RICH = True
except ImportError:  # pragma: no cover
    console = None
    RICH = False

    def escape(text: str) -> str:  # type: ignore[misc]
        return text

COLORS = {Decision.SAFE: "green", Decision.WATCH: "yellow", Decision.ALERT: "bold red"}


class UI:
    def __init__(self, fast: bool = False, quiet: bool = False):
        self.fast = fast
        self.quiet = quiet

    def pause(self, seconds: float) -> None:
        if not self.fast:
            time.sleep(seconds)

    def print(self, text: str = "", style: str | None = None) -> None:
        if self.quiet:
            return
        if RICH:
            console.print(text, style=style)
        else:
            print(_strip(text))

    def banner(self, title: str, subtitle: str = "") -> None:
        if self.quiet:
            return
        if RICH:
            console.print(Panel.fit(f"[bold]{title}[/bold]\n{subtitle}", border_style="red"))
        else:
            print("=" * 64 + f"\n{title}\n{subtitle}\n" + "=" * 64)

    def section(self, title: str) -> None:
        if self.quiet:
            return
        if RICH:
            console.rule(f"[bold cyan]{title}")
        else:
            print(f"\n--- {title} ---")

    def bullets(self, lines: list[str], style: str = "") -> None:
        for line in lines:
            self.print(f"  • {escape(line)}", style or None)

    def decision(self, clock: str, a: Assessment, note: str = "") -> None:
        if self.quiet:
            return
        color = COLORS[a.decision]
        bar = _bar(a.score)
        self.print(f"  [{clock}] [{color}]{a.decision.value:<5}[/{color}] {bar} {a.percent:>3}%  {note}")
        for r in a.reasons[:4]:
            style = "dim" if r.startswith("(") else None
            self.print(f"            - {escape(r)}", style)
        for r in a.ruled_out[:3]:
            self.print(f"            x {escape(r)}", "dim")

    def message(self, contact: Contact, text: str) -> None:
        if self.quiet:
            return
        title = f"WhatsApp -> {contact.name} ({contact.masked})"
        if contact.role == "authority":
            title = f"Escalation -> {contact.name}"
        if RICH:
            console.print(Panel(Text(text), title=title, border_style="red" if "🚨" in text or "⚠" in text
                                else "green" if "✅" in text else "blue", width=96))
        else:
            print(f"\n[{title}]\n{text}\n")

    def table(self, title: str, columns: list[str], rows: list[list[str]]) -> None:
        if self.quiet:
            return
        if RICH:
            t = Table(title=title, show_lines=False)
            for c in columns:
                t.add_column(c)
            for r in rows:
                t.add_row(*r)
            console.print(t)
        else:
            print(title)
            for r in rows:
                print("  " + " | ".join(r))


def _bar(score: float, width: int = 20) -> str:
    n = int(round(score * width))
    color = "green" if score < 0.4 else "yellow" if score < 0.8 else "red"
    return f"[{color}]{'█' * n}[/{color}][dim]{'░' * (width - n)}[/dim]"


def _strip(text: str) -> str:
    import re

    return re.sub(r"\[/?[a-z ]+\]", "", text)
