# AIR-RESCUE AI: Technical Documentation

**AI-assisted airline disruption recovery with a human in control**
*Detect early. Analyze intelligently. Recover efficiently.*

Version 2.0 · November 2026

---

## Contents
1. Executive Summary
2. Problem Addressed
3. Solution Overview
4. Technological Innovation
5. System Design
6. Validation and Results
7. Responsible AI, Safety and Compliance
8. Limitations and Roadmap
9. Appendix A: Running the system and demo accounts
10. Appendix B: Key configuration values

---

## 1. Executive Summary

**The problem.** Airline disruptions rarely stay small. A storm, a technical fault or a crew running out of legal duty time grounds one aircraft, and the effects spread from there:
- every later flight on that aircraft's schedule is hit;
- connecting passengers miss onward flights;
- families are split across flights;
- passengers who need assistance wait longest.

Recovery is still coordinated largely by hand. Controllers weigh aircraft, crew rules, seats and costs under time pressure, and passengers receive generic messages with little choice.

**Our solution.** AIR-RESCUE AI is a multi-agent decision-support platform that turns a disruption into a few safe, explained options and one clear decision:
- It **monitors** a live operations feed every 10 seconds: weather from real Open-Meteo baselines, aircraft engine telemetry, and flight status.
- It **detects** disruptions by correlating signals, and separates potential (weather only) from confirmed.
- It **assesses** the impact on flights, passengers, priority needs, families, connections and crew duty limits.
- It **plans** at least three recovery options using five airline recovery options. It rejects unsafe options with stated reasons, scores the rest, and **stress-tests** each against 60 random follow-on failures.
- A **controller approves one plan in a single click.** It executes immediately and atomically.
- Each affected passenger is **asked to confirm**: accept a held seat, choose another flight, or cancel for a full refund. Messages are in English, Tamil or Hindi, and families decide together.

**What is new:**
- **"Python decides, GenAI explains":** every decision is deterministic and auditable. A Groq LLM only explains decisions and assists passengers, and the system works fully without it.
- **Plan stress testing:** plans are judged on resilience, not just on their best-case outcome.
- **A ripple map** that shows how a disruption spreads and how much of it each plan contains.
- **Assumption fingerprints** that keep plans current before approval, and treat any later failure as a new, linked cascading issue.

**Results.** On our synthetic airline (70 flights, 1,085 passengers, 24 aircraft), the recommended plan beat naive first-free-seat rebooking in every scenario:
- Nobody was left without an option.
- No family was split.
- Every priority passenger was placed.
- Total passenger delay fell by 86–94% in the four aircraft-fault scenarios.

A complete scenario is planned in under one second. The platform has three role-based apps (admin, controller, passenger), 49 REST endpoints and 26 passing automated tests.

---

## 2. Problem Addressed

### 2.1 Context
Airlines run tightly linked schedules. Each aircraft flies a sequence of flights in a day, called a rotation. Each crew member has a legal maximum duty time. Passengers connect through hubs with a minimum connection time, and some passengers need special assistance or travel as families. When something goes wrong, all of these links are hit at once.

### 2.2 Why disruptions are hard
| Challenge | What happens |
|---|---|
| **Cascading effects** | A grounded aircraft affects all its later flights; delays propagate through the rotation; connections break downstream. |
| **Many hard constraints** | A replacement aircraft must be the right type, have enough seats, be free of maintenance issues and be in the right place. Crew must stay within duty limits. |
| **Noisy signals** | Weather alone may not disrupt operations, and a single sensor spike may be a false alarm. Acting too early or too late both cost money. |
| **Competing objectives** | Passenger delay, stranded passengers, cost and operational complexity pull in different directions. |
| **Changing conditions** | A plan made five minutes ago can become invalid when another aircraft fails or seats run out. |
| **People, not just seats** | Passengers with reduced mobility, medical needs, unaccompanied minors, seniors and families need to be handled first and together. |

