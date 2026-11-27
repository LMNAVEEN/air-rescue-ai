# AIR-RESCUE AI - airline disruption recovery

## Start (3 terminals, from the project root)
```powershell
python -m uvicorn feedsvc.server:app --port 8020     # live ops feed (API-key protected)
python -m uvicorn backend.main:app --port 8010       # backend + agents (polls the feed every 10 s)
cd frontend; npx vite --port 5180                    # web app -> http://localhost:5180
```
Put your Groq key in `.env` (see `.env.example`) and restart the backend.

## Sign in
| Role | Login |
|---|---|
| Admin | `admin` / `admin123` |
| Controller | `controller` / `control123` (or `controller2`) |
| Passenger | passenger ID + surname (demo passengers are listed on the login page) |

## What each role does
- **Controller:** Dashboard (live weather, decision queue, network map, daily trends) -> Scenarios (5 selectable disruptions) -> disruption workspace (ripple map, 3+ AI plans with stress test, approve = execute) -> passenger responses. Walkthrough page = manual step-by-step tour.
- **Passenger:** My trips (accept the held seat / choose another flight / cancel for refund - families answer together), Alerts (real-time weather alerts and messages), Assistant (AI, answers in English / Tamil / Hindi).
- **Admin:** System (AI + live feed status, auto-incident switch, reset), Users, Fleet (maintenance sign-off), Daily records.

## Tests
`python -m pytest backend/tests -q`