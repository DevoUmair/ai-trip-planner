# Believe It AI

The AI travel concierge for [Believe It Tours](https://www.believeittours.com/) (staging). It remembers each
traveller's taste (hotel class, budget, season, cabin, home airport), **asks only for what it doesn't already know**, and
plans trips with a manager / worker / reviewer / judge pipeline, human approval and prompt-injection defences. Final
quotes stay with the Believe It Tours team; plans can be sent to them on WhatsApp in one tap.

![Believe It AI architecture](docs/architecture.svg)

> Full architecture, flow charts, security model and known limits: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**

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
pytest                                                    # 98 tests, no network or API keys needed
```

### Keys you need
| Variable | Needed? | Where to get it |
|---|---|---|
| `GROQ_API_KEY` | required | https://console.groq.com/keys (free tier) |
| `TAVILY_API_KEY` | required | https://app.tavily.com (free tier) |
| `JWT_SECRET` | required for stable logins | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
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
- Staging app. Booking is not implemented, and prices are indicative until the Believe It Tours team confirms them.
- Amadeus Self-Service was shut down on 17 Jul 2026, so flight fares are clearly labelled estimates until a fares provider is plugged in
  (`tools/flight_search_tool.py`).
- State and memory use SQLite under `data/`. For multi-instance or hosted deployments, move them to a shared database.
