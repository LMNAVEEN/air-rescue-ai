# CLAUDE_PLAN.md — AIR-RESCUE AI

> Working plan and project memory for Claude Code. Read this first in every session.
> Source of truth for requirements: the AIR-RESCUE AI project spec. This file turns it into an executable build plan with decisions, rules and checklists.

**Tagline:** Detect Early. Analyze Intelligently. Recover Efficiently.
**What it is:** Multi-agent disruption recovery platform for **AIR (primary)** and **RAIL (secondary)**, with a human operations controller approving every critical decision.
**Context:** 8-hour hackathon build, synthetic data only. **Minimum scope must be fully working by end of Hour 6.**

---

## 1. Non-Negotiable Rules

These override convenience. Never violate them.

1. **Python decides, Gemini explains.** Detection thresholds, constraint validation, resource allocation and scoring are deterministic Python. Gemini is used only for explanations, summaries and voice intent/language detection.
2. **Human in the loop.** No recovery plan executes without explicit controller approval. No execution of a stale plan, ever.
3. **Stale plans are never silently executed.** Any new event that changes a plan's assumptions marks it `STALE` and blocks approval/execution until replanned.
4. **AI never returns an asset to service.** Assets stay `UNAVAILABLE` until a maintenance user records clearance (`/work-orders/{id}/update` with a clearance action). Repair estimates are simulated and informational.
5. **AI never changes a booking by itself.** Rebooking is done only by `booking_service` after explicit passenger confirmation (or controller-approved plan execution), with validation.
6. **Invalid plans are rejected before scoring.** Validation → then score → then recommend.
7. **Potential vs confirmed.** The detection agent must keep `POTENTIAL_DISRUPTION` distinct from `CONFIRMED_DISRUPTION`.
8. **Everything critical is audited.** Approve, reject, override, replan, booking update, work order creation/update, asset clearance.
9. **Synthetic data only.** Label all figures as simulated. Do not claim real bookable services (e.g., simulated bus options are marked `simulated: true`).
10. **Privacy.** No facial recognition; do not store identifiable video (vision bonus).
11. **Graceful degradation.** The app must work end-to-end with no Gemini key and no internet (template explanations, cached/mock weather).

---

## 2. Tech Stack

| Layer | Choice |
|---|---|
| Frontend | React (Vite), Tailwind CSS, Recharts |
| Backend | Python 3.11+, FastAPI, Pydantic v2 |
| DB | SQLite + SQLAlchemy 2.x |
| AI | Gemini API (explanations, voice intent) — behind an `llm_client` wrapper with template fallback |
| Weather | Open-Meteo (with cached fallback fixture) |
| Optional | Browser Speech Recognition/Synthesis, OpenCV + YOLO |

Config via `.env` (`GEMINI_API_KEY`, `DB_URL`, `USE_LIVE_WEATHER`, `SIM_SEED`). Never commit keys.

---

## 3. Repository Layout

```
AIR-RESCUE-AI/
├── CLAUDE_PLAN.md
├── backend/
│   ├── main.py                 # FastAPI app, router registration, CORS
│   ├── requirements.txt
│   ├── config.py               # env + thresholds + scoring weights
│   ├── agents/
│   │   ├── disruption_agent.py
│   │   ├── impact_agent.py
│   │   ├── recovery_agent.py
│   │   ├── maintenance_agent.py
│   │   ├── notification_agent.py
│   │   ├── voice_agent.py      # optional
│   │   └── vision_agent.py     # optional
│   ├── services/
│   │   ├── weather_service.py
│   │   ├── flight_service.py
│   │   ├── train_service.py
│   │   ├── asset_service.py
│   │   ├── booking_service.py  # sole writer of booking changes
│   │   ├── crew_service.py
│   │   ├── llm_client.py       # Gemini wrapper + fallback
│   │   └── audit_service.py
│   ├── database/
│   │   ├── database.py
│   │   ├── models.py
│   │   ├── seed.py
│   │   └── mock_data.py
│   ├── orchestrator/
│   │   └── workflow.py         # state machine, staleness, replanning
│   ├── rules/
│   │   ├── air_rules.py        # transport-specific constraints
│   │   └── rail_rules.py
│   ├── api/
│   │   ├── data_routes.py
│   │   ├── disruption_routes.py
│   │   ├── impact_routes.py
│   │   ├── recovery_routes.py
│   │   ├── approval_routes.py
│   │   ├── passenger_routes.py
│   │   ├── maintenance_routes.py
│   │   └── workflow_routes.py
│   └── tests/
└── frontend/
    └── src/
        ├── pages/ (Dashboard, Disruptions, ImpactAnalysis, RecoveryPlans,
        │          Approval, Maintenance, Notifications, Audit, PassengerPortal)
        ├── components/
        └── services/api.js
```