### 2.3 Gaps in current practice
- **Manual coordination** across operations, crew, maintenance and customer service.
- **Little transparency:** it is hard to see why an option was chosen or rejected.
- **Generic passenger communication,** usually in English only, with limited self-service.
- **No systematic check** of how robust a plan is if something else goes wrong.

### 2.4 Who is affected
- **Passengers:** missed connections, long waits, separated families, poor communication.
- **Operations controllers:** high cognitive load and time pressure.
- **Airlines:** compensation, hotel and rebooking costs; reputational damage; regulatory exposure.
- **Regulators:** passenger-rights obligations such as information, alternative flights and refunds.

### 2.5 Design goals we set
1. Detect early, but separate *potential* from *confirmed* disruptions.
2. Always offer at least three safe, explained options, with a clear recommendation.
3. Keep a human in control. Nothing executes without approval, and an approved decision is never silently changed.
4. Put people first: priority passengers, families together, the passenger's choice, the passenger's language.
5. Be trustworthy. Decisions are deterministic and auditable, and the AI explains but does not decide.
6. Work in real time, and keep working offline (degrade gracefully).

---

## 3. Solution Overview

### 3.1 What the platform does
AIR-RESCUE AI connects three roles through one shared engine:

| Role | What they get |
|---|---|
| **Operations controller** | Dashboard with a live weather grid, network map and decision queue; five selectable scenarios; a disruption workspace with ripple map, plan cards, approval and live passenger responses; audit log; a step-by-step walkthrough |
| **Passenger** (English, Tamil or Hindi) | My trips with a clear action card (accept, choose another flight, cancel for refund), real-time alerts, and an AI assistant |
| **Administrator** | System status (AI model, live feed, automatic-incidents switch, reset), user management, fleet maintenance sign-off, daily records |

### 3.2 A disruption from start to finish (Storm at Chennai)
1. **Signals.** The feed shows heavy rain at Chennai (32 mm/h), then FL101 delayed 45 minutes. Engine vibration on aircraft AC101 then exceeds 7 mm/s for three readings in a row.
2. **Detection.** The three signals are correlated into one confirmed disruption with 97% confidence. AC101 is grounded and a maintenance work order is created.
3. **Impact.**
   - AC101's four flights (FL101 to FL104) and 77 passengers are affected.
   - Priority passengers, families and connecting passengers are identified.
   - The FL101 captain would exceed the 10-hour duty limit.
4. **Plans.** Eight candidate plans are generated:
   - **Rejected (4):** spare AC121 is too small for 30 passengers; AC122 is due for inspection; AC124 is an ATR, the wrong type, in two variants.
   - **Scored and stress-tested (4):**
     - aircraft swap to AC123 with a standby captain: 90.7/100, 95% resilient, recommended;
     - partial recovery with AC121 plus rebooking: 90.4;
     - partner-airline rebooking: 82.2;
     - own-airline rebooking: 81.2, which leaves 2 passengers without a seat.
5. **Decision.** The controller approves the AC123 plan. In one transaction:
   - AC123 takes over the four flights, with delays recalculated through the day's turnarounds;
   - the standby captain is assigned;
   - offers are created and 88 messages are sent.
6. **Passengers.** The 44 passengers whose trip changes each confirm in their own language. One family of three answers once for everyone.
7. **Cascade.** If AC123 later develops a fault, the approved decision stands. A new disruption, linked to the first, is raised and planned automatically without AC123.

---

## 4. Technological Innovation

### 4.1 "Python decides, GenAI explains": a trustworthy-AI architecture
All decisions are made by deterministic, reproducible Python code: thresholds, correlation, validation, seat allocation, scoring and stress testing. The generative model, Groq `llama-3.3-70b-versatile`, is used only to:
- explain each plan's trade-offs to the controller, from a JSON of computed facts, with the instruction *"use only the supplied numbers"*;
- answer passenger questions about their own trip in English, Tamil or Hindi.

The model has no write access, and passenger notifications use verified templates. If the key is missing or the provider fails, a template is used and nothing breaks. This removes the risk of hallucinated decisions while keeping a natural-language experience.

