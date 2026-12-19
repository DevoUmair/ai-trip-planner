"""Wires the stages into the LangGraph state machine.

 guard_input -> understand -> load_profile -> resolve --(missing?)--> ask_missing (HITL) -> resolve
 resolve -> scout (only if no/too-broad destination; HITL pick) -> manager -> [flight|hotel|places workers in parallel] -> budget_gate (fit to budget / HITL choice) -> synthesize -> reviewer
 reviewer --(issues, retries left)--> manager     (only the workers the reviewer blamed re-run)
 reviewer -> judge --(low score, retry left)--> synthesize
 judge -> media (licensed photos) -> output_guard -> approval (HITL) --(edit)--> manager | --(approve)--> memory_writer
"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agent.travel.nodes.delivery import make_delivery_nodes
from agent.travel.nodes.intake import make_intake_nodes
from agent.travel.nodes.planning import make_planning_nodes
from agent.travel.nodes.quality import make_quality_nodes
from agent.travel.nodes.scout import make_scout_nodes
from agent.travel.state import Deps, State


def build_graph(deps: Deps, checkpointer=None):
    intake, planning = make_intake_nodes(deps), make_planning_nodes(deps)
    quality, delivery = make_quality_nodes(deps), make_delivery_nodes(deps)

    g = StateGraph(State)
    for stage in (intake, make_scout_nodes(deps), planning, quality, delivery):
        for name, fn in stage["nodes"].items():
            g.add_node(name, fn)

    ends = {"end": END}
    g.add_edge(START, "guard_input")
    g.add_conditional_edges("guard_input", intake["routes"]["after_guard"], {"understand": "understand", **ends})
    g.add_conditional_edges("understand", intake["routes"]["after_understand"], {"load_profile": "load_profile", **ends})
    g.add_edge("load_profile", "resolve")
    g.add_conditional_edges("resolve", intake["routes"]["after_resolve"],
                            {"manager": "scout_destinations", "ask_missing": "ask_missing", "abort": "abort"})
    g.add_edge("scout_destinations", "choose_destination")
    g.add_edge("choose_destination", "manager")
    g.add_edge("ask_missing", "resolve")
    g.add_edge("abort", END)

    g.add_conditional_edges("manager", planning["routes"]["route_workers"],
                            ["flight_worker", "hotel_worker", "places_worker", "budget_gate"])
    for w in ("flight_worker", "hotel_worker", "places_worker"):
        g.add_edge(w, "budget_gate")
    g.add_edge("budget_gate", "synthesize")
    g.add_edge("synthesize", "reviewer")

    g.add_conditional_edges("reviewer", quality["routes"]["route_review"], ["manager", "judge"])
    g.add_conditional_edges("judge", quality["routes"]["route_judge"], ["synthesize", "media"])
    g.add_edge("media", "output_guard")

    g.add_conditional_edges("output_guard", delivery["routes"]["after_output_guard"],
                            {"approval": "approval", **ends})
    g.add_conditional_edges("approval", delivery["routes"]["route_approval"],
                            ["memory_writer", "manager", "approval", END])
    g.add_edge("memory_writer", END)
    return g.compile(checkpointer=checkpointer)
