# Believe It AI (Believe It Tours): architecture

Back to the [README](../README.md).

## System overview
![Believe It AI architecture](architecture.svg)

## Flow chart
Rendered by GitHub and any Mermaid-aware Markdown preview. Orange = human-in-the-loop pause, red = ends the run.

```mermaid
flowchart TD
    A([User message]) --> G[guard_input<br/>injection scan + length cap]
    G -->|blocked| X1([End: blocked]):::stop
    G --> U[understand<br/>LLM to TripRequest]
    U -->|out of scope or error| X2([End]):::stop
    U --> L[load_profile<br/>skipped for guests]
    L --> R[resolve<br/>request > explicit > inferred]
    R -->|fields missing| Q{{ask_missing<br/>ask ONLY the missing fields}}:::hitl
    Q -->|answers, max 3 rounds| R
    Q -->|too many rounds| X3([End: aborted]):::stop
    R -->|nothing missing| SC[scout_destinations<br/>only if no or too-broad destination]
    SC --> CD{{choose_destination<br/>pick 1 of 3}}:::hitl
    CD --> M[manager]
    M --> W1[flight worker]
    M --> W2[hotel worker]
    M --> W3[places worker]
    W1 --> BG[budget_gate<br/>fit trip to the stated budget]
    W2 --> BG
    W3 --> BG
    BG -->|levers fit it, or no budget| S[synthesize<br/>budget + structured itinerary]
    BG -->|cannot fit| BC{{budget_choice<br/>shorter trip / essentials / full plan}}:::hitl
    BC --> S
    S --> RV[reviewer<br/>deterministic + LLM]
    RV -->|issues, max 2 rounds| M
    RV -->|ok| J[judge<br/>separate model]
    J -->|low score, 1 rewrite| S
    J -->|pass| MD[media<br/>licensed photos]
    MD --> OG[output_guard<br/>canary, secrets, PII, URL allowlist]
    OG -->|leak| X4([End: blocked]):::stop
    OG --> AP{{approval<br/>approve / edit / reject}}:::hitl
    AP -->|edit| M
    AP -->|reject| X5([End]):::stop
    AP -->|approve| MW[memory_writer<br/>skipped for guests]
    MW --> Z([Plan delivered])

    classDef hitl fill:#fff7ed,stroke:#ea580c,color:#7c2d12;
    classDef stop fill:#fef2f2,stroke:#dc2626,color:#7f1d1d;
```

## Sequence: one planning request
```mermaid
sequenceDiagram
    actor U as Traveller
    participant UI as Browser UI
    participant API as FastAPI
    participant SVC as PlannerService
    participant G as LangGraph
    participant DB as SQLite
    participant EXT as Groq / Tavily / Commons
    U->>UI: "5 days trip for USA in summer"
    UI->>API: POST /chat (JWT)
    API->>API: auth, rate limit, thread ownership
    API->>SVC: start(user, message, persist)
    SVC->>G: run graph
    G->>DB: load profile (accounts only)
    G-->>SVC: interrupt: missing_info (airport, stars, budget, cabin)
    SVC-->>UI: questions for only those fields
    U->>UI: answers
    UI->>API: POST /resume
    API->>SVC: resume(thread, answers)
    SVC->>G: Command(resume)
    G->>EXT: workers search, LLM plans, photos
    G->>G: review, judge, output guard
    G-->>SVC: interrupt: approval (plan + structured data)
    SVC-->>UI: plan to approve, edit or reject
    U->>UI: approve
    UI->>API: POST /resume
    G->>DB: save trip and infer preferences (accounts only)
    API-->>UI: final plan
```