### 4.2 Multi-signal detection with persistence and correlation
- Each event is validated and checked against thresholds: rain ≥ 15 mm/h, gusts ≥ 50 km/h, visibility ≤ 2 km, delay ≥ 30 min, vibration > 7 mm/s.
- Sensor faults must **persist for 3 consecutive readings**, which suppresses single-spike false alarms.
- Events are **correlated by airport** within a 180-minute window into one disruption.
- **Weather alone gives a potential disruption.** It is confirmed only when an operational or aircraft signal backs it up.
- **Confidence** combines evidence count, source reliability, data completeness and corroboration across sources.

### 4.3 Constraint-validated planning with five real recovery options
| Option | What it does |
|---|---|
| A) Aircraft reassignment | Spare aircraft takes over the grounded aircraft's flights. If the spare is at another airport, the ferry time is added. |
| B) Passenger rebooking | Moves passengers to the airline's own flights with seats |
| C) Partial recovery | A smaller spare carries priority passengers and families first; the rest are rebooked |
| D) Re-time | Operates a cancelled flight 90 minutes later instead of cancelling it |
| E) Interline | Uses partner-airline seats for passengers who cannot be placed otherwise |

Every option passes **hard validation** before it can be scored:
- aircraft availability, with no double-booking;
- maintenance status;
- aircraft type compatibility;
- seats;
- positioning;
- crew duty limits, with automatic standby-crew substitution;
- connections and cost estimate.

Failed options are shown with the exact rule they broke. Valid options are scored on passenger impact (35%), delay reduction (25%), cost efficiency (20%) and operational feasibility (20%). Each also gets a separate confidence based on safety margins. A **naive baseline** (first free seat, ignoring priority, families and connections) is computed on the same data to prove the value of each plan.

### 4.4 Plan stress testing: Monte Carlo resilience
Each valid plan is replayed **60 times** against random follow-on failures:
- the replacement aircraft fails (6%);
- an alternative flight is cancelled (2% per flight);
- knock-on delays: 35% chance per flight, average 20 minutes;
- connections break as a result, and crew may run out of duty time.

The plan card shows the **resilience score** (for example, *"survived 57 of 60, weakest point: replacement aircraft fails"*). A controller can therefore choose the plan that is robust, not just the one that looks best.

### 4.5 Ripple map: seeing the cascade
An animated radial map shows how a disruption spreads: the failed aircraft, then the flights it was due to fly, then connecting flights (onward flights and feeder flights), then the people affected. Three views compare **No action, Naive rebooking and the AI plan**. Each shows passengers left without a seat, missed connections and families split, so the controller can see exactly what each plan contains.

### 4.6 Decision integrity: assumption fingerprints and cascading issues
- **Before approval:** every plan stores a SHA-256 fingerprint of everything it depends on:
  - the aircraft and the flights assigned to it;
  - the target flights;
  - seats on alternative flights;
  - standby crew;
  - unavailable aircraft;
  - the disruption itself.

  When any of these change, the plan is marked out of date and the agents refresh it automatically. Approving a stale plan is blocked.
- **After approval:** the plan executes immediately and is never re-planned. If a resource it used fails later, a **new, linked "cascading" disruption** is raised and planned on its own. This keeps every decision traceable.

### 4.7 Passenger-confirmed, family-aware, priority-first recovery
- **Priority order:**
  1. disability and medical needs;
  2. unaccompanied minors;
  3. seniors;
  4. VIP;
  5. families, kept together as one unit;
  6. connecting passengers;
  7. everyone else.
- **Seat allocation:** each passenger, or each family, gets the earliest-arriving flight that keeps their onward connection. A family is split only if no flight has enough seats for all of them.
- **Seat holds:** on approval, a seat is held on the proposed flight. The passenger accepts it, picks another flight, or cancels for a full refund. Family members answer once for the whole party.
- **Safe changes:** all booking changes go through one service, using idempotency keys, atomic seat updates and connection checks.

