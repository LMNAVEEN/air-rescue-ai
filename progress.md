# AIR-RESCUE AI: Progress Report and Submission Details

**Detect early. Analyze intelligently. Recover efficiently.**

AIR-RESCUE AI is an AI-assisted disruption recovery platform for airlines. It detects disruptions from a live operations feed and works out the impact. It prepares at least three safety-checked recovery plans, and a human controller approves one with a single click. Every affected passenger is then asked to confirm their new option, in English, Tamil or Hindi.

> **About the data.** All flight, passenger and crew data is synthetic. Live weather is seeded from real Open-Meteo observations. Every figure in this document comes from our own test runs on this dataset.

---

## Progress at a glance

| Area | Status |
|---|---|
| Live operations feed: a separate API service, protected by an API key, streaming weather, aircraft sensor and flight-status data every 10 s | Complete |
| Agents: detection, impact, recovery (with stress test), maintenance, notification | Complete |
| At least 3 validated plans per disruption, one recommended | Complete; checked for all 5 scenarios by automated tests |
| Approval executes the plan immediately, with no re-planning afterwards; a later failure becomes a new "cascading" issue | Complete |
| Passengers confirm: accept the held seat, choose another flight, or cancel for a full refund; families answer together | Complete |
| Priority-based seat allocation (disability, medical, unaccompanied minors, seniors, VIP, families) | Complete |
| Separate logins for admin, controller and passenger | Complete |
| English, Tamil and Hindi | Complete: passenger app and messages fully translated; staff menus translated |
| Generative AI (Groq) for plan explanations and a multilingual passenger assistant | Complete; active when `GROQ_API_KEY` is set in `.env`, with a safe template fallback otherwise |
| Real-time weather alerts to passengers | Complete |
| Daily records, audit log, dashboard charts | Complete |
| Automated tests | 26 passing |

**Size of the system:** 49 REST endpoints, 17 database tables, 14 screens and 5 selectable disruption scenarios. The code is about 3,800 lines of backend Python and 1,350 lines of React.

**Dataset:**
- 70 airline flights plus 36 partner-airline flights, across 10 airports with Chennai (MAA) as the hub.
- 24 aircraft, 4 of them spares, and 156 crew.
- 1,085 passengers holding 1,138 bookings, including 88 families travelling together.
- 14 days of daily-record history.

---

## 1. Impact / Potential Value of the Application

### The problem it addresses
One disruption, such as bad weather, a technical fault or a crew running out of duty hours, spreads through an airline's network:
- The grounded aircraft's later flights fail too.
- Connecting passengers miss their onward flights.
- Families get split across flights.
- Passengers who need assistance are often handled last.

Today, controllers coordinate recovery by phone and spreadsheet. Passengers get generic messages and no real choice.

### Value for airlines
- **Recovery options in under a second.** A full scenario takes 0.3–0.9 s on our machine. That covers detection, impact analysis, plan generation, safety validation and a 60-run stress test per plan. When AI explanations are on, each plan adds one short LLM call.
- **Less delay, often lower cost.** In our test runs, the recommended plan beat naive "first free seat" rebooking on every passenger measure (see the table below).
- **Crew legality protected automatically.** Duty-time limits are checked for every plan, and standby crew are swapped in where needed.
- **Better use of what the airline already has.** The system uses spare aircraft, including flying a spare in from the hub, partner-airline seats, and re-timing a cancelled flight.

### Value for passengers
- In every scenario, the recommended plan left **no passenger without an option**, split **no families**, and placed **every priority passenger**.
- **Choice instead of instruction.** Passengers accept the held seat, pick another flight, or cancel for a full refund. One answer covers the whole family.
- **Messages in the passenger's own language,** plus a multilingual AI assistant.
- **Real-time weather alerts** for passengers whose flights may be affected.