## Layout
```
main.py                     single entry point:  uvicorn main:app --reload
agent/travel/               the multi-agent pipeline (budget optimizer: workers/optimizer.py)
  state.py                  State, reducers, Deps (everything injectable)
  builder.py                wires the stages into the LangGraph
  service.py                start/resume runtime, per-user thread ownership
  formatting.py             final Markdown plan with provenance
  nodes/   intake.py        guard -> understand -> profile -> resolve -> ask ONLY missing (HITL)
           planning.py      manager + parallel worker fan-out + synthesis
           quality.py       reviewer loop + LLM-as-judge
           delivery.py      output guard -> approval (HITL) -> memory write
  workers/ flight hotel places budget itinerary media facts estimates common
  review/  reviewer.py (deterministic + LLM)   judge.py
api/                        app.py (factory + security headers) dependencies models wiring routes/{auth,chat,profile}
  static/                   index.html styles.css app.js  (strict CSP: no inline script/style)
schemas/                    preferences  trip  plan  review          (pydantic contracts)
memory/                     store.py (users, prefs, trips)  preferences.py (resolve / ask-only-missing)
security/                   injection  guardrails  auth
tools/                      flight_search_tool  web_search_tool  current_weather_tool  image_search_tool  serpapi_tool  resilience
utils/                      llm_client.py  weather_info.py
prompt_library/             travel_prompts.py (versioned)
config/                     settings.py
tests/travel/               134 tests, no network or API keys needed
```
Dependency direction: `api -> agent -> (memory, tools, security, schemas, prompt_library, utils, config)`. Nothing lower imports upward.

## Flow
```
guard_input -> understand -> load_profile -> resolve --missing?--> ask_missing (HITL) -> resolve
resolve -> manager -> flight | hotel | places workers (parallel) -> synthesize (budget + itinerary)
-> reviewer --issues--> manager (re-runs only the blamed workers, max 2 rounds)
-> judge --low score--> synthesize (1 rewrite) -> media (licensed photos) -> output_guard -> approval (HITL)
-> approve: memory_writer | edit: manager | reject: end
```

## Destination Scout
Runs after preferences are known, only when the destination is missing ("any country", or just a theme like safari), is a
very large country (offers regions) or has no airport. `scout_destinations` does the search and LLM call; `choose_destination`
only pauses for the human, so resuming never re-runs the model and the pick matches what was shown. Ideas without a real
airport are dropped; if the model gives nothing twice, a standard list is shown and labelled as such.

## Live agent activity
The UI sends a `run_id` with each request and polls `GET /progress/{run_id}`, filled from LangGraph's `tasks` stream.
Entries are keyed by user id and held in memory (single instance).

## Budget-first planning (evaluator-optimizer for money)
Only active when the user states a budget in their message ("under $2,000"); it is never asked for. The `budget_gate`
node (`agent/travel/nodes/planning.py`, maths in `agent/travel/workers/optimizer.py`) runs after the workers and before the
itinerary is written, so no LLM time is spent on a plan that won't fit.
- **Evaluator:** `compute_budget` (deterministic, no LLM arithmetic). **Optimizer:** cost levers applied one at a time:
  daily-spend tier, then hotel stars, then flight cabin. A lever that saves nothing is skipped (5 to 4 stars with the same hotel
  jumps to 3). Preferences the user stated in this message are locked and lowered last. The saved profile is never changed.
- **Fits:** the plan is delivered with a "how I fitted your budget" list and a budget meter.
- **Cannot fit:** the run pauses (HITL `budget_choice`) with three honest options: a shorter trip that fits, the same days with
  essentials only, or the full plan with the budget it really needs. Cutting days or exceeding the budget is never silent.
  A chosen over-budget plan is not fought by the reviewer. Choosing is a guest-friendly step too.
- Memory records the traveller's real taste (`resolved.budget_original`), not the budget tweaks, so learning is not polluted.
- A live price only counts for the cabin or hotel class it was searched for. When the optimizer lowers either, the search runs
  again. Daily spend, and any price without a live source, is labelled as an estimate.

## Personalisation: ask only what's missing
Priority: this message > explicit profile > inferred profile > ask. Core fields: home airport, hotel stars, budget
level, season, cabin. A fully-known user gets a plan with zero questions. A request value ("cheap trip") overrides the
profile for that trip only and is never saved. Inferred prefs need >= 2 approved trips and >= 60% agreement and never
overwrite explicit ones. Users can view, forget and delete everything (`/profile`).

## Photos (openly licensed, never generated)
Plans include destination, per-day and gallery photos (`tools/image_search_tool.py`, `agent/travel/workers/media.py`).
- **Wikimedia Commons** is the default source: free, **no API key**. Pexels is an optional second source, used only if
  `PEXELS_API_KEY` is set (Pexels has paused new keys). `IMAGES_ENABLED=false` turns photos off.