Note: the spec lists Page 8 (Audit History) as a dashboard page — add `Audit.jsx` even though it is missing from the spec's file tree.

---

## 4. Core Data Model

Single shared model keyed by `transport_mode ∈ {AIR, RAIL}`. Transport-specific rules live in `rules/`, not in the schema.

Tables (all with FKs and indexes on FK + status columns): `transports`, `passengers`, `bookings`, `crew`, `assets`, `asset_events`, `disruptions`, `impact_reports`, `recovery_plans`, `work_orders`, `notifications`, `audit_logs`.

### Additions beyond the spec (recommended)

- `transports`: add `origin/destination` as codes, `assigned_asset_id`, `version` (optimistic concurrency).
- `bookings`: add `seat_count`, `updated_at`, `idempotency_key`, `previous_transport_id`.
- `crew`: add `duty_start`, `max_duty_hours`, `min_rest_hours`, `qualification`.
- `assets`: add `compatibility` (aircraft type / rolling stock class), `available_from`.
- `disruptions`: add `affected_window_start/end`, `detected_at`, `source_events` (JSON).
- `recovery_plans`: add `status ∈ {PROPOSED, APPROVED, REJECTED, OVERRIDDEN, STALE, EXECUTED}`, `assumptions_hash`, `score_breakdown` (JSON), `validation_report` (JSON), `rejected_reason`.
- `impact_reports`: add `connecting_passengers`, `priority_passengers`, `assistance_passengers`, `crew_violations` (JSON).
- `plan_dependencies` (optional): which transport/asset/crew IDs a plan relies on, to make staleness detection exact.

### Seed targets (deterministic via `SIM_SEED`)

70 flights, 30 trains, 1,000–1,500 passengers/bookings, 150–250 crew, 20–30 aircraft, 10–20 rail assets, 8–12 airports/stations. Include **Chennai (MAA)** as the demo hub, a few spare aircraft, some flights with spare seats, and some tight-duty crew so constraints actually bite.

**Seed validation script (run after seed):** every booking → valid passenger + transport; every transport → asset + crew; no passenger double-booked at overlapping times; no booking exceeds capacity; connecting passengers have a valid onward leg.

---

## 5. Workflow State Machines

### Disruption
`WEATHER_ALERT → POTENTIAL_DISRUPTION → CONFIRMED_DISRUPTION → RESOLVED`

### Recovery plan
`PROPOSED → APPROVED → EXECUTED`
`PROPOSED → REJECTED` (orchestrator requests another feasible strategy)
`PROPOSED → OVERRIDDEN` (manual decision, validated then recorded)
`PROPOSED/APPROVED → STALE` (assumptions changed; must replan)

### Work order
`PENDING_REVIEW → IN_PROGRESS → AWAITING_CLEARANCE → CLEARED → CLOSED`
Only `CLEARED` (by an authorized maintenance user) flips the asset back to `AVAILABLE`.

### Orchestrator pipeline (`workflow.py`)
```
ingest event → Disruption Agent → (confirmed?) → Impact Agent
  → Recovery Agent (≥2 validated plans) → await controller
  → approve → execute (booking/crew/asset updates, work orders)
            → Notification Agent
  → new event → mark affected plans STALE → re-run Impact → Recovery
```

### Staleness rule
Each plan stores an `assumptions_hash` computed from: IDs + status of used aircraft/trains, crew availability, seat availability of target services, active disruptions, and unavailable assets. On any relevant event, recompute; if it differs → `STALE`, write audit entry, surface a banner in the controller UI, and block approval of that plan.