### Value for operations and compliance
- **Human control.** Nothing executes without a controller's approval.
- **Full audit trail** of every detection, decision, booking change and maintenance sign-off.
- **Transparent AI.** Each plan shows its score breakdown, confidence, pros and cons, and a stress-test result. Rejected options are listed with the exact rule they broke.
- **Passenger rights.** The flow supports obligations such as India's DGCA Passenger Charter: timely information, an alternative flight, or a full refund.

### Results from our test runs (synthetic data, clean reset)

| Scenario | Passengers affected | Left without a seat (naive → AI) | Total delay, passenger-minutes (naive → AI) | Families split (naive → AI) | Cost in model units (naive → AI) |
|---|---|---|---|---|---|
| Storm at Chennai grounds AC101 | 77 | 2 → **0** | 12,460 → **1,770** (−86%) | 3 → **0** | 12,555 → **6,943** (−45%) |
| Hydraulic fault at Bengaluru | 149 | 40 → **0** | 38,295 → **2,365** (−94%) | 3 → **0** | 27,854 → **10,241** (−63%) |
| Bird strike at Mumbai | 49 | 0 → 0 | 12,235 → **1,350** (−89%) | 0 → 0 | 8,939 → 12,688 (higher) |
| Avionics fault, ATR at Hyderabad | 36 | 0 → 0 | 3,810 → **280** (−93%) | 1 → **0** | 5,273 → 10,395 (higher) |
| Dense fog at Delhi cancels a flight | 18 | 0 → 0 | 640 → 640 | 0 → 0 | 1,360 → 1,360 |

The AI plan is sometimes more expensive because it flies a spare aircraft in to cut delay. The controller sees that trade-off on screen and can approve a cheaper plan instead.

### Who can use it
Airline operations control centres, regional carriers and airport operations teams. The planning engine is mode-agnostic: a rail mode was prototyped and then parked so this version could focus on airlines.

---

## 2. The Solution Proposed by our Team

### Overview
AIR-RESCUE AI is a multi-agent decision-support system with a human in control. Five specialised agents do the analytical work in deterministic Python: detection, impact, recovery, maintenance and notification. A generative AI model (Groq) explains the results in plain language and answers passengers' questions, but it never makes a decision. A controller approves the plan, and passengers confirm their own new option.

### How one disruption flows through the system
1. **Detect.** The live feed reports heavy rain at Chennai, FL101 delayed 45 minutes, and engine vibration on aircraft AC101 for three readings in a row. The detection agent correlates the three signals into one confirmed disruption with 97% confidence. AC101 is grounded, and a maintenance work order opens automatically.
2. **Assess.** The impact agent finds all four flights AC101 was due to fly today and the 77 passengers on them. It flags priority passengers, families, connections at risk, and a captain who would exceed the duty limit.
3. **Plan.** The recovery agent builds 8 candidate plans and rejects 4 unsafe ones. The reasons are spare too small, inspection due, and wrong aircraft type. It scores the remaining 4, stress-tests each against 60 random follow-on failures, and recommends one: fly spare AC123 with a standby captain. That plan scores 90.7/100 and is 95% resilient.
4. **Decide.** The controller compares the plans side by side and approves one. Approval executes the plan in a single transaction.
5. **Engage passengers.** The 44 passengers whose trip changes get a message in their own language with their new option. The others are on later flights that run on time with the spare aircraft. They accept, choose another flight, or cancel for a refund.
6. **Handle cascades.** If spare AC123 then fails, the earlier decision stands. A new, linked "cascading issue" is raised and planned without AC123.