### 4.8 Real-time operations feed
The **AeroStream Live Ops Feed** is a separate API service, protected by an API key, that stands in for an airline's real data providers. It serves:
- weather, seeded from **real Open-Meteo observations** for all 10 airports, with live variation and occasional storm or fog cells;
- engine vibration and hydraulic temperature for every aircraft, with occasional faults that persist over several readings;
- flight status.

The backend polls it every 10 seconds and stores every reading. When weather crosses a threshold, the platform raises an alert and messages passengers on affected flights in their language. The alert closes automatically when the weather clears. An admin switch lets persistent sensor faults and large delays from the feed open disruptions automatically.

### 4.9 Inclusion by design
The passenger app, notifications and AI assistant are available in **English, Tamil and Hindi**. Each passenger receives messages in their stored language preference.

---

## 5. System Design

### 5.1 Architecture overview

```text
+----------------------------------------------------------------------------+
| WEB CLIENT  -  React 18 + Vite + Tailwind CSS  (port 5180)                 |
| Controller workspace  |  Passenger app (EN / TA / HI)  |  Admin console    |
+--------------------------------------+-------------------------------------+
                                       |   REST/JSON + signed bearer token
+--------------------------------------v-------------------------------------+
| BACKEND API  -  FastAPI + Pydantic v2 + SQLAlchemy 2  (port 8010)          |
| Routers: auth | data | scenarios & disruptions | impact | recovery |       |
|          passenger | admin       Role guard on every route                 |
+----------------------------------------------------------------------------+
| ORCHESTRATOR  (workflow.py)                                                |
| state machine | assumption-fingerprint staleness | cascading issues |      |
| one-transaction execution | passenger offers | audit                       |
+----------------------------------------------------------------------------+
| AGENTS  (deterministic Python - they decide)                               |
| Detection | Impact | Recovery + Stress test | Maintenance | Notification   |
|                                                                            |
| GENAI CLIENT  (explains, never decides)   Groq -> Gemini -> templates      |
| LIVE INGESTION  (background poller, every 10 s, X-API-Key)                 |
+----------------------------------------------------------------------------+
| SERVICES: booking (sole writer of bookings) | auth | asset | crew |        |
|           weather | transport | audit                                      |
+--------------------------------------+-------------------------------------+
                                       |
            +--------------------------+--------------------------+
+-----------v----------+ +-------------v------------+ +-----------v----------+
| SQLite (WAL mode)    | | AeroStream Live Ops      | | Groq LLM API         |
| 17 tables            | | Feed  (port 8020)        | | llama-3.3-70b        |
| flights, bookings,   | | API-key protected        | | plan explanations,   |
| crew, plans, offers, | | weather (real Open-Meteo | | multilingual         |
| audit, daily records | | baseline), telemetry,    | | passenger assistant  |
|                      | | flight status            | |                      |
+----------------------+ +--------------------------+ +----------------------+
```

### 5.2 Deployment view

```text
+--------------------+            +--------------------+             +--------------------+
| Browser            |            | Backend API        |             | Live Ops Feed      |
| React SPA          |            | FastAPI + Uvicorn  |             | FastAPI + Uvicorn  |
| Vite :5180         |  /api -->  | :8010              |  <-- poll   | :8020              |
| proxies /api       |            | + poller thread    |             | X-API-Key          |
+--------------------+            +--------------------+             +--------------------+
                                             |                                  |
                                             +--> SQLite file (WAL)             +--> Open-Meteo API
                                             +--> Groq API (HTTPS)
```

### 5.3 Components

