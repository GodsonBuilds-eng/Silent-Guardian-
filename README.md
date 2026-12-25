# Silent Guardian

> From Nigeria to Dubai: safety should not depend on being able to scream.

Silent Guardian is an **agentic AI with long-term memory**. It learns your normal life, notices when you go missing, and gets you help, even when you can't ask for it.

Most safety apps fail because they assume the victim is free to press SOS. **Silent Guardian assumes the victim is NOT free.** It never waits for a button press. It watches quietly, compares today with everything it has learned about you, and acts on its own when the evidence says something is wrong.

```bash
pip install -r requirements.txt
python demo.py            # the 2-minute demo: Learn -> Normal days -> Danger day -> Verify
```

Full setup (WhatsApp, a real phone, the server): **[INSTRUCTIONS.md](INSTRUCTIONS.md)**.
Adding a feature: **[FEATURES.md](FEATURES.md)**.

---

## The story

Amara works on a farm outside Oyigbo, Rivers State. Every evening Amara leaves around 5pm, goes along Oyigbo Road (sometimes stopping at Oyigbo Market) and gets home around 6pm.

| Day | What happens | What Silent Guardian does |
|---|---|---|
| 1–14 | Ordinary evenings | **Learns** the route, the timing, the market stops, normal speeds, normal battery drain |
| 15 (normal) | Ordinary evening | SAFE. Nothing is sent |
| 15 (market) | 22 minutes at the market | SAFE: *"At Oyigbo Market, a regular stop (seen 4 of 14 days)"* |
| 15 (traffic) | An hour-long crawl, late home | SAFE: *"Crawling at ~5 km/h on the usual road, looks like traffic"* |
| **15 (danger)** | 5:15pm taken off-route at 45 km/h · 5:35pm held still near Eleme Junction · battery collapsing · phone switched off | **WATCH** at ~5:20pm, **ALERT** at ~5:54pm, before Amara would even count as late. WhatsApp goes to Mum, Brother and Friend with the evidence, what was ruled out, the last location and an encrypted timeline link. When the phone goes dark, they get an update |

Then it **verifies**:

- Amara sends the **safe word** (`Mango`): the alert is cancelled and the family is told Amara is safe.
- Mum replies **YES**: the police get a dossier (evidence, last location, timeline), and the other contacts get the emergency numbers.
- Amara is forced to "cancel" and sends the **duress word** (`Pawpaw`): whoever is holding the phone sees *"Okay. Alert cancelled."* Behind the scenes, the family is told not to call Amara and the police are alerted.

## How it works

```mermaid
flowchart LR
    P[Phone GPS / battery<br/>OwnTracks, Traccar, simulator] -->|telemetry| O
    T[Heartbeat every minute] -->|tick| O
    subgraph Agent [LangGraph agent]
      O[Observe<br/>store + recall] --> D[Detect<br/>plug-in detectors]
      D --> C[Decide<br/>score + persistence]
      C -->|ALERT| A[Act<br/>open incident, notify]
      C -->|incident open| U[Update<br/>live location, phone silent]
      C -->|SAFE / WATCH| M[Monitor]
      V[Verify<br/>safe word / duress / YES / SAFE]
    end
    W[WhatsApp replies<br/>Twilio webhook] -->|reply| V
    O <--> MEM[(Long-term memory<br/>SQLite: history, profile,<br/>incidents, decisions)]
    A --> CH[Channels<br/>WhatsApp · SMS · webhook · console]
    V --> CH
    A --> TL[Encrypted timeline<br/>+ map page]
```

1. **Learn.** From 14 days of readings, the agent builds a *LifeProfile*. It finds where the day starts (Farm) and ends (Home), groups stationary readings into stays, and clusters stays across days into habitual places (the market). It learns a route corridor and its width, departure and arrival times with their spread, how long ordinary road stops last, normal speeds and normal battery drain. Days on which an incident happened are never learned as normal.
2. **Detect.** Each reading (and each heartbeat, so silence is noticed too) goes through a set of plug-in detectors:

   | Risk detectors | Innocent explanations |
   |---|---|
   | `off_route`: outside the learned corridor | `at_home`: the phone is at home |
   | `prolonged_stop`: still far longer than normal road stops, or longer than usual at a known place | `known_place`: stopped at a habitual place, for a normal length of time |
   | `battery`: abnormal drain, or low battery while not moving | `traffic`: crawling well below normal speed on the usual road |
   | `late_arrival`: past the usual arrival time and not home | |
   | `signal_loss`: the phone stopped reporting mid-commute | |
   | `speed_anomaly`: faster than ever seen on this route (a vehicle?) | |

3. **Decide.** Signals are combined with a **noisy-OR**, so independent weak clues add up, and the result is then damped by the strongest innocent explanation:

   ```
   risk      = 1 - Π (1 - weightᵢ · scoreᵢ)      over risk detectors
   abnormal  = risk × (1 - max(weightⱼ · scoreⱼ)) over explanations
   ```

   At 40% or above the decision is WATCH, and at 80% or above it is ALERT. ALERT must hold for 2 consecutive readings, unless the score is 92% or higher, which alerts immediately. This keeps one noisy GPS fix from waking the family. When an explanation doesn't apply, it says what it **ruled out** (*"Not traffic: off the usual road"*), and that goes into the alert.
