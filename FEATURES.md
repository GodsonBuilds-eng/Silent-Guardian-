# Silent Guardian: Features & Contributor Guide

This is the map for collaborators: what exists, where it lives, and **exactly how to add a new feature** without touching the agent core.

Silent Guardian is built around **plug-in points**. Most features are a single new file:

| You want to... | Plug-in point | Base class / hook | Example in repo |
|---|---|---|---|
| Spot a new kind of danger | **Detector** (risk) | `silent_guardian.detectors.Detector` | `detectors/route.py`, `examples/plugins/unsafe_zones.py` |
| Recognise a new innocent reason | **Detector** (explanation, `polarity = -1`) | same | `detectors/explanations.py` |
| Reach people a new way | **Channel** | `silent_guardian.channels.Channel` | `channels/builtin.py`, `examples/plugins/telegram_channel.py` |
| Change what messages say | **Narrator** | `reasoning.narrator.TemplateNarrator` | `ClaudeNarrator` |
| Accept data from a new phone app | **Telemetry parser** | `server.parse_telemetry` | OwnTracks, Traccar |
| Understand new replies | **Intents** | `response/verification.py` | YES / SAFE / STATUS / safe word / duress |
| Simulate a new city or scenario | **World / scenario** | `simulation/routes.py`, `simulation/simulator.py` | `OYIGBO`, `danger` |
| Add a new step to the agent loop | **Graph node** | `agent/graph.py` + `agent/guardian.py` | `node_update` |