### Solution highlights
- **Python decides, GenAI explains.** Every decision is reproducible and checkable. The LLM only explains, and the app works fully without it.
- **At least 3 validated plans per disruption,** with a recommendation, score, confidence, cost, delay, pros and cons, and the reasons any option was rejected.
- **Plan stress test (wow factor 1).** Each plan is replayed against 60 random follow-on failures to measure how robust it is, not just how good it looks.
- **Ripple map (wow factor 2).** Shows how one failure spreads through the network, and how much of that spread each approach contains.
- **Passenger-confirmed recovery.** Seats are held, and the passenger decides. Families are always handled as one party.
- **Priority-first allocation** for disability, medical needs, unaccompanied minors, seniors and VIPs, then families, then connecting passengers.
- **Real-time operation.** A live, API-key-protected feed is polled every 10 s, and agents react automatically. Weather alerts reach passengers immediately.
- **Five realistic recovery options:** aircraft swap (including flying a spare in from the hub), rebooking, partial recovery, re-timing a cancelled flight, and partner-airline (interline) rebooking.
- **Inclusive by design:** English, Tamil and Hindi.

### Key features by role
**Operations controller**
- **Dashboard:** live KPIs, a "Needs your decision" queue, a live weather grid for 10 airports, an animated network map, and daily trend charts.
- **Scenarios:** five realistic disruptions that can run at the same time.
- **Disruption workspace:**
  - a progress stepper;
  - KPIs (passengers, flights, delay, cost, detection confidence);
  - the ripple map;
  - plan cards with Approve & execute and Reject;
  - the AI-vs-naive comparison;
  - live passenger responses;
  - impact details and evidence.
- **Walkthrough:** a manual, step-by-step guided tour; nothing plays by itself.
- **Audit log:** every action, searchable.

**Passenger**
- **My trips:** bookings and status, plus an action card with three choices and a confirmation step.
- **Alerts:** weather alerts, disruption messages and confirmations, in the passenger's language.
- **Assistant:** an AI chat that explains the passenger's own trip in English, Tamil or Hindi.

**Administrator**
- **System:**
  - AI model status, with a connection test;
  - live-feed status and throughput;
  - an automatic-incidents switch;
  - data reset.
- **Users:** create staff accounts; passenger directory.
- **Fleet:** grounded aircraft with their work orders, and maintenance sign-off to return an aircraft to service.
- **Daily records:** day-by-day operating history stored in the database.

---

## 3. Technologies Used

| Layer | Technology | Why we chose it |
|---|---|---|
| Frontend | React 18, Vite 5, React Router 6 | Fast single-page app with role-based routing |
| UI styling | Tailwind CSS 3 | Consistent, clean, professional design system |
| Charts and visuals | Recharts 2; custom SVG for the network map and ripple map | Interactive charts; fully custom animated visuals |
| Backend API | Python 3.12, FastAPI, Uvicorn | High-performance async API with automatic OpenAPI docs |
| Data validation | Pydantic v2 | Typed request, response and agent schemas |
| Database / ORM | SQLite in WAL mode, SQLAlchemy 2 | Zero-setup relational store with safe concurrent writes; switchable to PostgreSQL through `DB_URL` |
| Live data | AeroStream Live Ops Feed: our own FastAPI microservice, protected by an API key | Stand-in for an airline's real-time data provider |
| Real weather | Open-Meteo API | Real current conditions for all 10 airports, used as the feed's baseline |
| Generative AI | Groq API with `llama-3.3-70b-versatile`; Gemini supported as a fallback | Fast, low-latency LLM for explanations and the multilingual assistant |
| Security | PBKDF2-HMAC-SHA256 password hashing; HMAC-SHA256 signed tokens | Uses only the standard library, no extra dependencies |
| Testing | pytest, FastAPI TestClient | 26 end-to-end and unit tests |
| Configuration | `.env` files with python-dotenv; central `config.py` | Secrets kept out of code; every threshold tunable in one place |

---

## 4. Gen AI Tool Utilization

### Inside the product
We use one provider abstraction (`llm_client`). It tries **Groq** first (`llama-3.3-70b-versatile`), then **Gemini**, then built-in **templates**.