4. **Act.** The agent opens an incident, encrypts the timeline with a fresh per-incident key, and sends a WhatsApp alert to every trusted contact. While the incident is open, it sends live updates when the phone moves more than 300 m, goes silent, or turns up at home.
5. **Verify.** Replies are matched to the sender. Only the user's own number can use the safe word or the duress word, and only trusted contacts can escalate. Strangers can do neither.

### Example alert (as delivered)

```
🚨 SILENT GUARDIAN ALERT 🚨

Amara did not arrive home.

Last location: Eleme Junction (https://maps.google.com/?q=4.82339,7.05694) at 05:54 PM

Abnormal: 82% vs Amara's normal life

Why:
- Off-route near Eleme Junction: 10.6 km from the usual Farm -> Oyigbo Road -> Home (10.7 km from Home)
- Battery: battery draining 42 %/h (normal 4 %/h)
- Stopped 12 mins, no movement (normal road stops last <= 5 min)

Ruled out:
- Not a usual stop: nowhere near Oyigbo Market
- Not traffic: off the usual road

Encrypted timeline: https://<your-server>/t/SG-4E9449/<per-incident key>

Reply YES to alert police. Reply SAFE if you have reached Amara. Reply STATUS for the latest location.
```

With `NARRATOR=claude`, Claude (`claude-opus-5-5`) adds a 2–3 sentence plain-language summary at the top of the alert. If the API is slow, unavailable or declines, the alert goes out without the summary. **An LLM call can never block or delay an alert.**

## Safety and privacy by design

- **Local-first memory.** History, the profile and incidents live in a local SQLite file. Nothing leaves the device until there is an alert.
- **Encrypted timelines.** Each incident timeline is encrypted with its own random Fernet key (AES-128 + HMAC). That key exists *only* in the link sent to the family. Someone who gets the server's disk gets ciphertext. Timeline pages send `no-store`, `noindex` and `no-referrer`.
- **The safe word is never broadcast.** Alerts tell contacts to reply YES / SAFE / STATUS, never the user's safe word. The safe word only counts when it comes from the user's own number, and words are compared in constant time.
- **Duress code.** The duress word gives a coerced person a way to call for help that looks like compliance. It also works as a silent panic button when there is no alert open.
- **Fail loud, never silent.** If every configured channel fails, messages fall back to the console and outbox. A crashing plug-in detector is logged and skipped, and the guardian keeps running.
- **Signed webhooks.** Inbound Twilio requests are checked against `X-Twilio-Signature`. The telemetry API can require a bearer/basic token.
- **Masked numbers** in every log and console line (`whatsapp:+234******0001`).

## Project layout

```
silent_guardian/
├── agent/          guardian.py (the agent + graph nodes), graph.py (LangGraph wiring + fallback runner)
├── memory/         store.py (SQLite long-term memory), profile.py (learning normal life)
├── detectors/      base.py (plug-in contract) + route, stops, battery, timing, explanations
├── reasoning/      scorer.py (noisy-OR decision), narrator.py (template + Claude messages)
├── channels/       base.py (plug-in contract + dispatcher), builtin.py (console, outbox, WhatsApp, SMS, webhook)
├── response/       verification.py (who said what), timeline.py (encryption + map page)
├── simulation/     routes.py (Oyigbo demo world), simulator.py (minute-by-minute phone)
├── server.py       HTTP: phone telemetry in, Twilio replies in, timeline links out
├── cli.py          python -m silent_guardian <command>
├── demo.py         the judges' demo
└── ui.py           terminal presentation
tests/              29 tests: learning, scenarios, verification, encryption, server, plug-ins
```

## Tech

- **Python 3.10+** and **LangGraph**: the Observe → Detect → Decide → Act / Verify state machine. A built-in runner executes the same graph if LangGraph isn't installed.
- **SQLite long-term memory** and a custom routine learner. No training data needed, and it learns from your own 14 days.
- **Twilio WhatsApp and SMS API** for alerts and inbound replies (with signature validation).
- **cryptography (Fernet)** for per-incident encrypted timelines, plus a **Leaflet / OpenStreetMap** map page.
- **OwnTracks / Traccar** compatible telemetry endpoint, so a real phone can feed it today.
- **Claude API** (optional) for human-friendly alert summaries, with automatic fallback.
- **rich** for the demo terminal UI.

## Limitations (honest list)

- The demo data is **simulated** and the coordinates are approximate. Real-world accuracy depends on the phone's GPS and reporting interval.
- One routine per user (the evening commute). Weekday and weekend patterns are on the roadmap in [FEATURES.md](FEATURES.md#ideas-backlog).
- A phone that dies quietly on the usual road, with no other evidence, reaches WATCH, not ALERT. This deliberately avoids false alarms. A "silent check-in at WATCH" feature is on the backlog.
- Silent Guardian helps people respond faster. It does not replace emergency services.

## Category

Dubai Create AI Agents Championship: **Best Societal AI Agent**

## Team

Built for the submission deadline of 4 January 2027. Contributions welcome: start with [FEATURES.md](FEATURES.md).