---

## 6. Agent Specifications

### 6.1 Disruption Detection Agent
- **Inputs:** weather, flight/train status events, aircraft/rail asset sensor readings.
- **Steps:** validate → threshold check → flag abnormal → correlate related events (same location/time window/asset) → set mode + location → severity → emit disruption.
- **Output:** `disruption_id, transport_mode, type, location, severity, affected_window, evidence[], detected_at, confidence, status`.
- **Thresholds (put in `config.py`, tunable):**
  - Wind gust, rainfall, visibility → `WEATHER_ALERT` (potential) vs. confirmed when paired with an operational restriction or delay.
  - Flight/train delay ≥ 30 min, any cancellation/diversion, signal failure, track blockage.
  - Sensor anomaly must **persist across N consecutive readings** before confirming (avoid single-spike false positives).
- **Confidence:** from evidence count, source reliability, data completeness, corroboration across sources.
- **Demo case:** heavy rain at MAA + 45-min delay + AC101 engine vibration → one correlated disruption with all three evidence items.

### 6.2 Impact Analysis Agent
- **AIR checks:** affected flights, unavailable aircraft, impacted passengers, connection misses, assistance needs, priority categories, affected crew, duty-time/rest violations, alternative flights with seats.
- **RAIL checks:** affected trains, disrupted corridors, impacted passengers, missed connections, alternative trains, unavailable assets, crew, duty-time, alternative routes.
- **Output:** impact report (see table `impact_reports`) with illustrative counts, plus a per-passenger list consumed by recovery/notification.
- **Connection check:** missed if `arrival_delay + min_connection_time > connecting_departure` (min connection time per mode in `rules/`).

### 6.3 Recovery Planning Agent
Generates **≥2 validated** plans.

- **AIR:** A) Aircraft reassignment, B) Passenger rebooking, C) Partial flight recovery.
- **RAIL:** A) Train reassignment / alternative service, B) Alternative route, C) Passenger reallocation. Bus alternatives are `simulated: true`.

**Validation (hard constraints, reject on failure, record reason in `validation_report`):**
- vehicle available and compatible; maintenance status OK; asset not `UNAVAILABLE`
- seat/capacity ≥ passengers moved
- crew available, qualified, within duty-time and rest limits
- route feasible; connection feasible
- transport-specific restrictions (`air_rules.py` / `rail_rules.py`)
- cost and delay estimable

**Scoring (Python, 0–100):**

| Factor | Weight |
|---|---:|
| Passenger impact | 35% |
| Delay reduction | 25% |
| Cost efficiency | 20% |
| Operational feasibility | 20% |

Each factor normalized to 0–100 against the best/worst feasible plan (or against absolute baselines — pick one, document it in `config.py`, keep it consistent). Store `score_breakdown`.

**Confidence (separate from score):** weighted blend of evidence quality, data completeness, and constraint-validation margin (e.g., how close crew duty is to the limit). Low-margin plans get lower confidence.

**Plan output:** plan ID, strategy, affected transport IDs, delay reduction, passengers recovered, cost, crew feasibility, asset availability, score, confidence, advantages, disadvantages, explanation.

**Explanation:** Gemini receives the computed numbers and constraint report and writes advantages/disadvantages/trade-offs. It must not invent numbers; instruct it to use only supplied fields. Fallback = template text.

**Ensuring ≥2 plans:** if fewer than two pass validation, return the valid ones plus a clear "no second feasible plan" explanation with the failed-constraint reasons; the controller may override.

### 6.4 Infrastructure & Maintenance Agent
- Steps: receive event → identify asset → validate reading → check persistence → map to fault/component → map to simulated procedure → priority → work order → repair window (mock historical durations) → mark asset `UNAVAILABLE` if rules require.
- Output: `work_order_id, asset_id, transport_mode, fault, priority, estimated_repair_hours (range), team, status, created_at`.
- Always label estimates "simulated". Never auto-clear the asset.
- Emit an event to the orchestrator so affected plans can be staled and new plans exclude the asset.