1. **Plan explanations for controllers.** The model receives the computed facts for each plan as JSON: metrics, score breakdown, crew status, pros and cons, stress-test result, and the naive baseline. It writes a short explanation of the trade-offs. Settings: temperature 0.2, 220 tokens, 8 s timeout.
2. **Multilingual passenger assistant.** It answers questions about the passenger's own trip in English, Tamil or Hindi. The input is limited to that passenger's bookings and pending decisions. Settings: temperature 0.3, 300 tokens, at most 4 sentences.
3. **Connection test.** The admin System page has a one-click check that the AI provider is reachable.

### Guardrails
- **The model never decides.** Detection, validation, seat allocation, scoring and the stress test are all deterministic Python. The model has no write access to anything.
- **Grounded prompts.** The system prompt says: "Use ONLY the numbers and facts in the supplied JSON. Do not invent numbers, flights, or passengers."
- **The assistant cannot change bookings.** It points the passenger to the Accept, Choose another flight and Cancel buttons, which require explicit confirmation.
- **Passenger notifications use deterministic templates** in all three languages, so the facts in them, such as flight numbers and times, can never be wrong.
- **Graceful degradation.** With no key, a timeout or a provider error, a template answer is used and the app keeps working. Each plan card shows whether its text came from Groq or a template.

### During development
We used **Claude Code** (Anthropic) as an AI pair-programmer. It helped with:
- scaffolding, backend and frontend code generation, and refactoring;
- writing the automated tests and debugging failures;
- checking the UI through headless screenshots.

We reviewed every change and verified it with the 26-test suite and manual end-to-end runs.

---

## 5. System Architecture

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

The system has three running services:
- **Web client** (port 5180): the React app for all three roles.
- **Backend API** (port 8010): the agents, the orchestrator and a background thread that reads the live feed.
- **AeroStream Live Ops Feed** (port 8020): streams operational data and requires an API key.

The backend stores everything in SQLite. It calls Groq only to explain decisions, and the feed uses Open-Meteo for real weather baselines.

---

## 6. Functionalities and System Design

### Functionalities
- **Monitoring:** weather, aircraft telemetry (engine vibration, hydraulic temperature) and flight status every 10 s. Readings are stored in the database.
- **Detection:** validates each event and checks thresholds (rain ≥ 15 mm/h, gusts ≥ 50 km/h, visibility ≤ 2 km, delay ≥ 30 min). A sensor fault must persist over 3 consecutive readings. Events are correlated by airport within a 180-minute window. Weather alone gives a POTENTIAL disruption; an operational or aircraft signal makes it CONFIRMED.
- **Impact analysis:**
  - every flight in the grounded aircraft's rotation, and the passengers on them;
  - priority passengers, families, and connections at risk (45-minute minimum connection time);
  - crew duty-time projection.
- **Recovery planning:** five types of option, safety validation, scoring, confidence, the stress test, and an AI explanation. Results include a comparison against a naive baseline.
- **Approval and execution:** approve, reject or override. Approval executes immediately in one database transaction.
- **Passenger engagement:**
  - seats held on the new flight;
  - personalised messages in the passenger's language;
  - accept, reschedule or cancel-with-refund, with families handled as one party;
  - real-time weather alerts.
- **Maintenance:** work orders are created automatically. A grounded aircraft returns to service only after an authorised maintenance sign-off.
- **Cascades:** a failure of an asset placed by an executed plan opens a new, linked disruption.
- **Reporting:** dashboard KPIs and charts, daily records and a full audit log.

### Key design decisions
- **Single writer for bookings.** Only `booking_service` changes bookings. Each change runs in one transaction with an idempotency key, an atomic conditional seat update, and connection checks.
- **Assumption fingerprints.** Each plan stores a hash of what it depends on: the aircraft and its assigned flights, the target flights, seats on alternative flights, standby crew, and the disruption itself. If any of these change before approval, the plan is refreshed automatically and approving the old version is blocked.
- **Approval is final.** Approved plans are never re-planned. New problems become new, linked issues, which keeps accountability clear.
- **Reproducible.** The seed is deterministic (`SIM_SEED=42`), the simulation clock is fixed, and all thresholds and weights live in `config.py`.