| Component | Responsibility |
|---|---|
| **Web client** (React 18, Vite, Tailwind, Recharts) | Three role-based apps; live polling every 3–5 s; event toasts; custom SVG network map and ripple map |
| **API routers** (FastAPI) | `auth`, `data`, `disruptions` and `scenarios`, `impact`, `recovery`, `passenger`, `admin`: 49 endpoints with role guards |
| **Orchestrator** (`workflow.py`) | Event intake, detection runs, automatic planning, staleness checks, approval and one-transaction execution, passenger offers, cascades, daily records |
| **Detection agent** | Validation, thresholds, sensor persistence, correlation, severity, confidence |
| **Impact agent** | Affected flights, including the full aircraft rotation; passengers; priority; families; connections; crew duty |
| **Recovery agent** | Candidate generation, validation, priority and family-aware allocation, scoring, confidence, naive baseline, stress test |
| **Maintenance agent** | Maps a sensor fault to a component and procedure, sets priority and a repair estimate, and grounds the aircraft if required |
| **Notification agent** | Personalised EN, TA and HI messages for offers and weather alerts |
| **GenAI client** | Groq, then Gemini, then templates; grounded prompts, timeouts, fallback |
| **Live ingestion** | Background poller (10 s) reading the feed with an API key; stores readings; triggers alerts and incidents |
| **Booking service** | The only writer of bookings: rebook, accept, reschedule, cancel; idempotent, atomic, family-aware |
| **Auth service** | Password hashing, signed tokens, role guards, rule that passengers see only their own data |
| **AeroStream feed** | Separate service with an API key: weather (Open-Meteo baseline), telemetry, flight status |

### 5.4 Processing pipeline

```text
 Live ops feed (every 10 s)  or  scenario started by a controller
            |
            v
 [1] DETECTION AGENT  validate -> thresholds -> sensor persistence (3 readings)
            |         -> correlate by airport (180-min window) -> severity -> confidence
            |
            |-- weather only ----> POTENTIAL disruption --> weather alerts to passengers
            |                                               (auto-closes when weather clears)
            v  operational or aircraft signal confirms it
     CONFIRMED disruption  (aircraft grounded + maintenance work order if required)
            |
            v
 [2] IMPACT AGENT     flights in the grounded aircraft's rotation, passengers, priority,
            |         families, connections at risk (45-min MCT), crew duty projection
            v
 [3] RECOVERY AGENT   generate options -> VALIDATE (reject unsafe) -> score -> confidence
            |         -> stress test (60 runs) -> AI explanation => >= 3 plans + 1 recommended
            v
 [4] CONTROLLER       approve one plan (or reject / override)
            |         plans refresh automatically if their assumptions change first
            v
 [5] EXECUTION        one transaction: aircraft swap / ferry / crew swap / cancel / re-time,
            |         seat holds, passenger offers, notifications, audit -> RESOLVED
            v
 [6] PASSENGERS       accept held seat | choose another flight | cancel for full refund
                      (a family answers once for everyone)

 Later failure of an aircraft used by the plan ==> NEW linked "cascading" disruption -> [1]
```

### 5.5 Data model (17 tables)

| Table | Purpose |
|---|---|
| `transports` | Own and partner-airline flights: route, times, capacity, seats left, status, delay, aircraft, operator, version |
| `assets` | Aircraft: type, family, capacity, base, status, maintenance status, spare flag |
| `asset_events` | Sensor readings (engine vibration, hydraulic temperature) from the feed and scenarios |
| `passengers` | Name, contact, priority category, preferred language |
| `bookings` | Passenger-to-flight links, onward connection, family group, idempotency key, status |
| `crew` | Role, qualification, base, assigned flight, duty hours, limits, standby flag |
| `sim_events` | Raw monitoring events; marked as consumed when their disruption resolves |
| `disruptions` | Type, location, severity, status, confidence, evidence, affected aircraft and flights, title, cascade parent |
| `impact_reports` | Affected flights, passengers, priority, connections, crew warnings, passenger list |
| `recovery_plans` | Strategy, actions, metrics, score breakdown (including resilience), validation report, explanation, assumption fingerprint, status |
| `passenger_offers` | Kind (new seat, delay, choose a flight), proposed flight, seat-held flag, response status |
| `notifications` | Channel, kind (action required, weather alert, confirmation, refund), localised message |
| `work_orders` | Fault, component, procedure, priority, repair estimate, status |
| `weather_readings` | Every feed reading per airport, with an alert flag |
| `daily_records` | One row per operating day: flights, on-time %, disruptions, passengers affected, approvals, alerts, readings |
| `users` | Staff accounts: username, role, password hash, language |
| `audit_logs` | Who did what, when, to which item, with details |

