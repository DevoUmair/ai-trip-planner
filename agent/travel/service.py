"""Runtime around the graph: start / resume with per-user thread ownership."""
from __future__ import annotations

import sqlite3
import uuid

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from agent.travel.builder import build_graph
from agent.travel.state import Deps


class PlannerService:
    """One thread per trip. Thread ids are `<user_id>:<uuid>` and re-verified on every resume."""

    def __init__(self, deps: Deps, checkpoint_path: str | None = None):
        path = checkpoint_path or deps.settings.db_path.replace(".db", "_checkpoints.db")
        self.checkpointer = SqliteSaver(sqlite3.connect(path, check_same_thread=False))
        self.graph = build_graph(deps, self.checkpointer)
        self.deps = deps
        self.progress: dict[tuple, list] = {}

    @staticmethod
    def _cfg(thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}

    def _run(self, payload, thread_id: str, key: tuple | None) -> None:
        """Run the graph, recording which agent starts and finishes so the UI can show real activity."""
        if key is None:
            self.graph.invoke(payload, self._cfg(thread_id))
            return
        while len(self.progress) >= 200:                         # bounded: oldest runs are forgotten
            self.progress.pop(next(iter(self.progress)), None)
        events: list[dict] = []
        self.progress[key] = events
        for chunk in self.graph.stream(payload, self._cfg(thread_id), stream_mode="tasks"):
            name = chunk.get("name")
            if name:
                events.append({"agent": name, "state": "done" if "result" in chunk or "error" in chunk else "running"})

    def activity(self, user_id: str, run_id: str) -> list[dict]:
        """Only the caller's own runs: the key includes their user id."""
        return list(self.progress.get((user_id, run_id), []))

    def start(self, user_id: str, message: str, persist: bool = True, run_id: str | None = None) -> dict:
        """persist=False (guests): nothing is read from or written to long-term memory."""
        thread_id = f"{user_id}:{uuid.uuid4().hex}"
        self._run({"user_id": user_id, "raw_input": message, "persist": persist, "ask_rounds": 0, "review_round": 0,
                   "judge_round": 0, "edit_rounds": 0}, thread_id, (user_id, run_id) if run_id else None)
        return self._outcome(thread_id)

    def resume(self, user_id: str, thread_id: str, value: dict, run_id: str | None = None) -> dict:
        if not thread_id.startswith(f"{user_id}:"):
            raise PermissionError("thread does not belong to this user")
        snap = self.graph.get_state(self._cfg(thread_id))
        if not snap.values or snap.values.get("user_id") != user_id:
            raise PermissionError("thread does not belong to this user")
        if not any(t.interrupts for t in snap.tasks):
            raise ValueError("thread is not waiting for input")
        self._run(Command(resume=value), thread_id, (user_id, run_id) if run_id else None)
        return self._outcome(thread_id)

    def _outcome(self, thread_id: str) -> dict:
        snap = self.graph.get_state(self._cfg(thread_id))
        pending = [i.value for t in snap.tasks for i in t.interrupts]
        if pending:
            return {"thread_id": thread_id, "status": "interrupted", "interrupt": pending[0]}
        v = snap.values
        return {"thread_id": thread_id, "status": v.get("status", "unknown"), "answer": v.get("answer", "")}