### 6.5 Passenger Notification Agent
- Triggered **after** controller approval (and again after replanning).
- Personalized message per passenger/booking: original service, reason, updated time, alternatives, rebooking instructions.
- Channels: in-app + portal + simulated email/SMS. Status: `QUEUED → SENT → DELIVERED (simulated) → ACTED`.
- Gemini may polish tone/language; facts come from the DB.

### 6.6 Voice Rebooking Agent (optional, last)
Browser STT → `/voice/intent` (Gemini: language + intent, EN/TA/HI) → backend fetches booking and valid alternatives → spoken options → **explicit confirmation step** → `booking_service` validates and updates → spoken confirmation. No confirmation, no booking change.

### 6.7 Vision & Crowd Agent (optional, last)
OpenCV + YOLO person detection on a prerecorded demo video, predefined zones, density levels (Low/Medium/High), recommend less crowded counter. No face recognition, no persistent video storage.

---

## 7. Booking Service (single writer)

`POST /bookings/rebook` must, inside one DB transaction:
1. Verify booking ownership (demo auth: booking ID + passenger ID).
2. Verify rebooking eligibility and that the booking is not already changed.
3. Lock/check target seat availability (decrement atomically).
4. Validate connection feasibility.
5. Honour `idempotency_key` (duplicate request = same result, no double change).
6. Update original booking (`REBOOKED`), create/update new assignment, write notification, write audit log.

Return the updated itinerary. Reject with a clear reason on any failure.

---

## 8. API Surface

Follow the spec's endpoint list exactly, plus a few supporting routes:

- Data: `GET /transports /flights /trains /assets /weather/{location}`
- Disruption: `POST /disruptions/simulate`, `POST /disruptions/detect`, `GET /disruptions`, `GET /disruptions/{id}`
- Impact: `POST /impact/analyze/{id}`, `GET /impact/{id}`
- Recovery: `POST /recovery/generate/{id}`, `GET /recovery/{id}/plans`, `POST /recovery/approve|reject|override/{plan_id}`
- Passenger: `GET /passengers/{id}/bookings`, `GET /passengers/{id}/alternatives`, `POST /bookings/rebook`, `GET /notifications/{id}`
- Maintenance: `POST /assets/simulate`, `GET /work-orders`, `POST /work-orders/create`, `POST /work-orders/{id}/update`
- Replanning: `POST /workflow/replan/{id}`
- Optional: `POST /voice/intent`, `POST /vision/analyze`
- **Add:** `GET /dashboard/summary`, `GET /audit`, `GET /notifications` (all), `POST /demo/reset` (reseed for repeatable demos), `GET /health`.

All responses use Pydantic schemas; errors return `{code, message, details}`.

---

## 9. Frontend Plan

**Controller dashboard pages:** Dashboard (KPIs: total flights/trains, active disruptions, affected passengers, available aircraft/rail assets, pending work orders, plans awaiting approval) · Disruptions · Impact Analysis · Recovery Plans (side-by-side compare, score breakdown, confidence, cost, delay) · Approval (Approve / Reject / Override / Request Replanning) · Maintenance · Notifications · Audit.

**Passenger portal:** booking lookup → status + disruption info → alternatives (times, connection feasibility) → select → explicit confirm → updated itinerary → notification history → (optional) voice.

**UX requirements:**
- Global **AIR / RAIL** mode switch.
- Clear `STALE` banner on invalidated plans with a one-click "Request replanning."
- Show "simulated data" badge on repair estimates and bus options.
- Poll or SSE for live events (polling every 3–5 s is fine for the hackathon).
- Recharts for severity/impact/score visuals.

---

## 10. Build Plan (8 hours)

### Hour 1 — Scaffold
- [ ] Backend (FastAPI) + frontend (Vite/React/Tailwind) running; CORS; `/health`
- [ ] SQLAlchemy models + migrations (create_all is fine)
- [ ] Skeleton pages + router + `api.js`

### Hour 2 — Data
- [ ] `mock_data.py` + `seed.py` (deterministic)
- [ ] Seed validation script passes
- [ ] `GET /transports /assets` working