### Recovery engine
- **Options:**
  - A) Aircraft reassignment: a spare aircraft, flown in from its base if needed.
  - B) Passenger rebooking on our own flights.
  - C) Partial recovery: a smaller spare, with the overflow rebooked.
  - D) Re-time a cancelled flight by +90 minutes.
  - E) Rebook with the partner airline.
- **Validation (an option is rejected if any check fails):**
  - aircraft available and not double-booked;
  - maintenance status OK;
  - aircraft type compatible;
  - enough seats;
  - positioning time included;
  - crew within duty limits, with standby substitution where possible;
  - connections checked and cost estimated.
- **Score (0–100):**
  - passenger impact 35%;
  - delay reduction 25%;
  - cost efficiency 20%;
  - operational feasibility 20%.
- **Confidence:** 35% evidence quality, 25% data completeness and 40% safety margin (crew duty and seats).
- **Seat allocation:** passengers are placed in priority order: disability and medical, unaccompanied minors, seniors, VIP, families as one unit, connecting passengers, then everyone else. Each gets the earliest-arriving flight that keeps their connection.

---

## 7. Functional Architecture

| Functional module | Input | Output | Actor |
|---|---|---|---|
| Live monitoring | Feed: weather, telemetry, flight status | Stored readings; events | System (every 10 s) |
| Detection | Events | Potential or confirmed disruption, severity, confidence, evidence | Detection agent |
| Weather alerting | Abnormal weather reading | Passenger weather alerts; alert closes when weather clears | Detection + Notification agents |
| Impact analysis | Confirmed disruption | Flights, passengers, priority, families, connections, crew warnings | Impact agent |
| Recovery planning | Impact report, fleet, crew, seats | ≥3 validated, scored, stress-tested plans; rejected options with reasons | Recovery agent (+ GenAI explanation) |
| Decision | Plans | Approve, reject or override | Controller |
| Execution | Approved plan | Aircraft, crew and flight updates; seat holds; offers; audit | Orchestrator |
| Passenger engagement | Offers | Multilingual messages; accept, reschedule or cancel | Passenger + Notification agent + booking service |
| Maintenance | Persistent sensor fault | Work order; aircraft grounded; sign-off returns it to service | Maintenance agent + Admin |
| Reporting and governance | All of the above | Dashboard, daily records, audit log | Controller, Admin |

**Who can do what:**
- **Admin:** everything a controller can do, plus users, fleet sign-off, system settings and data reset.
- **Controller:** dashboard, scenarios, disruptions, decisions and the audit log.
- **Passenger:** only their own trips, offers, alerts and assistant.

---

## 8. Technical Architecture

- **Layering in the backend:**
  - API routers, using Pydantic schemas and role guards;
  - the orchestrator (`workflow.py`), which handles the state machine, persistence, staleness, cascades and execution;
  - agents, which are pure functions over typed input and output;
  - services (booking, auth, asset, crew, weather, audit, LLM client);
  - SQLAlchemy models.
- **Real-time ingestion:** a background daemon thread polls the feed every 10 s, using the API key in the `X-API-Key` header. A lock stops a data reset from running in the middle of a poll. SQLite runs in WAL mode with a 30 s busy timeout, so the poller and web requests can write safely at the same time.
- **API conventions:**
  - REST/JSON with OpenAPI documentation at `/docs`;
  - one error format, `{code, message, details}`;
  - 401 when not signed in, 403 when the role is wrong.
- **Authentication:** signed bearer tokens that expire after 12 h. Staff sign in with a username and password; passengers with their passenger ID and surname.
- **Frontend:** a React single-page app with routes per role. It polls every 3–5 s for live updates and shows toast notifications for new events. Vite proxies `/api` to the backend.
- **Data:** 17 tables, covering flights, partner flights, passengers, bookings, crew, aircraft, sensor readings, events, disruptions, impact reports, recovery plans, passenger offers, notifications, work orders, weather readings, daily records, users and the audit log.
- **Configuration:** `.env` holds the keys and URLs; `config.py` holds the thresholds, weights and costs.
- **Quality:** 26 automated tests.