- No image generation and no scraping. Only JPEG landscape files >= 1000px with a clearly free licence are accepted:
  CC0, CC BY, CC BY-SA or public domain. NC/ND licences, files with usage `Restrictions`, non-free flags, maps, logos and
  portraits are skipped. If nothing qualifies, or a provider fails, that slot simply has no photo.
- CC BY / BY-SA require attribution, so every photo shows "Photo: <author> - <licence> - <provider>", each linked
  (author/licence to the Commons file page and the licence text). The footer lists the providers actually used.
- Commons search needs every word to match, so a 3+ word query is retried with trailing words dropped ("Sigiriya Sri Lanka" -> "Sigiriya").
- Hotels get **no** stock photos: a generic photo would misrepresent a specific property. Photos are labelled illustrative.
- Only place names are sent to the provider (never user data); requests carry a User-Agent naming the company site (`BRAND_URL`).
  Image/page URLs are validated to Wikimedia/Pexels hosts, alt text and names are HTML-stripped and sanitised, and the CSP allows
  `img-src` for `'self' data:`, `upload.wikimedia.org`, `thumb.wikimedia.org` and `images.pexels.com` only.
- Results are cached 24 h ("no result" too; transient errors are not). Relevance on Commons is uneven for lesser-known places.
  Long-term, swap in Believe It Tours' own photo library (same `image_search` interface): best quality and no attribution burden.
- The itinerary is structured (`DayPlan`: title, highlight, morning/afternoon/evening, meals, transport) so each day can carry a photo;
  it is rendered to Markdown for review, print and WhatsApp. The structured data is scrubbed by the same output guard as the Markdown.

## Accounts and guests
- **Registered user:** full personalisation: profile, learned preferences, trip history, `/profile` endpoints.
- **Guest** (`POST /auth/guest`, no signup): short-lived token (`tier=guest`, id `guest:<random>`, no row in `users`).
  Nothing is read from or written to long-term memory (`persist=False` in graph state), so every preference is asked
  each time, `/profile` returns 403, and approving a plan stores nothing. Guests have a stricter rate limit applied per
  token **and per IP** (a guest can mint new tokens), and new guest sessions are capped per IP per hour.
  `ALLOW_GUESTS=false` turns the feature off. Behind a reverse proxy run uvicorn with `--proxy-headers` so IP limits see real clients.

## Security
| Threat | Defence |
|---|---|
| Injection in user text | heuristic detector (NFKC, zero-width/homoglyph normalisation) blocks before any LLM call; same gate on answers and edit requests |
| Injection via web/tool data | sanitised at the tool boundary, fenced in `<untrusted_data>`; prompts declare fenced text is data |
| Injection becoming actions | workers emit Pydantic objects; no tool has side effects; booking not implemented |
| Prompt/secret leak | per-process canary in every system prompt; keys/JWT/PII redacted from output |
| Hallucinated links | output URLs not returned by a tool are removed |
| Memory poisoning | only validated structured fields, only after explicit approval |
| Cross-user access | user_id only from JWT; queries scoped by it; thread ids `user:uuid` re-verified (404 on mismatch) |
| Abuse | scrypt passwords, short-lived JWT, per-user rate limit, input caps, bounded loops |

## Run
```
cp .env.example .env          # fill keys
uvicorn main:app --reload     # UI at http://127.0.0.1:8000/   API docs at /docs
pytest
```

## Known limits
- **Live prices:** SerpApi (Google Flights / Hotels, `tools/serpapi_tool.py`) with results cached for 3 hours. Fallbacks:
  AviationStack schedules without fares, then labelled estimates; hotels fall back to web search + LLM extraction.
  A new plan uses about 2 searches of a metered monthly quota, plus more if the budget optimizer lowers the cabin or
  hotel class. SerpApi gets its data by scraping Google, so check its terms before commercial launch.
- Booking is not implemented. Season -> date mapping assumes the northern hemisphere unless a start date is given.
- Rate limiter and caches are in-process: use Redis/Postgres for multi-instance deployments.