### Hour 3 — Monitoring & Detection
- [ ] `weather_service` (Open-Meteo + fixture fallback)
- [ ] Simulated flight/train feeds, asset event generator
- [ ] `disruption_agent` + `/disruptions/*`
- [ ] Demo trigger: MAA rain + delay + AC101 vibration → correlated disruption

### Hour 4 — Impact
- [ ] `impact_agent` AIR + RAIL
- [ ] Connection-miss and duty-violation calculations
- [ ] Impact report persisted + API + page

### Hour 5 — Recovery
- [ ] `air_rules` / `rail_rules`
- [ ] Validation pipeline + strategy generators
- [ ] Scoring + confidence + `score_breakdown`
- [ ] ≥2 plans for the demo scenario; Gemini explanations with fallback

### Hour 6 — Approval, Notifications, Rebooking  *(MINIMUM SCOPE DEADLINE)*
- [ ] Approve / reject / override / replan endpoints + audit
- [ ] Execution step (assign alternatives, update bookings/crew)
- [ ] `notification_agent` + portal view
- [ ] `booking_service` with transactional validation + idempotency
- [ ] **Checkpoint: full AIR happy path works end to end**

### Hour 7 — Maintenance & Replanning
- [ ] `maintenance_agent` + work orders + repair estimates + clearance flow
- [ ] Staleness detection + `/workflow/replan`
- [ ] Wire every dashboard page to live APIs
- [ ] RAIL scenario (signal failure) through the same pipeline

### Hour 8 — Polish & Demo
- [ ] Voice rebooking *if time permits*
- [ ] Run the full demo script (§12) twice from a clean reset
- [ ] Fix top bugs, tidy UI, prepare talking points

**Cut order if behind:** vision agent → voice agent → Recharts polish → RAIL alternative-route strategy (keep RAIL reallocation).

---

## 11. Testing & Verification

Write tests as you go (pytest). Minimum set:

- **Seed integrity:** referential validity, capacity, no overlapping double bookings.
- **Detection:** potential vs confirmed; persistence check suppresses single spikes; correlation merges the three demo signals.
- **Impact:** connection-miss math; duty-time violation flagged.
- **Recovery validation:** plans failing seats/crew/asset/maintenance are rejected; ≥2 valid plans in the demo scenario; scores in 0–100; weights sum to 1.0; excluded unavailable assets.
- **Approval:** cannot approve a `STALE` plan; override is validated; every action writes an audit row.
- **Replanning:** second aircraft fault stales the approved plan and the new plan excludes the faulted aircraft.
- **Booking:** rebooking is atomic; duplicate `idempotency_key` doesn't double-book; full flight is rejected; wrong owner is rejected.
- **Maintenance:** AI path can never set an asset to `AVAILABLE` without clearance.
- **Degraded mode:** no Gemini key → explanations still render from templates.

Run `pytest -q` and a manual E2E pass before declaring any hour's checkpoint done.

---

## 12. Demo Script

**Main (AIR):** dashboard → show seeded data → simulate heavy rain at MAA → simulate delayed flight → abnormal sensor event on AC101 → detection agent output → impact (flights, passengers, crew) → ≥2 recovery plans with score/confidence/cost/delay/trade-offs → approve → notifications → passenger portal rebook → updated booking → auto-generated work order → trigger second aircraft fault → plan marked STALE → replan → approve updated plan → updated notifications.

**Secondary (RAIL):** switch to RAIL → signal failure on a corridor → affected trains/passengers → alternative train/reroute options → recommendation → rail infrastructure work order.

Keep the `/demo/reset` endpoint handy; rehearse from a clean seed.

---

## 13. Conventions for Claude Code

- Small, typed, documented functions; Pydantic models for all agent inputs/outputs.
- Agents are pure-ish: take data in, return structured results; persistence and orchestration live in `workflow.py` / services.
- All thresholds, weights and durations in `config.py` — no magic numbers in agents.
- Every state change goes through `audit_service`.
- Commit after each checkpoint with a message of the form `hour-N: <summary>`.
- When uncertain about a rule (duty hours, min connection time), choose a documented simulated value, put it in `config.py`, and note it here under **Assumptions**.
- Don't add features outside this plan before the Hour 6 checkpoint is green.