### 5.6 State machines

```text
Disruption     POTENTIAL (weather only) --> CONFIRMED --> RESOLVED
               POTENTIAL --(weather clears)--> RESOLVED

Recovery plan  PROPOSED --approve--> APPROVED --execute (immediately)--> EXECUTED
               PROPOSED --override (validated)--> OVERRIDDEN --> EXECUTED
               PROPOSED --reject--> REJECTED        INVALID = failed validation, never scored
               PROPOSED --assumptions changed--> STALE (refreshed automatically)

Passenger offer  PENDING --> ACCEPTED | RESCHEDULED | CANCELLED (full refund)

Work order     PENDING_REVIEW --> IN_PROGRESS --> AWAITING_CLEARANCE --> CLEARED --> CLOSED
               (only an authorised maintenance sign-off returns the aircraft to service)
```

### 5.7 API surface (49 endpoints)

| Group | Main endpoints |
|---|---|
| Auth | `POST /auth/login`, `GET /auth/me`, `GET /auth/demo-accounts`, `POST /auth/language` |
| Data | `GET /transports`, `/weather`, `/weather-history/{airport}`, `/dashboard/summary`, `/daily-records`, `/audit`; `POST /demo/reset` (admin) |
| Scenarios and disruptions | `GET /scenarios`, `POST /scenarios/{key}/start`, `GET /disruptions`, `/disruptions/{id}`, `/disruptions/{id}/ripple`, `/disruptions/{id}/offers`, `POST /assets/simulate` |
| Impact | `POST /impact/analyze/{id}`, `GET /impact/{id}` |
| Recovery | `POST /recovery/generate/{id}`, `GET /recovery/{id}/plans`, `POST /recovery/approve/{plan}`, `/reject/{plan}`, `/override/{plan}` |
| Passenger | `GET /me/trips`, `/passengers/{id}/alternatives`, `/notifications/{id}`; `POST /offers/{id}/accept`, `/reschedule`, `/cancel`; `POST /assistant/chat` |
| Admin | `GET /admin/status`, `POST /admin/llm-test`, `POST /admin/feed`, `GET/POST /admin/users`, `GET /admin/passengers`, `GET /admin/fleet`, `POST /admin/fleet/{id}/clear` |
| Health | `GET /health` (AI provider, feed status) |

Every endpoint uses Pydantic schemas and returns errors as `{code, message, details}`. Interactive OpenAPI documentation is available at `/docs`.

### 5.8 Security design
- **Authentication:**
  - staff sign in with a username and password, hashed with PBKDF2-HMAC-SHA256 using a random salt per password and constant-time comparison;
  - passengers sign in with their passenger ID and surname.

  Sign-in returns an HMAC-SHA256 signed token that expires after 12 hours.
- **Authorisation:** role guards on every endpoint (admin, controller, passenger). Passengers can access only their own bookings, offers and messages; tests verify the 401 and 403 responses.
- **Integration security:** the live feed requires an `X-API-Key`. API keys and secrets live in `.env`, which is excluded from version control.
- **Data integrity:**
  - single-writer booking service with ACID transactions;
  - idempotency keys;
  - an atomic conditional seat update, so seats can never go below zero;
  - a version column on flights for optimistic concurrency;
  - explicit confirmation required for every passenger change.
- **Safety rules enforced in code:** nothing executes without approval; a stale plan can never be approved; the AI can never return an aircraft to service; every critical action is audited.
- **Before production:** HTTPS/TLS, rate limiting, token revocation, PBKDF2 iterations raised to current OWASP guidance, a secrets manager, and minimising personal data sent to the LLM.

### 5.9 Scalability and performance
- **Measured performance** on our development machine (template explanations):
  - full scenario planning: 0.3–0.9 s;
  - approve and execute for 44 passengers: about 1 s;
  - passenger response: about 50 ms;
  - live poll: median 92 ms.