Contents:
[Feature inventory](#feature-inventory) ·
[Architecture in 60 seconds](#architecture-in-60-seconds) ·
[Add a detector](#1-add-a-detector) ·
[Add an explanation](#2-add-an-innocent-explanation) ·
[Add a channel](#3-add-an-alert-channel) ·
[Add a telemetry source](#4-add-a-telemetry-source) ·
[Add a reply intent](#5-add-a-reply-intent) ·
[Change messages](#6-change-messages--add-a-language) ·
[Add a simulated world or scenario](#7-add-a-simulated-world-or-scenario) ·
[Add a graph node](#8-add-a-step-to-the-agent-graph) ·
[Learn something new](#9-learn-something-new-about-normal-life) ·
[Tuning weights](#tuning-weights-and-thresholds) ·
[Testing](#testing-your-feature) ·
[PR checklist](#pull-request-checklist) ·
[Ideas backlog](#ideas-backlog)

---

## Feature inventory

### Memory & learning (`silent_guardian/memory/`)
| Feature | Where | Notes |
|---|---|---|
| Long-term memory (telemetry, profile, incidents, decisions, kv) | `store.py` | SQLite, thread-safe, local only |
| Stay detection (stationary ≥ 3 min within 80 m) | `profile.find_stays` | |
| Origin and home inference | `profile.learn_profile` | First and last stay of each day, named by the most common place label |
| Habitual places (seen on 2+ days, median ≥ 8 min) | `profile.learn_profile` | e.g. Oyigbo Market |
| Route corridor and auto width (leave-one-day-out deviation) | `profile.learn_profile` | 150–600 m |
| Departure and arrival mean/std, commute length | `LifeProfile` | |
| Normal speeds (p50, p95, max), normal road-stop length | `LifeProfile` | |
| Normal battery drain (%/h) | `LifeProfile` | |
| Incident days excluded from learning | `SilentGuardian.learn` | An abduction is never learned as "normal" |
| Auto-learn once `MIN_LEARNING_DAYS` exist | `node_observe` | |

### Detection (`silent_guardian/detectors/`)
| Name | Kind | Weight | Fires when |
|---|---|---|---|
| `off_route` | risk | 0.60 | outside the corridor, not at a known place, in the commute window |
| `prolonged_stop` | risk | 0.50 | still more than 1.5× the normal road stop (full at 15 min), or much longer than usual at a habitual place |
| `battery` | risk | 0.35 | drain above mean + 3σ, or < 20% while still away from home |
| `late_arrival` | risk | 0.40 | past arrival mean + max(15 min, 2σ) and not home |
| `signal_loss` | risk | 0.50 | no reading for > 8 min mid-commute (heartbeat-driven) |
| `speed_anomaly` | risk | 0.25 | faster than max(25, 1.25 × max ever) km/h |
| `at_home` | explanation | 0.95 | phone is at home |
| `known_place` | explanation | 0.70 | stopped at a habitual place for a normal time (also "Still at Farm") |
| `traffic` | explanation | 0.60 | crawling at < 55% of normal speed on the usual road |

### Reasoning (`silent_guardian/reasoning/`)
- Noisy-OR risk with max-explanation damping (`scorer.combine`)
- SAFE / WATCH / ALERT thresholds, ALERT persistence, instant-alert override (`SilentGuardian.node_decide`)
- "Ruled out" list built from explanations that did not apply
- Template narrator (alert, update, cancelled, resolved, escalated, authority dossier, duress, status)
- Optional Claude narrator (`NARRATOR=claude`) with timeout, server-side fallback and silent template fallback

### Response (`silent_guardian/response/`, `agent/guardian.py`)
- Incidents: OPEN → CANCELLED / ESCALATED / DURESS / RESOLVED, with an event log
- Live updates: moved > 300 m (throttled to `UPDATE_INTERVAL_MIN`), phone went silent (once), phone at home (once)
- Safe word (user only), duress word (user only, also a panic button with no open incident)
- Contact intents: YES (English, Yoruba, Igbo, Pidgin variants) / SAFE / STATUS; strangers are ignored
- Authority dossier on YES or duress, plus emergency numbers per country (`config.EMERGENCY_NUMBERS`)
- Per-incident encrypted timeline (Fernet) and a Leaflet map page (`timeline.py`)

### Delivery (`silent_guardian/channels/`)
`console`, `outbox` (JSONL audit), `whatsapp` (Twilio), `sms` (Twilio), `webhook` (JSON POST). The dispatcher falls back to the console when nothing else works.

### Interfaces
- CLI: `demo`, `learn`, `simulate`, `reply`, `status`, `timeline`, `features`, `serve`, `reset` (`cli.py`)
- HTTP server: telemetry (own / OwnTracks / Traccar), Twilio webhook with signature validation, timeline pages, incidents API, background heartbeat (`server.py`)
- Simulator: 5 scenarios, minute-by-minute, deterministic seeds (`simulation/`)

---

## Architecture in 60 seconds

```
event ──► LangGraph:  observe ─► detect ─► decide ─┬─► alert    (open incident, notify)
                                                   ├─► update   (incident already open)
                                                   └─► monitor  (SAFE / WATCH)
reply ──► LangGraph:  verify                       (safe word, duress, YES, SAFE, STATUS)
```

- `SilentGuardian` (`agent/guardian.py`) owns everything: `store`, `detectors`, `dispatcher`, `narrator`, `graph`.
- There are three ways in: `ingest(telemetry)`, `tick(now)` and `handle_reply(sender, text)`. Each returns the final graph state: `assessment`, `decision`, `incident_id`, `actions` (a human-readable trace) and `reply`.
- Detectors receive one `DetectorContext` holding `now`, `profile`, `settings`, `current` (None on ticks), `recent` (the last 90 min) and `incident`. It also has cached helpers: `latest`, `place`, `at_home`, `off_corridor_m`, `stationary_minutes`, `departed_today`, `minutes_since_last_reading` and `readings_since(min)`.
- **Never** call channels or the store from a detector. Detectors only *observe and report*. The graph nodes act.

---

## 1. Add a detector

Create a module, for example `silent_guardian/detectors/curfew.py`:

```python
from silent_guardian.detectors.base import Detector, DetectorContext, ramp, register


@register
class NightOutDetector(Detector):
    name = "night_out"                      # unique, snake_case; used in DISABLED_DETECTORS
    description = "Away from home very late at night."
    weight = 0.30                           # how much this kind of evidence matters (0..1)
    runs_on_tick = True                     # also evaluate on heartbeats (no new reading)

    def evaluate(self, ctx: DetectorContext):
        if ctx.at_home or ctx.latest is None:
            return None                     # None = "nothing to say"
        hour = ctx.now.hour
        if not (hour >= 23 or hour < 4):
            return None
        late = (hour - 23) if hour >= 23 else hour + 1
        return self.signal(
            ramp(late, 0, 3),               # score 0..1: your confidence
            f"Away from home at {ctx.now:%I:%M %p}",   # the line families read
            hour=hour,                      # evidence: free-form, stored for debugging
        )
```

Then make it load:

- **Built-in:** add the module to the import line in `silent_guardian/detectors/__init__.py`.
- **External / experimental:** keep it anywhere importable and set `GUARDIAN_PLUGINS=my_package.curfew`.

Check it is registered with `python -m silent_guardian features`.

Rules of thumb:
- **Write the `reason` for a frightened parent.** Make it short and concrete, with numbers and the normal value for comparison ("draining 43 %/h (normal 4 %/h)").
- Compare against the **profile**, not hard-coded constants, wherever you can. If you need a new learned value, see [section 9](#9-learn-something-new-about-normal-life).
- Return `None` quickly when the detector doesn't apply. It runs on every reading.
- Use `ramp(value, start, full)` to get a smooth score rather than a 0/1 cliff.
- Detectors must be **pure**. Exceptions are caught and logged, but don't rely on that.

## 2. Add an innocent explanation

Same contract, with `polarity = -1`. When it fires, it *lowers* the score: `abnormal = risk × (1 - weight × score)`. When it doesn't apply, return a zero-score signal with `ruled_out` set. That line goes into the alert's "Ruled out" section, which is what makes an alert believable.

```python
@register
class ChurchExplanation(Detector):
    name = "church"
    description = "Sunday service."
    weight = 0.6
    polarity = -1
    runs_on_tick = True

    def evaluate(self, ctx):
        if ctx.now.weekday() == 6 and ctx.place and "church" in ctx.place.name.lower():
            return self.signal(0.9, f"At {ctx.place.name} on a Sunday")
        return self.signal(0.0, "", ruled_out="Not church: not a Sunday service location")
```

Be conservative: a too-generous explanation **hides real emergencies**. Every explanation needs a test proving the danger scenario still alerts.

## 3. Add an alert channel

```python
from silent_guardian.channels import Channel, ChannelUnavailable, register_channel
from silent_guardian.models import Contact, Delivery


@register_channel
class PushChannel(Channel):
    name = "push"
    description = "Push notification via my provider."

    def __init__(self, settings):
        super().__init__(settings)
        if not os.environ.get("PUSH_KEY"):
            raise ChannelUnavailable("PUSH_KEY not set")   # skipped cleanly, not a crash

    def accepts(self, contact: Contact) -> bool:
        return contact.address.startswith("push:")         # which addresses it can reach

    def send(self, contact: Contact, message: str) -> Delivery:
        try:
            ...                                            # call the provider
            return Delivery(self.name, contact.masked, True, "id-123")
        except Exception as exc:
            return Delivery(self.name, contact.masked, False, str(exc))   # never raise
```

Enable it with `ALERT_CHANNELS=console,push` (plus `GUARDIAN_PLUGINS` if it lives outside the package). Contacts are addressed by prefix: `whatsapp:+234…`, `telegram:<chat id>`, `push:<device>`. See `examples/plugins/telegram_channel.py` for a complete working example.

Rules: `send` must **never raise**, must use `contact.masked` in logs, and should stay under about 1,600 characters per message (the WhatsApp limit).

## 4. Add a telemetry source

`server.parse_telemetry(body: dict) -> Telemetry` normalises incoming JSON. To support a new app, detect its shape and map its fields, converting units: speed to **km/h**, battery to **0–100**, time to **local naive `datetime`**. Then add a case to `test_parse_owntracks_and_traccar`. Fields:

| Field | Type | Meaning |
|---|---|---|
| `ts` | datetime | when the reading was taken (not when it arrived) |
| `lat`, `lon` | float | WGS-84 |
| `speed_kmh` | float | 0 if unknown |
| `battery` | float | 0–100 |
| `accuracy_m` | float | GPS accuracy |
| `label` | str \| None | reverse-geocoded place name, if the source provides one |
| `source` | str | `owntracks`, `traccar`, `api`, `sim`... |

Other non-HTTP sources (MQTT, a BLE tag, a smartwatch) just need to call `guardian.ingest(Telemetry(...))`.

## 5. Add a reply intent

Edit `response/verification.py`:

1. Add a member to `Intent`.
2. Teach `classify()` to recognise it. Respect **who** is speaking: only `sender.is_user` may use the safe or duress word, and only known contacts may escalate.
3. Handle it in `SilentGuardian.node_verify` (`agent/guardian.py`): change `inc.status`, call `inc.log(...)`, send messages through `self.dispatcher`, and set `reply`.
4. Add tests in `tests/test_verification.py`, including a test that **a stranger cannot trigger it**.

Adding words in another language to an existing intent only needs `YES_WORDS` / `SAFE_WORDS` / `STATUS_WORDS`. Words are normalised: lower-case, punctuation stripped.

## 6. Change messages / add a language

All user-facing text lives in `reasoning/narrator.py`. To localise, subclass `TemplateNarrator`, override the methods you need (`alert`, `update`, `cancelled`, `duress_contacts`...), and return it from `build_narrator()` when, for example, `settings.narrator == "pidgin"`.

Message rules:
- The **safe word must never appear** in any message to contacts. There is a test for this.
- The duress acknowledgement (`fake_cancel_ack`) must look exactly like an ordinary cancel.
- Keep the incident reference (`SG-XXXXXX`) in every message so replies can be traced.

To add a country's emergency numbers, extend `EMERGENCY_NUMBERS` in `config.py`. Please cite an official source in the PR.

## 7. Add a simulated world or scenario

**A new city:** in `simulation/routes.py`, define a `World` with `origin`, `home`, a `route` of labelled `Waypoint`s, a `habitual_stop` (and its distance along the route), a `danger_path`, and `diverge_at_m`. Register it in `WORLDS`. `simulate_day(..., world=MY_WORLD)` and `learning_days(..., world=MY_WORLD)` take it as a parameter.

**A new scenario:** add the name to `SCENARIOS` and a branch in `simulate_day`. Use the `_Phone` helpers:

```python
ph.travel(line, labels, kmh_mean, kmh_sd, start_m, end_m, drain=0.07, junction_stops=1)
ph.stay(minutes, label, drain=0.03)
ph.silent = True        # from now on only heartbeat ticks are emitted
```

Then add the expected outcome to `tests/test_scenarios.py`. Every scenario should assert either "alerts" or "does not alert". Good candidates: a *slow abduction* (on foot, off-route), *phone thrown out of the car* (fast, then stationary on a roadside), a *detour to a friend's* (unknown place, normal battery, back on route).

## 8. Add a step to the agent graph

1. Write a node method on `SilentGuardian` (`agent/guardian.py`): `def node_x(self, st: GuardianState) -> dict`. Return **only** the keys you change, and append to `actions` (`[*st.get("actions", []), "what I did"]`).
2. Add any new state keys to `GuardianState` in `agent/graph.py`.
3. Wire it in `build_graph()`: `g.add_node("x", agent.node_x)` plus its edges. LangGraph and the `MiniGraph` fallback are built by the same function, so wiring it once covers both.
4. `test_minigraph_matches_langgraph` must still pass.

Example idea: a `check_in` node after `decide` on WATCH, which sends the *user* a discreet "Reply 1 if OK" (see the backlog).

## 9. Learn something new about normal life

1. Add a field to `LifeProfile` (`memory/profile.py`). Give it a default so old stored profiles still load.
2. Compute it in `learn_profile()` from the per-day `commutes`, `stays` and `readings`.
3. Add a line to `LifeProfile.describe()`, so the demo shows judges what was learned.
4. Use it from your detector through `ctx.profile`.
5. Test it in `tests/test_learning.py`.

## Tuning weights and thresholds

- A detector's maximum contribution is its `weight`. Noisy-OR means two 0.5 signals give 0.75, and three give 0.875.
- ALERT is at 0.80 by default. **No single risk detector should be able to alert on its own** (all weights are below 0.8). That is intentional: real danger shows up as several independent clues.
- After changing a weight, run `python demo.py --fast` and `pytest -q`. The scenario tests are the regression suite for false positives (normal, market, traffic) and false negatives (danger).
- Operators can tune without code: `ALERT_THRESHOLD`, `WATCH_THRESHOLD`, `ALERT_PERSISTENCE`, `INSTANT_ALERT_THRESHOLD`, `DISABLED_DETECTORS`.

## Testing your feature

```bash
pytest -q                              # everything (~4 s)
pytest tests/test_scenarios.py -q      # false-positive / false-negative regression
python demo.py --fast                  # eyeball the story still reads well
```

Useful fixtures (`tests/conftest.py`):
- `make_guardian(**settings_overrides)` returns a guardian with 14 learned days in memory and every message captured in `g.sent` as `(Contact, text)`.
- `play(g, "danger")` streams a simulated day and returns all graph states.

```python
def test_my_detector_fires_on_danger(make_guardian):
    g = make_guardian()
    play(g, "danger")
    assert any("my reason" in r for r in g.open_incident().reasons)

def test_my_detector_quiet_on_normal(make_guardian):
    g = make_guardian()
    play(g, "normal")
    assert g.open_incident() is None
```

## Pull request checklist

- [ ] One feature per PR; new files where possible rather than edits to the core
- [ ] Tests: it fires when it should **and** stays quiet on `normal`, `market` and `traffic`
- [ ] `pytest -q` passes and `python demo.py --fast` still tells the story
- [ ] Reasons and messages are plain language, with numbers and the normal value for comparison
- [ ] No secrets, real phone numbers or personal location data in code, tests or fixtures
- [ ] Phone numbers in logs use `contact.masked`
- [ ] New settings are added to `config.py`, `.env.example` and INSTRUCTIONS.md's reference table
- [ ] This file's [feature inventory](#feature-inventory) is updated

## Ideas backlog

Pick one and open a PR. Effort: **S** < 1 day, **M** 1–3 days, **L** > 3 days.

| Idea | Plug-in point | Effort |
|---|---|---|
| Silent check-in at WATCH: send the user a discreet "Reply 1 if OK", and treat no answer as extra evidence | graph node + intent | M |
| Weekday/weekend and per-day-of-week routines | learning | M |
| Morning commute and multiple routines per day | learning | L |
| Community danger zones from a shared list (`examples/plugins/unsafe_zones.py` is the start) | detector | S |
| Fall / sudden-stop detection from accelerometer data | telemetry + detector | M |
| "Phone thrown away" pattern: high speed, then still on a roadside, battery normal | detector + scenario | S |
| Voice-call escalation (Twilio Programmable Voice reads the alert aloud) | channel | S |
| USSD / SMS-only mode for feature phones | telemetry + channel | L |
| Hausa, Yoruba and Igbo message templates | narrator | S |
| Lagos, Abuja and Dubai simulated worlds | simulation | S |
| Contact acknowledgement tracking: re-alert whoever hasn't read the alert in 5 min | graph node | M |
| End-to-end-encrypted timeline viewer (key in the URL fragment, decrypted in the browser) | timeline | M |
| Android companion app sending telemetry plus a hidden duress gesture | telemetry | L |
| Dashboard for trusted contacts (live map, incident history) | server | M |
| Pattern learning with a small model (e.g. isolation forest over daily features) as an extra detector | detector | M |
