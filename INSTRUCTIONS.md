# Running Silent Guardian

This guide takes you from a fresh clone to (1) the demo, (2) real WhatsApp alerts and (3) a real phone feeding the agent.

- [1. Requirements](#1-requirements)
- [2. Install](#2-install)
- [3. Run the demo](#3-run-the-demo)
- [4. Run the tests](#4-run-the-tests)
- [5. Use the CLI](#5-use-the-cli)
- [6. Send real WhatsApp alerts (Twilio)](#6-send-real-whatsapp-alerts-twilio)
- [7. Run the server and receive replies](#7-run-the-server-and-receive-replies)
- [8. Connect a real phone](#8-connect-a-real-phone)
- [9. Optional: Claude-written alert summaries](#9-optional-claude-written-alert-summaries)
- [10. Configuration reference](#10-configuration-reference)
- [11. Troubleshooting](#11-troubleshooting)

---

## 1. Requirements

- Python **3.10 or newer** (tested on 3.14)
- `git`
- For real alerts: a free [Twilio](https://www.twilio.com/try-twilio) account
- For a real phone: the free [OwnTracks](https://owntracks.org/) app (iOS/Android) or [Traccar Client](https://www.traccar.org/client/), plus a way to expose your server publicly (e.g. [ngrok](https://ngrok.com/))

## 2. Install

```bash
git clone <this repo> Silent-Guardian
cd Silent-Guardian

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
# or, to get the `silent-guardian` command:
pip install -e ".[dev,claude]"
```

No `.env` is needed for the demo. For anything real:

```bash
cp .env.example .env               # then edit .env
```

## 3. Run the demo

```bash
python demo.py            # paced for presenting (about 2 minutes)
python demo.py --fast     # no pauses (about 2 seconds)
```

What you will see:

1. **Learn.** 14 simulated evenings (about 1,900 GPS readings) and the routine the agent learned from them.
2. **Day 15 rehearsals.** A normal evening, a long market stop and heavy traffic. None of them raise an alert, and each shows *why*.
3. **Danger day.** Off-route at speed, then held still, battery collapsing, phone switched off. You see WATCH, then ALERT, the WhatsApp messages to the three contacts, and the "phone went silent" update.
4. **Verify.** Three endings: the safe word cancels, Mum's YES escalates to police, and the duress word fakes a cancel while escalating.

At the end the demo prints a path like `.guardian/demo/maps/SG-XXXXXX.html`. Open it in a browser to see the normal route (blue) against the danger path (red).

To also send the demo's messages through your real channels (for example WhatsApp to your own phone), configure `.env` as in section 6 and run:

```bash
python demo.py --live
```

## 4. Run the tests

```bash
pytest -q
```

There are 29 tests covering learning, every scenario, all verification paths (safe word, duress, YES, SAFE, STATUS, strangers), timeline encryption, the HTTP server, plug-in detectors and channels (including the examples) and the no-LangGraph fallback. They take about 4 seconds.

## 5. Use the CLI

Everything is under `python -m silent_guardian` (or `silent-guardian` after `pip install -e .`). Memory lives in `.guardian/` (set `GUARDIAN_DATA_DIR` to change it).

```bash
# Simulate 14 days of history and learn the routine
python -m silent_guardian learn --start 2026-12-01

# Play a scenario on the next day: normal | market | traffic | danger | phone_off
python -m silent_guardian simulate danger

# Reply as the user or as a contact (name or address)
python -m silent_guardian reply --from Mum --text STATUS
python -m silent_guardian reply --from Mum --text YES
python -m silent_guardian reply --from user --text Mango       # safe word
python -m silent_guardian reply --from user --text Pawpaw      # duress word

# Inspect
python -m silent_guardian status                                # learned routine + incidents
python -m silent_guardian features                              # detectors and channels
python -m silent_guardian timeline SG-XXXXXX <key>              # decrypt a timeline to an HTML map

# Re-learn from real telemetry you have collected (no simulation)
python -m silent_guardian learn --from-memory

# Start over
python -m silent_guardian reset --yes
```

Each day can be simulated only once per memory. Use `--date 2026-12-16` for another day, or `reset --yes`.

## 6. Send real WhatsApp alerts (Twilio)

1. Create a Twilio account and open **Console → Messaging → Try it out → Send a WhatsApp message**.
2. On each phone that should receive alerts (yours, the test "Mum"...), send the sandbox join code (e.g. `join <two-words>`) to the sandbox number **+1 415 523 8886** on WhatsApp.
3. Fill `.env`:

   ```ini
   TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   TWILIO_AUTH_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   TWILIO_WHATSAPP_NUMBER=whatsapp:+14155238886

   USER_PHONE=whatsapp:+2348012345678         # the protected person
   TRUSTED_CONTACT_1=whatsapp:+2348011111111
   TRUSTED_CONTACT_1_NAME=Mum
   TRUSTED_CONTACT_2=whatsapp:+2348022222222
   TRUSTED_CONTACT_2_NAME=Brother

   ALERT_CHANNELS=console,whatsapp
   ```

4. Check it is picked up: `python -m silent_guardian features` should show `whatsapp | yes`.
5. Run `python demo.py --live`. The danger-day alert arrives on the contacts' WhatsApp.

Other channels:

- `sms`: set `TWILIO_SMS_NUMBER` (a Twilio phone number). This reaches phones with no data connection.
- `webhook`: set `WEBHOOK_URL`. Every message is POSTed as JSON `{to, name, role, message, text}`, which works with Slack incoming webhooks, n8n, Zapier or a control room.
- `outbox`: appends every message to `.guardian/outbox.jsonl`, which is useful as an audit trail.

If a channel is not configured it is skipped. If no channel succeeds, the message falls back to the console, so nothing is ever silently lost.

## 7. Run the server and receive replies

The server takes in phone telemetry and WhatsApp replies, and serves the encrypted timeline links.

```bash
python -m silent_guardian serve --port 8080
```

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness, plus whether a routine has been learned |
| POST | `/api/telemetry` | one reading (or a JSON list), in our format, OwnTracks or Traccar |
| POST | `/api/tick` | manual heartbeat (the server already ticks every 60 s) |
| POST | `/webhooks/twilio` | Twilio inbound WhatsApp/SMS webhook |
| GET | `/t/<incident>/<key>` | decrypts and shows the incident map (the link sent to family) |
| GET | `/api/incidents` | incident list (keys removed; needs `INGEST_TOKEN` if set) |

**Expose it and wire up Twilio replies:**

```bash
ngrok http 8080                                   # copy the https URL
# in .env:
PUBLIC_BASE_URL=https://<your-id>.ngrok-free.app
```

Then, in the Twilio console → WhatsApp sandbox settings → **"When a message comes in"**, set `https://<your-id>.ngrok-free.app/webhooks/twilio` (HTTP POST). Replies such as `YES`, `SAFE`, `STATUS`, the safe word or the duress word now reach the agent. Its answer goes back as a WhatsApp reply.

`PUBLIC_BASE_URL` must be exactly the URL Twilio calls, or signature validation will reject the request (`403`). For local experiments only, you can set `VALIDATE_TWILIO_SIGNATURE=false`.

**Try it without a phone:**

```bash
curl -X POST localhost:8080/api/telemetry -H 'Content-Type: application/json' \
  -d '{"lat": 4.8975, "lon": 7.19, "speed_kmh": 11, "battery": 70, "ts": "2026-12-15T17:05:00"}'

curl -X POST localhost:8080/webhooks/twilio \
  -d 'From=whatsapp:+2348000000000' -d 'Body=STATUS'      # with VALIDATE_TWILIO_SIGNATURE=false
```

## 8. Connect a real phone

The agent needs about **5 days** of history before it starts judging (`MIN_LEARNING_DAYS`), and 14 is best. Until then it replies `LEARNING`.

**OwnTracks (recommended):**

1. Install OwnTracks and open **Preferences → Connection**.
2. Mode: **HTTP**. URL: `https://<your-id>.ngrok-free.app/api/telemetry`.
3. If you set `INGEST_TOKEN=<secret>` in `.env`, put any username and `<secret>` as the password.
4. Set the monitoring mode to **Move** (frequent updates while moving).

**Traccar Client:** set the server URL to `https://<your-id>.ngrok-free.app/api/telemetry`. Readings with `lat`/`latitude`, `lon`/`longitude`, `speed` (knots), `batt`/`battery` and `timestamp` are understood.

**Your own app:** POST JSON like `{"lat": .., "lon": .., "speed_kmh": .., "battery": .., "ts": "ISO-8601", "label": "optional place name"}`, with `Authorization: Bearer <INGEST_TOKEN>`.

After a couple of weeks you can re-learn explicitly with `python -m silent_guardian learn --from-memory`. It also learns automatically on first use once enough days exist.

## 9. Optional: Claude-written alert summaries

```bash
pip install anthropic
ant auth login            # or: export ANTHROPIC_API_KEY=...
```

```ini
# .env
NARRATOR=claude
CLAUDE_MODEL=claude-opus-5-5
```

Each alert then starts with a short, calm summary written by Claude from the detector evidence. The call has a 20-second timeout and server-side model fallback enabled. On any error or refusal the alert is sent without the summary, so alerts are never delayed by the LLM. If you use Claude Code and it warns that its own `/login` is expiring, run `/login` there first.

## 10. Configuration reference

All settings are environment variables (or `.env`). See [`.env.example`](.env.example) for every key with comments. The most important ones:

| Variable | Default | Meaning |
|---|---|---|
| `USER_NAME`, `USER_PHONE` | `Amara`, sandbox number | Who is protected. Safe and duress words only count from `USER_PHONE` |
| `TRUSTED_CONTACT_n`, `TRUSTED_CONTACT_n_NAME` | 3 demo contacts | Up to 9 contacts |
| `AUTHORITY_CONTACT` | simulated police desk | Who gets the dossier on YES or duress |
| `SAFE_WORD`, `DURESS_WORD` | `Mango`, `Pawpaw` | Verification words |
| `COUNTRY` | `NG` | Emergency numbers in messages (NG, AE, GH, KE, ZA, GB, US) |
| `ALERT_CHANNELS` | `console` | `console,outbox,whatsapp,sms,webhook` |
| `ALERT_THRESHOLD` / `WATCH_THRESHOLD` | `0.80` / `0.40` | Decision thresholds |
| `ALERT_PERSISTENCE` / `INSTANT_ALERT_THRESHOLD` | `2` / `0.92` | How many confirming readings, unless the score is overwhelming |
| `DISABLED_DETECTORS` | empty | e.g. `speed_anomaly,battery` |
| `GUARDIAN_PLUGINS` | empty | Extra modules to import (your detectors and channels) |
| `PUBLIC_BASE_URL` | `http://localhost:8080` | Used in timeline links and for Twilio signature checks |
| `INGEST_TOKEN` | empty | Protects `/api/telemetry`, `/api/tick`, `/api/incidents` |
| `NARRATOR` | `template` | `template` or `claude` |

## 11. Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: silent_guardian` | Run from the repo root, or `pip install -e .` |
| `ModuleNotFoundError: langgraph` | `pip install -r requirements.txt`. The guardian still runs with its built-in graph runner, and the demo says which engine it used |
| `features` shows `whatsapp: no` | `whatsapp` missing from `ALERT_CHANNELS`, or the Twilio SID/token are not set |
| WhatsApp message not delivered | The recipient must have joined the Twilio sandbox (`join <code>`), and numbers must be `whatsapp:+<country code><number>` |
| Twilio webhook returns 403 | `PUBLIC_BASE_URL` doesn't match the URL Twilio calls exactly (scheme, host, no trailing slash) |
| Telemetry API returns `LEARNING` | Fewer than `MIN_LEARNING_DAYS` days of history so far. Keep feeding data, or `learn` with simulation |
| `simulate` says the day already has readings | Use `--date YYYY-MM-DD` or `reset --yes` |
| Emoji look broken on Windows | Use Windows Terminal (UTF-8), or `set PYTHONUTF8=1` |
