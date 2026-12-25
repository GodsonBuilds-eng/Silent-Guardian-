"""The agent loop as a LangGraph state machine.

                    +--> observe --> detect --> decide --+--> alert   --> END
    START --route-->|                                    +--> update  --> END
                    |                                    +--> monitor --> END
                    +--> verify --> END

* telemetry / tick events go through Observe -> Detect -> Decide -> Act
* reply events (WhatsApp replies) go to Verify

If LangGraph is not installed, ``MiniGraph`` runs the exact same nodes and
edges, so the demo always works.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, TypedDict

from silent_guardian.models import Assessment, Signal, Telemetry

try:
    from langgraph.graph import END, START, StateGraph

    HAVE_LANGGRAPH = True
except ImportError:  # pragma: no cover - exercised only without langgraph
    HAVE_LANGGRAPH = False
    START, END = "__start__", "__end__"
    StateGraph = None  # type: ignore[assignment]


class GuardianState(TypedDict, total=False):
    event: str                     # "telemetry" | "tick" | "reply"
    now: datetime
    telemetry: Telemetry | None
    sender: str
    text: str
    learning: bool                 # True while we do not yet know normal life
    recent: list[Telemetry]
    signals: list[Signal]
    assessment: Assessment
    decision: str
    incident_id: str | None
    actions: list[str]             # human-readable trace of what the agent did
    reply: str | None              # text to answer an inbound message with


Node = Callable[[GuardianState], dict[str, Any]]


class MiniGraph:
    """A ~30-line stand-in for langgraph.StateGraph (same API subset)."""

    def __init__(self, _schema: Any = None):
        self.nodes: dict[str, Node] = {}
        self.edges: dict[str, str] = {}
        self.cond: dict[str, tuple[Callable[[GuardianState], str], dict[str, str]]] = {}

    def add_node(self, name: str, fn: Node) -> None:
        self.nodes[name] = fn

    def add_edge(self, a: str, b: str) -> None:
        self.edges[a] = b

    def add_conditional_edges(self, a: str, router, mapping: dict[str, str]) -> None:
        self.cond[a] = (router, mapping)

    def compile(self) -> "MiniGraph":
        return self

    def invoke(self, state: GuardianState) -> GuardianState:
        state = dict(state)  # type: ignore[assignment]
        node = START
        while node != END:
            if node != START:
                state.update(self.nodes[node](state) or {})
            if node in self.cond:
                router, mapping = self.cond[node]
                node = mapping[router(state)]
            else:
                node = self.edges.get(node, END)
        return state


def build_graph(agent) -> Any:
    """Wire the agent's node methods into a compiled graph."""
    g = StateGraph(GuardianState) if HAVE_LANGGRAPH else MiniGraph(GuardianState)
    g.add_node("observe", agent.node_observe)
    g.add_node("detect", agent.node_detect)
    g.add_node("decide", agent.node_decide)
    g.add_node("alert", agent.node_alert)
    g.add_node("update", agent.node_update)
    g.add_node("monitor", agent.node_monitor)
    g.add_node("verify", agent.node_verify)

    g.add_conditional_edges(START, lambda s: "verify" if s.get("event") == "reply" else "observe",
                            {"verify": "verify", "observe": "observe"})
    g.add_conditional_edges("observe", lambda s: "end" if s.get("learning") else "detect",
                            {"end": END, "detect": "detect"})
    g.add_edge("detect", "decide")
    g.add_conditional_edges("decide", agent.route_after_decide,
                            {"alert": "alert", "update": "update", "monitor": "monitor"})
    for n in ("alert", "update", "monitor", "verify"):
        g.add_edge(n, END)
    return g.compile()
