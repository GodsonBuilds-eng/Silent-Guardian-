"""Command line: ``python -m silent_guardian <command>``.

    demo       the 2-minute judges' demo (Learn -> Normal -> Danger -> Verify)
    learn      simulate N days of history and learn the routine
    simulate   play one scenario through the agent
    reply      send an inbound reply (safe word, YES, SAFE, STATUS, duress word)
    status     show the learned profile and incidents
    timeline   decrypt an incident timeline into an HTML map
    features   list detectors and alert channels
    serve      run the HTTP server (phone telemetry + Twilio webhook + timeline links)
    reset      delete all local memory
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from datetime import date, datetime, timedelta

from silent_guardian.config import Settings


def _guardian(s: Settings, ui=None):
    from silent_guardian.agent.guardian import SilentGuardian

    printer = ui.message if ui is not None else None
    return SilentGuardian(s, printer=printer)


def cmd_demo(args, s: Settings) -> int:
    from silent_guardian.demo import run_demo

    if args.live:
        s = s.with_overrides(channels=list(dict.fromkeys(["console", *s.channels])))
    else:
        s = s.with_overrides(channels=["console"])
    return run_demo(fast=args.fast, base=s)


def cmd_learn(args, s: Settings) -> int:
    from silent_guardian.simulation import learning_days, telemetry_only
    from silent_guardian.ui import UI

    ui = UI()
    g = _guardian(s)
    if args.from_memory:
        n = len(g.store.telemetry(g.user))
        source = "stored"
    else:
        start = date.fromisoformat(args.start) if args.start else date.today() - timedelta(days=args.days)
        n = 0
        for _, ev in learning_days(args.days, first_day=start):
            items = telemetry_only(ev)
            g.store.add_many(g.user, items)
            n += len(items)
        source = "simulated"
    try:
        p = g.learn()
    except ValueError as exc:
        ui.print(str(exc), "bold red")
        return 1
    ui.print(f"Learned {g.user}'s routine from {n:,} {source} readings:", "bold")
    ui.bullets(p.describe())
    return 0


def cmd_simulate(args, s: Settings) -> int:
    from silent_guardian.demo import play_day
    from silent_guardian.ui import UI

    ui = UI(fast=True)
    g = _guardian(s, ui)
    if g.profile is None:
        ui.print("No routine learned yet - run `python -m silent_guardian learn` first.", "bold red")
        return 1
    day = date.fromisoformat(args.date) if args.date else date.fromisoformat(g.profile.learned_to) + timedelta(days=1)
    if g.store.telemetry(g.user, since=datetime.combine(day, datetime.min.time()),
                         until=datetime.combine(day, datetime.max.time())):
        ui.print(f"{day} already has readings in memory; pass --date to pick a fresh day.", "bold red")
        return 1
    ui.section(f"Scenario '{args.scenario}' on {day}")
    play_day(g, ui, args.scenario, every_min=args.every, day=day)
    inc = g.open_incident()
    if inc:
        ui.print(f"\nOpen incident {inc.id}. Try:  python -m silent_guardian reply --from user --text {s.safe_word}")
        ui.print(f"Timeline key: python -m silent_guardian timeline {inc.id} {inc.timeline_key}", "dim")
    return 0


def cmd_reply(args, s: Settings) -> int:
    from silent_guardian.ui import UI

    ui = UI(fast=True)
    g = _guardian(s, ui)
    who = args.sender
    if who == "user":
        address = s.user_address
    else:
        match = [c for c in s.trusted_contacts if c.name.lower() == who.lower() or c.address == who]
        address = match[0].address if match else who
    st = g.handle_reply(address, args.text)
    if st.get("reply"):
        ui.print(f"Guardian replies: {st['reply']}", "cyan")
    for a in st.get("actions", []):
        ui.print(f">> {a}", "bold")
    return 0


def cmd_status(args, s: Settings) -> int:
    from silent_guardian.ui import UI

    ui = UI(fast=True)
    g = _guardian(s)
    if g.profile:
        ui.section(f"{g.user}'s learned routine")
        ui.bullets(g.profile.describe())
    else:
        ui.print("No routine learned yet.")
    rows = [[i.id, i.status.value, i.opened_at.strftime("%Y-%m-%d %H:%M"), f"{i.score:.0%}",
             i.last_location.get("label") or ""] for i in g.store.incidents(g.user)]
    ui.table("Incidents", ["ID", "Status", "Opened", "Score", "Last place"], rows)
    return 0


def cmd_timeline(args, s: Settings) -> int:
    from silent_guardian.response import timeline as tl

    data = tl.read_encrypted(s.timelines_dir, args.incident, args.key)
    out = s.maps_dir / f"{args.incident}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(tl.render_map_html(data), encoding="utf-8")
    print(f"Decrypted {len(data['points'])} points -> {out.resolve()}")
    return 0


def cmd_features(args, s: Settings) -> int:
    from silent_guardian.channels import registered_channels
    from silent_guardian.detectors import load_plugins, registered
    from silent_guardian.ui import UI

    load_plugins()
    ui = UI(fast=True)
    ui.table("Detectors", ["name", "type", "weight", "enabled", "description"], [
        [n, "explanation" if c.polarity < 0 else "risk", f"{c.weight:.2f}",
         "no" if n in s.disabled_detectors else "yes", c.description]
        for n, c in sorted(registered().items())
    ])
    ui.table("Alert channels", ["name", "enabled", "description"], [
        [n, "yes" if n in s.channels else "no", c.description]
        for n, c in sorted(registered_channels().items())
    ])
    return 0


def cmd_serve(args, s: Settings) -> int:
    from silent_guardian.server import serve

    serve(_guardian(s), host=args.host, port=args.port, tick_seconds=args.tick)
    return 0


def cmd_reset(args, s: Settings) -> int:
    if not args.yes:
        print(f"This deletes {s.data_dir.resolve()}. Re-run with --yes to confirm.")
        return 1
    shutil.rmtree(s.data_dir, ignore_errors=True)
    print("Memory wiped.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="silent_guardian", description="Silent Guardian safety agent")
    p.add_argument("--env", default=".env", help="path to .env file (default: .env)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("demo", help="run the judges' demo")
    d.add_argument("--fast", action="store_true", help="no pauses")
    d.add_argument("--live", action="store_true", help="also send through ALERT_CHANNELS (e.g. real WhatsApp)")
    d.set_defaults(fn=cmd_demo)

    l = sub.add_parser("learn", help="simulate history and learn the routine")
    l.add_argument("--days", type=int, default=14)
    l.add_argument("--start", help="first day (YYYY-MM-DD); default: N days ago")
    l.add_argument("--from-memory", action="store_true",
                   help="re-learn from real telemetry already stored (no simulation)")
    l.set_defaults(fn=cmd_learn)

    sm = sub.add_parser("simulate", help="play one scenario")
    sm.add_argument("scenario", choices=["normal", "market", "traffic", "danger", "phone_off"])
    sm.add_argument("--date", help="day to simulate (default: day after learning)")
    sm.add_argument("--every", type=int, default=15, help="print at least every N minutes when not SAFE")
    sm.set_defaults(fn=cmd_simulate)

    r = sub.add_parser("reply", help="simulate an inbound reply")
    r.add_argument("--from", dest="sender", default="user", help="'user', a contact name, or an address")
    r.add_argument("--text", required=True)
    r.set_defaults(fn=cmd_reply)

    sub.add_parser("status", help="show routine and incidents").set_defaults(fn=cmd_status)

    t = sub.add_parser("timeline", help="decrypt an incident timeline to an HTML map")
    t.add_argument("incident")
    t.add_argument("key")
    t.set_defaults(fn=cmd_timeline)

    sub.add_parser("features", help="list detectors and channels").set_defaults(fn=cmd_features)

    sv = sub.add_parser("serve", help="run the HTTP server")
    sv.add_argument("--host", default="0.0.0.0")
    sv.add_argument("--port", type=int, default=8080)
    sv.add_argument("--tick", type=int, default=60, help="heartbeat seconds")
    sv.set_defaults(fn=cmd_serve)

    rs = sub.add_parser("reset", help="delete local memory")
    rs.add_argument("--yes", action="store_true")
    rs.set_defaults(fn=cmd_reset)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    s = Settings.from_env(args.env)
    return args.fn(args, s)


if __name__ == "__main__":
    raise SystemExit(main())
