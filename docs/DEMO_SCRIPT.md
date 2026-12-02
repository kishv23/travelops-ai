# 10-minute demo script

Open http://localhost:3000 full-screen in dark mode. Keep a second tab on http://localhost:8000/docs in case someone asks for the API.

## 0:00 — The hook (Command Center)
> "This is a travel company's operations floor, live. Every arc is a flight in the next few hours; the moving dots are aircraft in the air right now."

Point at the greeting sentence: it summarises the whole network in one line. Then the KPI row: **revenue protected**, **revenue at risk**, **ops hours saved**.

> "Everything here is real data flowing through the platform — not a mock-up."

## 1:00 — Something goes wrong (live drill)
Click **Run a sandstorm drill**. Within a second:
* critical toasts appear, pulsing red markers land on Dubai on the map,
* the live activity feed shows *"EK… cancellation — triaged CRITICAL/REBOOK by TravelOps-LM"* and *"Copilot drafted N rebookings"*.

> "Our own model triaged three disruptions and the copilot already found an alternative for every affected traveler. Nobody typed anything."

## 2:30 — The human decides (Disruptions)
Open **Disruptions** → click the critical card. Walk the drawer top to bottom: AI triage with the model badge and confidence → impact (travelers, revenue, connections, corporate accounts) → rebooking proposals, each with a score and a plain-English rationale.

Click **Approve all**. Confetti, "N travelers rebooked", and **Revenue protected** goes up on the Command Center.

Then **Draft with AI** → **Notify** — show the personalised message each traveler received.

> "AI does the work; a human makes the irreversible call; everything lands in the audit trail."

## 4:30 — Talk to it (Copilot)
Click **Copilot** and use the suggestion cards:
1. *Find business class flights from Mumbai to Dubai next week* → ranked cards with match score and the reasons behind it.
2. *What is the cancellation penalty for Air India?* → grounded answer with numbered facts and sources.
3. *My flight AI915 got cancelled, rebook me* → inline approval card. Approve it.

Point at **How I answered** on the right: what the model understood, the grounding guard, the agent path, the facts it used.

## 6:30 — The AI engineer (Forge)
Open **Forge**, pick *Run the full AI lifecycle and tell me what to improve*. While it runs, narrate the live step timeline and the console: audit data → re-index → graph sync → evals → retrain ranker → LM eval → drift → latency → report → proposals.

Open **Results**: metrics tiles and a proposal such as *Promote candidate ranker to production* with evidence. Click **Apply** → the model registry shows the new production version.

> "Most companies retrain once a quarter if they remember. Forge does it on a button press — or every night — and asks before shipping."

### 7:30 — Talk to it (Forge Voice) — the moment people remember
Click the orb on the Forge page (or press **V**) and say: *"Run the full lifecycle."* Then stop talking and let Forge narrate. When it says it has recommendations: *"What do you recommend?"* → *"Apply the first one."* → it reads it back → *"Yes."* Finish with *"Any disruptions?"*.

> "Same agent, no screen required — and it still asks before it changes anything."

Tip: use Chrome or Edge, allow the microphone once, and turn on **Hands-free replies** so you never touch the keyboard.

## 8:00 — We own the model (TravelOps-LM)
Open **TravelOps-LM**: architecture, the training curve, held-out evaluation (≈96 % exact match, 100 % valid JSON, ~60 ms p50 on a CPU). Use the **Playground → Triage** preset to show structured output live.

> "No per-call API bill, traveler data never leaves the building, and we can fine-tune it privately per customer."

## 9:00 — It's a business (Settings & Audit)
**Settings → Plan & usage** (plans, limits, usage chart) → **API keys** (create one; it's shown once) → **Audit trail** (every action from the demo, exportable to CSV).

## Close
> "Detect, decide, communicate, improve — with a human in control. That's TravelOps AI."

### If something misbehaves
* Nothing on the map? The schedule seeds flights for the next few days; restart the backend container and it re-seeds if bookings are missing.
* No LLM key? Free-form drafts use the built-in template writer; everything else runs on TravelOps-LM.
* Reset the demo: `docker compose down -v && docker compose up -d --build`.