---

## 9. Innovation and Creativity

1. **Plan stress test.** Most recovery tools rate a plan on its best-case outcome. We replay every plan against 60 random follow-on failures:
   - the replacement aircraft fails;
   - an alternative flight is cancelled;
   - knock-on delays break connections;
   - crew run out of duty hours.

   The result is a resilience score and the plan's weakest point, so the controller can pick the plan that holds up, not just the one that looks best.
2. **Ripple map.** An animated map of how one failure spreads: grounded aircraft, then the flights it was due to fly, then connecting flights, then people. You can switch between No action, Naive rebooking and the AI plan to see how much each one contains.
3. **Decision integrity by design.** Plans carry an assumption fingerprint and refresh themselves before approval if the world changes. After approval the decision is final, and any new problem becomes a linked cascading issue.
4. **Passenger-confirmed recovery.** Seats are held and passengers choose. Families answer as one party, and priority passengers are served first.
5. **Multi-signal detection.** Weather, operational and sensor signals are correlated. Sensor faults must persist, which avoids false alarms. Potential and confirmed disruptions are kept separate.
6. **Trustworthy GenAI pattern: Python decides, GenAI explains.** No hallucinated decisions, and full offline operation.
7. **Real airline recovery levers in one engine:** ferrying a spare from the hub, re-timing a cancelled flight, interline rebooking, and standby crew substitution.
8. **Inclusion:** notifications and the assistant in Tamil, Hindi and English.

---

## 10. Scalability, Performance and Security

### Performance
Measured on our development machine (Windows 10, Python 3.12, SQLite), with template explanations:

| Operation | Time |
|---|---|
| Full scenario: detection, impact, plans, validation, 60-run stress test per plan | 0.3–0.9 s |
| Approve and execute (44 passengers: offers, seat holds, 88 notifications) | about 1.0 s |
| Passenger accepts an offer | about 50 ms |
| Dashboard summary / disruption list | about 50 ms |
| Live-feed poll (10 airports, 24 aircraft, upcoming flights; ~58 readings stored) | median 92 ms, max 330 ms |
| Full data reset and seed (1,000+ passengers) | about 1.1 s |

With Groq enabled, each plan adds one short LLM call. It has an 8 s timeout and falls back to a template.

### Scalability (already in the design)
- **Stateless API with signed tokens,** so it scales horizontally behind a load balancer.
- **Agents are pure functions,** so different disruptions can be planned in parallel.
- **Database-agnostic ORM:** moving to PostgreSQL is a change to `DB_URL`.
- **Feed adapter boundary:** the live feed can be replaced by real sources, such as weather reports, aircraft health monitoring and the airline's reservation system, without changing the agents.

**Next steps for scale:**
- PostgreSQL;
- a message queue (Kafka or Redis) for event ingestion;
- worker pools for planning;
- WebSockets or server-sent events instead of polling;
- multi-hub data partitioning.

### Security
**Implemented**
- **Role-based access control on every endpoint.** Passengers can only access their own data; tests verify the 401 and 403 responses.
- **Password storage:** PBKDF2-HMAC-SHA256 with a random salt per password and constant-time comparison.
- **Signed tokens:** HMAC-SHA256, expiring after 12 h.
- **API key on the live feed:** requests without it get 401.
- **Secrets in `.env`,** which is excluded from git by `.gitignore`.
- **Input validation** with Pydantic, and uniform error messages with no stack traces.
- **Booking safety:**
  - explicit confirmation is required;
  - idempotency keys prevent double changes;
  - an atomic conditional seat update prevents overbooking;
  - each change is all-or-nothing, with rollback.