- **Horizontal scaling:** stateless signed tokens and a stateless API; agents are pure functions, so disruptions can be planned in parallel.
- **Data scaling:** SQLAlchemy lets us move to PostgreSQL through `DB_URL`. Next steps are a message queue for ingestion, worker pools for planning, and WebSockets instead of polling.
- **Integration scaling:** the feed adapter boundary lets real sources replace AeroStream without changing the agents: weather reports, aircraft health monitoring, and reservation or departure-control systems.

### 5.10 Reliability and graceful degradation
- **No AI key or provider error:** template explanations and assistant answers are used.
- **Feed offline:** the poller reports the error on the admin page and retries every 10 s, and the rest of the app keeps working.
- **Concurrency:** SQLite in WAL mode with a 30 s busy timeout. A lock prevents a data reset during a poll.
- **Rollback:** a failed execution rolls back as a whole, so there are never partial plans.
- **Reproducibility:** a deterministic seed and a fixed simulation clock make every demo repeatable.

---

## 6. Validation and Results

### 6.1 Automated tests (26 passing)
- **Data:** seed integrity (references, capacity, no overlapping bookings, valid connections, no aircraft double-booking); determinism; Air-only dataset with families.
- **Security:** sign-in required; roles enforced; passengers isolated; wrong passwords rejected; admin creates staff users.
- **Detection:** potential vs. confirmed; single-spike suppression; three-signal correlation; connection arithmetic.
- **Recovery:**
  - all 5 scenarios produce at least 3 valid plans with exactly one recommendation;
  - stress-test and ripple-map data are present;
  - unsafe options are rejected for the right reasons;
  - priority passengers are protected;
  - families are kept together;
  - score weights sum to 1.
- **Decisions:** approve executes and creates offers; no re-planning after approval; cascading failures become new linked issues; plans refresh automatically before approval; reject and validated override work.
- **Passengers:** accept, reschedule and cancel with refund; a family answers as one party; confirmation required; no cross-passenger access.
- **Bookings:** atomic, idempotent; full flights and wrong owners rejected.
- **Maintenance:** the AI path cannot return an aircraft to service; an admin sign-off can.
- **Real time and languages:**
  - a live-feed weather alert reaches passengers in Tamil and closes when the weather clears;
  - a persistent sensor fault from the feed opens a confirmed, automatically planned disruption;
  - offer messages arrive in each passenger's language.
- **Degraded mode:** templates are used without an AI key; daily records and the assistant still work.

### 6.2 Scenario results (synthetic data, clean reset)

| Scenario | Candidates (valid) | Recommended plan | Resilience | Without a seat (naive → AI) | Delay, passenger-min (naive → AI) | Families split (naive → AI) |
|---|---|---|---|---|---|---|
| Storm at Chennai grounds AC101 | 8 (4) | Aircraft swap to AC123 | 95% | 2 → 0 | 12,460 → 1,770 | 3 → 0 |
| Hydraulic fault at Bengaluru | 8 (4) | Aircraft swap to AC123 | 80% | 40 → 0 | 38,295 → 2,365 | 3 → 0 |
| Bird strike at Mumbai | 7 (4) | Aircraft swap to AC121 | 95% | 0 → 0 | 12,235 → 1,350 | 0 → 0 |
| Avionics fault, ATR at Hyderabad | 6 (3) | Aircraft swap to AC124 (ATR) | 95% | 0 → 0 | 3,810 → 280 | 1 → 0 |
| Dense fog at Delhi | 3 (3) | Passenger rebooking | 100% | 0 → 0 | 640 → 640 | 0 → 0 |

In every scenario the recommended plan placed every priority passenger. Where the AI plan cost more than the naive one, it was because it flew a spare aircraft in to cut delay; that trade-off is shown to the controller.

---

