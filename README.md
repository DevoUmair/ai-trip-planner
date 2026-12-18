# Believe It AI

The AI travel concierge for [Believe It Tours](https://www.believeittours.com/). It remembers each traveller's taste
(hotel class, budget, season, cabin, home airport), asks only for what it doesn't already know, and plans trips with a
manager / worker / reviewer / judge pipeline, human approval and prompt-injection defences. Final quotes stay with the
Believe It Tours team; plans can be sent to them on WhatsApp in one tap.

## Quick start
```
python -m venv .venv && .venv\Scripts\activate       # or: uv venv
pip install -r requirements.txt
copy .env.example .env                                # then fill in the keys (see comments inside)
uvicorn main:app --reload                             # UI: http://127.0.0.1:8000   API docs: /docs
pytest                                                # 54 tests, no network or keys needed
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the folder layout, flow, security model and known limits.