- **Full audit trail.** The AI path can never return an aircraft to service.

**Before production**
- HTTPS everywhere;
- rate limiting;
- token refresh and revocation;
- PBKDF2 iterations raised to the current OWASP guidance;
- a secrets manager;
- minimising and anonymising personal data sent to the LLM.

---

## 11. Best Practices and Industry Standards Followed

**Airline operations**
- **Minimum connection time:** connections are checked against a 45-minute minimum.
- **Crew duty limits:** checked for every plan, with standby crew substitution. Our limits are simplified and configurable; real rules such as DGCA's flight duty time limitations (FDTL) are more detailed.
- **The three standard layers of airline recovery:** aircraft (tail swap, ferry, re-time), crew (standby substitution) and passengers (rebooking, interline).
- **Special-assistance priorities** in the spirit of IATA's categories for passengers with reduced mobility, medical cases and unaccompanied minors.
- **Passenger-rights flow** in line with India's DGCA Passenger Charter: information, an alternative flight or a full refund.

**Software engineering**
- Layered architecture, with typed schemas for every agent input and output.
- REST with OpenAPI documentation.
- A single-writer pattern for bookings.
- ACID transactions, idempotency keys, and optimistic concurrency through a version column.
- Configuration in environment variables (12-factor style), with no magic numbers in the agents.
- A deterministic seed for reproducible demos.
- Automated tests and a complete audit trail.

**Responsible AI**
- **Human in the loop:** nothing executes without approval.
- **Explainability:** score breakdowns, confidence, reasons for every rejected option, and AI-written explanations.
- **Grounded LLM prompts,** with no LLM write access and graceful degradation.

**Accessibility and inclusion**
- Chart colours checked with a colour-blind-safety validator, and every status colour paired with a text label.
- Three languages.
- Plain-language UI text.

---

## 12. User Experience

- **Clean and professional.** White surfaces, one blue accent, no clutter. Colour is used only for meaning: green means done, amber needs attention, red is a problem.
- **One clear path per role.** A controller works from the "Needs your decision" queue to one disruption workspace. A progress stepper there shows the stages: Detected, Impact assessed, Plans ready, Approved & executed, Passengers answering.
- **Decisions made easy.** Plan cards show the score, confidence, passengers placed, delay, cost, families, pros and cons, and the stress test. "Approve & execute" asks for confirmation.
- **Live without noise.** Small toast cards announce new disruptions, weather alerts, executions and passenger replies. The live weather grid and network map update by themselves.
- **Interactive visuals.** The network map has moving flights, hover details, airport drill-down and a time slider. The ripple map has three views.
- **A walkthrough that waits for you.** It is a manual, step-by-step tour; every action happens only when you press it.
- **Passenger-friendly.** One action card with three big choices and a confirmation step. Family size is shown, and the whole experience is available in Tamil, Hindi or English.
- **Easy for judges to try.** The login page lists clickable demo accounts for every role, including passengers who have a decision waiting.

---

## How to run and demo accounts
```powershell
python -m uvicorn feedsvc.server:app --port 8020     # live ops feed
python -m uvicorn backend.main:app --port 8010       # backend + agents
cd frontend; npx vite --port 5180                    # open http://localhost:5180
```
Put `GROQ_API_KEY=...` in `.env` to turn on AI explanations and the assistant.

| Role | Login |
|---|---|
| Admin | `admin` / `admin123` |
| Controller | `controller` / `control123` |
| Passenger | passenger ID + surname (shown on the login page) |

## Roadmap
- Connect real data sources (weather reports, aircraft health monitoring, reservation and departure-control systems) through the feed adapter.
- PostgreSQL, a message queue and WebSockets for multi-hub scale.
- Fuller crew-rostering rules, such as rest periods and pairings.
- Mobile app with push notifications and SMS/WhatsApp integration.
- Voice support in regional languages for passengers.
