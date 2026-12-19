# Believe It AI

The AI travel concierge for [Believe It Tours](https://www.believeittours.com/) (staging). It remembers each
traveller's taste (hotel class, budget, season, cabin, home airport), **asks only for what it doesn't already know**, and
plans trips with a manager / worker / reviewer / judge pipeline, human approval and prompt-injection defences. Final
quotes stay with the Believe It Tours team; plans can be sent to them on WhatsApp in one tap.

![Believe It AI architecture](docs/architecture.svg)

> Full architecture, flow charts, security model and known limits: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**

## The agents
| Agent | Job |
|---|---|
| Concierge | Reads the request (destination, days, interests, budget) behind an injection guard |
| Memory | Applies the saved or learned profile, so only missing preferences are asked |
| **Destination Scout** | When you say "any country" (or only "safari", or a very large country) proposes 3 places; you pick |
| Flight, Hotel, Places | Run in parallel: flights, stays located in the destination, attractions and weather |
| Budget optimizer | Deterministic cost levers to fit your budget, or options to choose from |
| Itinerary writer | Day-by-day plan built around your interests (in-person activities only) |
| Reviewer and Judge | Rule checks plus a separate model scoring the result; a very low score is shown as "not ready" |
| Photo agent | Openly licensed photos with author and licence |

## Screenshots
| | |
|---|---|
| ![Home](docs/screenshots/1-home.png) Home | ![Questions](docs/screenshots/2-only-missing-questions.png) Only the missing preferences are asked |
| ![Destination Scout](docs/screenshots/3-destination-scout.png) Destination Scout: "safari, any country" | ![Agents working](docs/screenshots/4-agents-working.png) Live agent activity (offline demo mode) |
| ![Budget options](docs/screenshots/5-budget-options.png) Budget can't fit: you choose | ![Plan](docs/screenshots/6-plan.png) The finished plan |

## What it does
- **Detailed day-by-day plan:** morning / afternoon / evening, meals and transport per day, hotels, flights, budget, weather.
- **Real, openly licensed photos:** from Wikimedia Commons (no API key). Never AI-generated, never scraped from Google.
  Every photo shows its author, licence and source link.
- **Budget-first:** say "under $2,000" and the plan is fitted to it. If it can't be, you choose between a shorter trip,
  essentials only, or the full plan with the budget it needs. Nothing is cut silently.
- **Preference-aware:** a returning user's stored or inferred preferences are used. A request such as "cheap trip" applies
  to that trip only. Only the missing fields are asked.
- **Guest mode:** use it without an account. Nothing is saved, so preferences are asked each time (but never the ones you
  already stated in your message).
- **Quality gates:** reviewer (max 2 retries), separate LLM-as-judge, output guardrails, then a human approves, edits or rejects.
- **Resumable:** graph state is checkpointed, so a plan paused for questions or approval continues where it stopped.

## Quick start
```powershell
python -m venv .venv ; .\.venv\Scripts\Activate.ps1      # or: uv venv
pip install -r requirements.txt
copy .env.example .env                                    # then fill in the keys
uvicorn main:app --reload                                 # UI: http://127.0.0.1:8000   API docs: /docs
pytest                                                    # 134 tests, no network or API keys needed
```

### Keys you need
| Variable | Needed? | Where to get it |
|---|---|---|
| `GROQ_API_KEY` | required | https://console.groq.com/keys (free tier) |
| `TAVILY_API_KEY` | required | https://app.tavily.com (free tier) |
| `JWT_SECRET` | required for stable logins | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `SERP_API_KEY` | optional (needed for live prices) | https://serpapi.com (Google Flights and Hotels; metered monthly quota) |
| `OPENWEATHERMAP_API_KEY` | optional | https://home.openweathermap.org/api_keys |
| `AVIATIONSTACK_API_KEY` | optional | https://aviationstack.com (schedules only, no fares) |
| `PEXELS_API_KEY` | optional | Pexels has paused new keys; photos work without it |

Every setting, with comments, is in [.env.example](.env.example). Never commit `.env`.

## How a request flows
1. **Intake:** input guard, understand the request, load the profile, ask only the missing preferences.
2. **Plan:** the manager fans out flight, hotel and places workers in parallel, then builds the budget and itinerary.
3. **Quality:** the reviewer checks the plan and the judge scores it. Only the workers that were blamed are re-run.
4. **Media:** licensed photos are attached to the destination, each day and a gallery.
5. **Delivery:** the output guard redacts leaks, then the user approves, edits or rejects. Approved trips feed memory.

The detailed flow chart (with the loops) is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#flow-chart).

## Project layout
```
main.py              entry point:  uvicorn main:app --reload
api/                 FastAPI app, routes (auth, chat, profile, brand), static UI
agent/travel/        LangGraph pipeline: nodes, workers, reviewer, judge
memory/              user store (SQLite) and ask-only-missing preference logic
security/            injection defence, guardrails, auth and rate limits
schemas/             Pydantic contracts
tools/               flight, web search, weather, image search, retry/cache
prompt_library/      prompts     config/  settings     utils/  LLM client
tests/travel/        test suite
docs/                architecture doc and diagram
```

## Status and limits
- Groq's free tier has per-minute and per-day token limits (roughly a handful of full plans a day); use a paid tier in production.
- A plan currently uses one arrival city for hotels, even when the days move between parks or towns. Multi-country routing is not built.
- Staging app. Booking is not implemented, and prices are indicative until the Believe It Tours team confirms them.
- Live flight fares and hotel prices come from SerpApi (`SERP_API_KEY`), at the time of the search. Without the key, or when the quota
  is used up, flight prices are labelled estimates and hotels come from web search. A new plan uses about 2 searches. SerpApi collects
  Google results by scraping, so check its terms before commercial launch.
- State and memory use SQLite under `data/`. For multi-instance or hosted deployments, move them to a shared database.