### Assumptions (fill in as decided)
- Max duty hours (AIR / RAIL): 10 h / 11 h; projected duty = duty already worked + leg time + delay + 0.75 h report buffer
- Min rest hours: 10 h AIR / 8 h RAIL (stored on crew, not yet enforced: each crew member flies one leg in the sim)
- Min connection time (AIR / RAIL): 45 min / 15 min
- Delay threshold for confirmation: 30 min (60+ = LONG_DELAY); a transport is marked DELAYED from 15 min
- Score normalization method: ABSOLUTE baselines. Passenger impact = 1 − (stranded + 0.5×missed)/impacted; delay reduction is measured against "do nothing" (stranded passenger = 720 min penalty); cost is scored against COST_WORST; operational feasibility = 100 minus penalties (crew substitutions, asset swaps, complexity, low duty margin, bus)
- Simulated seat capacities are scaled down (A321 32 / A320 26 / ATR72 16 / rakes 30/24) so ~1,470 bookings give realistic load factors. The MAA–BLR trunk route is seeded 82–95% full so rebooking competes for seats
- Sim clock is fixed at 2026-03-15 07:30 (SIM_NOW + 90 min) for repeatable demos
- Approval and execution are separate steps (Approve sends notifications; Execute applies changes), so an APPROVED plan can go STALE before execution (the replanning centrepiece)
- Delay propagates through an aircraft rotation; ground time above a 45 min minimum turnaround absorbs it
- Rebooking optimiser = greedy search. Passengers are served in order: assistance/priority first, then connecting passengers. Each gets the feasible alternative with the earliest arrival that keeps their connection. Aircraft-swap plans add "connection protection" (moving a passenger only if the delay breaks their connection). Not OR-Tools
- Naive baseline = first available departure with a seat; ignores priority, connections and crew; leaves delayed legs untouched
- RAIL strategies: A) alternative train, B) spare-rake relief via an alternative path (50 min instead of 150), C) reallocation plus a simulated bus bridge
- Spare aircraft: AC121 A320 (too small for FL101 → seats rejection, but valid as the partial plan), AC122 (inspection due → maintenance rejection), AC123 A321 (valid), AC124 ATR72 (compatibility rejection). The FL101 captain is seeded 0.3 h from the duty limit, so standby crew substitution happens
- A STALE plan stays visible for history. Replanning supersedes all open plans for the disruption
- flight_service/train_service are merged into services/transport_service.py
- Ports: backend 8010 and frontend 5180, because 8000 and 5173 were already used by other local apps
- No git on this machine, so no hour-N commits were made
- Sample disruptions (`POST /demo/samples`, `POST /demo/reset?samples=true`, loaded automatically on first boot): AC105 hydraulic fault at BLR, DEL fog with a cancellation, ATR AC119 avionics fault at HYD, MAS–MDU track obstruction, RK203 rake fault at SBC. Targets are picked from the seeded schedule, MAA/MAS-SBC are kept free for the guided demo, and plans are generated only after every sample event is injected (so none starts stale)
- A vehicle fault is located at the origin of the vehicle's next departure. Spares based elsewhere are ferried: delay = max(current, swap time, clock + ferry block time + swap time − departure), plus ferry cost
- RETIME strategy: operate a cancelled service +90 min (AIR) / +60 min (RAIL), validated for asset conflicts, maintenance and crew duty
- Staleness is scoped to what a plan depends on: its assets (status plus assigned legs, so two plans can't both take the same spare), its target services, its alternative services' seats and assets, and its own disruption. It is no longer network-wide

---

## 14. Definition of Done

- [ ] Full AIR scenario works from a clean reset with no manual DB edits
- [ ] RAIL scenario works through the same pipeline
- [ ] ≥2 validated plans with score, confidence, cost, delay reduction and explanations
- [ ] Approve / reject / override / replan all work and are audited
- [ ] Passenger notified and able to self-rebook with validation
- [ ] Work orders auto-created; assets stay unavailable until clearance
- [ ] Stale plans can never execute; replanning excludes newly faulted assets
- [ ] App runs without a Gemini key
- [ ] Tests pass; demo rehearsed twice
