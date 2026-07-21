# WanderPlan — AI Trip Planner

An agentic travel planner that builds day-by-day itineraries with hotels, food, transport, attractions, weather, and budget estimates.

Built with **LangGraph**, **LangChain tools**, **FastAPI**, and an HTML frontend. Optional **LangSmith** tracing and **LangSmith Studio** for debugging.

---

## Features

- Day-by-day travel itineraries (tourist + off-beat options)
- Hotel, restaurant, and attraction suggestions with approximate costs
- Weather and expense / currency helpers via tools
- Clean web UI (no Streamlit required)
- Plans saved as Markdown under `output/`
- LangSmith tracing + Studio support

---

## Agent Graph

The travel agent is a LangGraph ReAct loop: the model can call tools, then return a final plan.

![WanderPlan LangGraph agent workflow](my_graph.png)

| Node | Role |
|------|------|
| `__start__` | Receives the user trip request |
| `agent` | LLM decides whether to call tools or finish |
| `tools` | Runs weather, places, calculator, currency tools |
| `__end__` | Returns the final Markdown travel plan |

Flow: **start → agent ⇄ tools → end**

---

## Project Structure

```text
ai-trip-planner/
├── main.py                 # FastAPI app (UI + /query API)
├── studio_graph.py         # LangSmith Studio entrypoint
├── langgraph.json          # Studio / langgraph dev config
├── streamlit_app.py        # Legacy Streamlit UI (optional)
├── my_graph.png            # Agent graph diagram
├── static/                 # HTML frontend
│   ├── index.html
│   ├── css/styles.css
│   └── js/app.js
├── agent/
│   └── agentic_workflow.py # LangGraph builder
├── tools/                  # Weather, places, expense, currency
├── utils/                  # Model loader, helpers, save_to_document
├── prompt_library/         # System prompt
├── config/config.yml       # LLM model names
├── output/                 # Generated trip plans (.md)
├── .env.name               # Env template (copy to .env)
└── requirements.txt
```

---

## Prerequisites

- Python **3.11+**
- API keys (see Environment below)

---

## Setup

### 1. Create a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment

```powershell
Copy-Item .env.name .env
```

Edit `.env` and fill in your keys:

```env
GROQ_API_KEY=your_groq_key
GOOGLE_API_KEY=
GPLACE_API_KEY=
TAVILY_API_KEY=
OPENWEATHERMAP_API_KEY=
EXCHANGE_RATE_API_KEY=
OPENAI_API_KEY=

# LangSmith (optional but recommended)
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your_langsmith_key
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_PROJECT=ai-trip-planner
```

Model names live in `config/config.yml` (default provider: **Groq**).

---

## Run the web app

```powershell
uvicorn main:app --reload --port 8000
```

Open: [http://localhost:8000](http://localhost:8000)

1. Enter a trip request (e.g. `Plan a 5-day trip to North Pakistan`)
2. Click **Plan my trip**
3. View the formatted itinerary in the UI

Plans are also written to `output/AI_Trip_Planner_*.md`.

### API

```http
POST /query
Content-Type: application/json

{ "query": "Plan a trip to Goa for 5 days" }
```

Response:

```json
{ "answer": "# Travel Plan ..." }
```

---

## LangSmith tracing

With `LANGSMITH_TRACING=true` and a valid `LANGSMITH_API_KEY`, every agent run is sent to [LangSmith](https://smith.langchain.com).

There you can inspect:

- Prompts and model responses
- Tool calls and tool results
- Latency and token usage
- Full graph traces for `wanderplan_travel_agent`

---

## LangSmith Studio

Debug the graph visually with the local Agent Server.

```powershell
langgraph dev
```

Then open Studio (URL is printed in the terminal), typically:

[https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024](https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024)

Config used by Studio:

- `langgraph.json` → points at `studio_graph.py:graph`
- Graph name: `travel_agent`

> Do **not** run `python studio_graph.py` directly. Use `langgraph dev`.

---

## Tools used by the agent

| Tool area | Purpose |
|-----------|---------|
| Weather | Forecast / conditions for destinations |
| Places | Attractions, hotels, restaurants (Google / Tavily) |
| Calculator | Expense totals and daily budgets |
| Currency | Convert costs between currencies |

---

## Example output

Generated plans look like:

- Day-by-day itinerary
- Hotels with approx. nightly cost
- Food, transport, attractions
- Budget breakdown + daily expense estimate
- Weather notes

See saved files in the `output/` folder.

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `ModuleNotFoundError: setuptools` | `pip install setuptools wheel` then reinstall requirements |
| `GROQ_API_KEY is not set` | Add the key to `.env` and restart the server |
| Empty / failed LangSmith traces | Set `LANGSMITH_API_KEY` and `LANGSMITH_TRACING=true` |
| Studio cannot connect | Run `langgraph dev`, use Chrome/Edge, or try `--tunnel` |
| Import errors after new venv | Re-run `pip install -r requirements.txt` from project root |

---

## License

For personal / learning use unless otherwise specified.
