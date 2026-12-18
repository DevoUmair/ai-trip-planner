"""
LangSmith Studio entrypoint.

Used by `langgraph.json` / `langgraph dev` to load the compiled travel agent graph.
"""
from env_loader import load_app_env

load_app_env()

from agent.agentic_workflow import GraphBuilder


def graph():
    """Return a compiled LangGraph for LangSmith Studio."""
    return GraphBuilder(model_provider="groq").build_graph()