## 7. Responsible AI, Safety and Compliance
- **Human oversight:** the controller approves every plan, and passengers approve every change to their own booking.
- **Explainability:**
  - score breakdowns and confidence;
  - stress-test results;
  - the reasons every rejected option failed;
  - plain-language AI explanations generated only from computed facts.
- **No hallucinated decisions:** the LLM cannot write data, and notifications use verified templates.
- **Fairness and inclusion:** an explicit, documented priority order for passengers who need help, families kept together, and three languages.
- **Accountability:** a complete audit trail. Approved decisions are never silently changed, and cascades are recorded as new, linked issues.
- **Privacy:** synthetic data only. Only the signed-in passenger's own trip facts are sent to the LLM for the assistant, and only when a key is configured.
- **Passenger rights:** the flow (timely information, an alternative flight or a full refund) follows the principles of India's DGCA Passenger Charter.
- **Crew legality:** duty limits are checked for every plan. Our limits are simplified and configurable; the full DGCA flight duty time rules are more detailed.

---

## 8. Limitations and Roadmap

**Current limitations**
- The data is synthetic, and the live feed is our own service with a real weather baseline, not a production airline data source.
- Crew modelling is simplified: duty time and standby substitution only, with no rest periods or pairings.
- The simulation clock is fixed for repeatable demos.
- It is a single-node deployment, using SQLite and polling.

**Roadmap**
1. Connect real feeds through the feed adapter: weather reports, aircraft health monitoring, and reservation and departure-control systems.
2. PostgreSQL, a message queue, WebSockets, and multi-hub data partitioning.
3. Full crew rules (rest, pairings, qualifications) and multi-day recovery.
4. Mobile app with push notifications; SMS and WhatsApp channels; voice support in regional languages.
5. Learning from past outcomes to tune scoring weights and stress-test probabilities.

---

## 9. Appendix A: Running the system and demo accounts

```powershell
pip install -r backend/requirements.txt
cd frontend; npm install; cd ..
python -m uvicorn feedsvc.server:app --port 8020     # live ops feed
python -m uvicorn backend.main:app --port 8010       # backend + agents
cd frontend; npx vite --port 5180                    # open http://localhost:5180
python -m pytest backend/tests -q                    # 26 tests
```

Put `GROQ_API_KEY=...` in `.env` to turn on AI explanations and the passenger assistant. See `.env.example` for the other settings.

| Role | Login |
|---|---|
| Admin | `admin` / `admin123` |
| Controller | `controller` / `control123` (also `controller2`) |
| Passenger | passenger ID + surname; passengers with a decision waiting are listed on the login page |

**Suggested demo (about 5 minutes):**
1. Sign in as controller, open **Walkthrough**, and press each step: start the Chennai storm, read the impact, compare plans, approve, show a passenger login, fail the replacement aircraft.
2. Sign in as that passenger, switch to Tamil, and accept or reschedule.
3. Sign in as admin to see live-feed status, daily records and fleet sign-off.

---

## 10. Appendix B: Key configuration values (`backend/config.py`)

| Setting | Value |
|---|---|
| Weather alert thresholds | rain ≥ 15 mm/h, gusts ≥ 50 km/h, visibility ≤ 2 km |
| Delay that confirms a disruption | ≥ 30 min |
| Sensor persistence / vibration limit | 3 consecutive readings / 7 mm/s |
| Correlation window | 180 min |
| Minimum connection time | 45 min |
| Crew duty limit / report buffer | 10 h / 0.75 h (simplified) |
| Aircraft swap time / minimum turnaround | 35 min / 45 min |
| Re-time delay for a cancelled flight | +90 min |
| Score weights | passenger impact 35%, delay 25%, cost 20%, operations 20% |
| Confidence weights | evidence 35%, data completeness 25%, safety margin 40% |
| Stress test | 60 runs; aircraft failure 6%; alternative flight cancelled 2% per flight; knock-on delay 35% per flight, mean 20 min |
| Live feed poll interval | 10 s |
| Weather alert window for passengers | flights departing or arriving within 6 h |
| Token lifetime | 12 h |
