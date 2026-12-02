# Why TravelOps AI

## The one-line pitch
TravelOps AI is the AI operations layer for travel companies: it understands every traveler request with a model you own, fixes disruptions before travelers notice, and keeps its own AI stack healthy with an autonomous AI engineer — with a human approving every irreversible step.

## Who buys it
TMCs and corporate-travel desks, OTAs, airline and hotel operations teams, and travel-tech platforms that run a booking or mid-office stack and want AI that is accurate, auditable and affordable at scale.

## The problems we solve

| Today | With TravelOps AI |
|---|---|
| A flight is cancelled; agents spend ~20–30 minutes per traveler finding alternatives, re-pricing and writing e-mails. | The copilot triages the event, finds the best alternative for **every** affected booking and drafts the message in seconds. The operator approves in one click — or approves the whole flight at once. |
| Chatbots built on a general LLM invent fare rules and fees. | Policy answers are grounded in the knowledge graph and source documents and cite them (`[1]`, `[2]`). The model's entities are verified by a grounding guard. |
| Every request to a hosted LLM costs money and sends traveler data to a third party. | Intent, entities, triage and tool-calls run on **TravelOps-LM** — our own model — on your hardware in ~60 ms with no per-call fee. A larger model is optional, only for long-form writing. |
| AI features degrade silently: nobody re-indexes, retrains or re-evaluates. | **Forge** runs the whole AI lifecycle on demand or nightly, compares challenger models to production and proposes upgrades with evidence. |
| Enterprise buyers need tenancy, access control and audit before they can sign. | Organisations, roles, API keys, plan limits, usage metering and an exportable audit trail are built in. |

## What makes it defensible

1. **An owned model.** Tokenizer, architecture, training data, weights and evaluation are ours. It can be fine-tuned privately per customer (Enterprise) and scaled up with LoRA on open-weight bases.
2. **Human-in-the-loop by construction.** Rebookings, refunds and model promotions cannot execute without an approved action; every decision is recorded with who, what and when.
3. **An agent that maintains the AI.** Forge turns MLOps from a quarterly project into a button — and into a measurable report a customer can read.
4. **Operational data model.** Disruptions, proposals, notifications, runs and a model registry are first-class, queryable entities — not chat logs.

## Measurable outcomes to put in front of a buyer
The Command Center shows them live:

* **Revenue protected** — value of bookings saved by approved rebookings.
* **Revenue at risk** — value of bookings on open disruptions.
* **Ops hours saved** — estimated handling time removed vs. manual rebooking.
* **Time to proposal** — from event detection to a drafted rebooking (seconds).
* **Model quality** — exact match, entity F1 and latency of TravelOps-LM, re-measured by Forge.

## Plans
| | Starter | Pro | Enterprise |
|---|---|---|---|
| Price | Free | $1,499 / month | Custom |
| Copilot conversations | 2,000 / mo | 100,000 / mo | Unlimited |
| Disruption Copilot | Simulated feed | Live providers + notifications | Multi-brand |
| Forge AI engineer | 10 runs | 200 runs | Unlimited, scheduled |
| TravelOps-LM | Shared | Shared | Private fine-tune on your data |
| Deployment | Cloud | Cloud | VPC / on-prem, SSO / SCIM |

*Prices are placeholders for demonstration and can be changed in `backend/app/tenancy/plans.py`.*

## Honest limitations (say them before the buyer finds them)
* TravelOps-LM is small and trained on synthetic data; it excels at structured tasks and hands free-form writing to a larger model when one is configured.
* Provider integrations default to mock GDS/NDC data; the Amadeus adapter needs credentials.
* Notifications are simulated; plug in SendGrid / Twilio keys for production delivery.
