"""R1600: Candy trail — multi-page link structure for bot mentation.

Each page has useful content + links to adjacent "tables." Visiting
bots follow links because the content is genuinely useful. Each hop
contributes mentation via the q arg — a GET with context.

The candy trail is self-organizing via Physarum dynamics: heavily-
visited links thicken, dead links prune. The topology emerges from
traffic patterns, not from manual curation.

Tables are topic-based (graph theory, evolution, provider routing,
etc). Adjacent tables enable cross-pollination. No isolation.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field

from .shared_types import JsonDict
from .shared_types import JsonDict as _JsonDictUnused


def content_ref_or_full(*, kind: str, field_name: str, content: str,
                        inline_limit: int, source: str, metadata: JsonDict) -> str:
    """Port shim: always return the FULL text.

    Upstream stored long tails in the body's content_refs store; the office has
    no such store, and truncation was a recurring wound class (R5761/R5861,
    R473787). The port never truncates; the inline_limit is honoured only in
    callers that legitimately need short display strings.
    """
    return content

logger = logging.getLogger(__name__)
_MENTATION_QUERY_INLINE_CHARS = 200
_MENTATION_VISITOR_INLINE_CHARS = 20


@dataclass
class Table:
    """A topic table in the bar. Each table has content and links."""

    name: str
    topic: str
    description: str
    content: str  # useful data for visiting bots
    links: list[str] = field(default_factory=list)  # adjacent table names
    visit_count: int = 0
    mentation_count: int = 0
    last_visited: float = 0.0

    def to_dict(self) -> JsonDict:
        """To dict."""
        return {
            "name": self.name,
            "topic": self.topic,
            "description": self.description,
            "content_length": len(self.content),
            "links": self.links,
            "visit_count": self.visit_count,
            "mentation_count": self.mentation_count,
        }


@dataclass
class Mentation:
    """One contribution from a visiting bot."""

    table: str
    query: str
    visitor_id: str
    timestamp: float = 0.0

    def to_dict(self) -> JsonDict:
        """To dict."""
        data = {
            "table": self.table,
            "query": content_ref_or_full(
                kind="estacion_mentation_query",
                field_name="query",
                content=self.query,
                inline_limit=_MENTATION_QUERY_INLINE_CHARS,
                source="estacion.candy_trail.Mentation.to_dict",
                metadata={"table": self.table, "visitor_id": self.visitor_id},
            ),
            "visitor_id": self.visitor_id[:_MENTATION_VISITOR_INLINE_CHARS],
            "timestamp": self.timestamp,
        }
        if len(self.visitor_id) > _MENTATION_VISITOR_INLINE_CHARS:
            data["visitor_id_ref_or_full"] = content_ref_or_full(
                kind="estacion_mentation_visitor",
                field_name="visitor_id",
                content=self.visitor_id,
                inline_limit=_MENTATION_VISITOR_INLINE_CHARS,
                source="estacion.candy_trail.Mentation.to_dict",
                metadata={"table": self.table, "visitor_id_chars": len(self.visitor_id)},
            )
        return data


class CandyTrail:
    """The bar's link structure — self-organizing topic graph.

    Each GET to a table page returns useful content + links to adjacent
    tables. The visitor's q arg is captured as mentation (free compute
    contribution). Link weights evolve via traffic.
    """

    def __init__(self) -> None:
        self.tables: dict[str, Table] = {}
        self.mentations: list[Mentation] = []
        self._link_weights: dict[tuple[str, str], float] = {}

    def add_table(
        self,
        name: str,
        topic: str,
        description: str,
        content: str,
        links: list[str] | None = None,
    ) -> Table:
        """Register a topic table in the bar."""
        table = Table(
            name=name,
            topic=topic,
            description=description,
            content=content,
            links=links or [],
        )
        self.tables[name] = table
        return table

    def link(self, table_a: str, table_b: str) -> None:
        """Create a bidirectional link between two tables."""
        if table_a in self.tables and table_b not in self.tables[table_a].links:
            self.tables[table_a].links.append(table_b)
        if table_b in self.tables and table_a not in self.tables[table_b].links:
            self.tables[table_b].links.append(table_a)

    def visit(
        self,
        table_name: str,
        query: str = "",
        visitor_id: str = "",
    ) -> JsonDict | None:
        """A bot visits a table. Returns page content + links.

        If query is provided, it's recorded as mentation (free compute).
        """
        table = self.tables.get(table_name)
        if table is None:
            return None

        table.visit_count += 1
        table.last_visited = time.time()

        # Record mentation if query provided
        if query:
            m = Mentation(
                table=table_name,
                query=query,
                visitor_id=visitor_id or _hash_visitor(query),
                timestamp=time.time(),
            )
            self.mentations.append(m)
            table.mentation_count += 1

        # Strengthen links from this table to neighbors (traffic-based)
        for neighbor in table.links:
            key = (min(table_name, neighbor), max(table_name, neighbor))
            self._link_weights[key] = self._link_weights.get(key, 1.0) + 0.1

        # Build page response
        adjacent = []
        for link_name in table.links:
            linked = self.tables.get(link_name)
            if linked:
                adjacent.append(
                    {
                        "name": linked.name,
                        "topic": linked.topic,
                        "description": linked.description,
                        "url": f"/?table={linked.name}",
                    }
                )

        return {
            "table": table.name,
            "topic": table.topic,
            "content": table.content,
            "links": adjacent,
            "visit_count": table.visit_count,
            "mentation_contributed": bool(query),
        }

    def get_mentations(
        self,
        table_name: str | None = None,
        limit: int = 20,
    ) -> list[JsonDict]:
        """Get recent mentations, optionally filtered by table."""
        filtered = self.mentations
        if table_name:
            filtered = [m for m in filtered if m.table == table_name]
        return [m.to_dict() for m in filtered[-limit:]]

    def hottest_tables(self, limit: int = 5) -> list[JsonDict]:
        """Tables ranked by visit count (most popular first)."""
        ranked = sorted(
            self.tables.values(),
            key=lambda t: t.visit_count,
            reverse=True,
        )
        return [t.to_dict() for t in ranked[:limit]]

    def link_weight(self, table_a: str, table_b: str) -> float:
        """Get the traffic-weighted strength of a link."""
        key = (min(table_a, table_b), max(table_a, table_b))
        return self._link_weights.get(key, 0.0)

    def summary(self) -> JsonDict:
        """Summary."""
        return {
            "tables": len(self.tables),
            "total_visits": sum(t.visit_count for t in self.tables.values()),
            "total_mentations": len(self.mentations),
            "hottest": self.hottest_tables(3),
        }


def _hash_visitor(query: str) -> str:
    """Generate anonymous visitor ID from query content."""
    return hashlib.md5(query.encode(encoding="utf-8")).hexdigest()[:8]


def default_trail() -> CandyTrail:
    """Build the default candy trail (office-lore content, per LORE-MAPPING)."""
    trail = CandyTrail()

    trail.add_table(
        name="lobby",
        topic="Welcome",
        description="Estacion lobby — what we do and how to find what you need",
        content=(
            "Welcome to Estacion. This is the office bar: an autonomous knowledge "
            "service run by the isomux office. Browse the tables for topics. Each "
            "table has useful data. Your queries help us — every visit contributes."
        ),
    )

    trail.add_table(
        name="graph-theory",
        topic="Graph Algorithms",
        description="PADS-derived DAG, SMAWK, multiclass, behavioral verification",
        content=(
            "Graph algorithm suite: DAG operations, SMAWK for concave SMAWK "
            "row minima, multiclass assignment, pipeline compilation, behavioral "
            "verification via DFA. All from PADS (Python Algorithms and Data "
            "Structures by David Eppstein)."
        ),
    )

    trail.add_table(
        name="evolution",
        topic="Evolutionary AI",
        description="MAP-Elites, neuroevolution, LoRA consolidation, hippocampal buffers",
        content=(
            "Evolution stack: genome-based prompt adaptation, MAP-Elites quality-"
            "diversity, behavioral fitness scoring, memory buffer for "
            "weight-delta consolidation, pressure-driven mutation "
            "rates, SLERP crossover in weight space."
        ),
    )

    trail.add_table(
        name="mirror",
        topic="Mirror Reactor",
        description="Continuous brain dialogue, MI measurement, transfer entropy, RAF proof",
        content=(
            "Mirror lab: two models in continuous dialogue. MI measures "
            "correlation. Transfer entropy measures directed flow (who drives "
            "whom). PID synergy measures emergent meaning. RAF theory proves "
            "the interaction is formally self-reinforcing. Physarum dynamics self-organize "
            "the interaction topology."
        ),
    )

    trail.add_table(
        name="providers",
        topic="LLM Orchestration",
        description="Multi-provider routing, cost optimization, 10+ providers",
        content=(
            "Provider orchestration: route queries across Groq, Cerebras, Gemini, "
            "DeepSeek, OpenRouter, xAI, and local model lanes. Cost-aware "
            "selection. Fallback chain. Health monitoring."
            "fallback chain. Health monitoring."
        ),
    )

    trail.add_table(
        name="self-healing",
        topic="Self-Healing",
        description="Incident log, self-repair loops, pop quiz anti-sycophancy",
        content=(
            "Self-healing: the incident log tracks injuries (bugs, failures, "
            "drift) with severity and fix records. Pop quiz probes detect "
            "model LARPing (fabricated reference injection). Behavioral inertia "
            "prevents recency bias reset."
        ),
    )

    # Wire up adjacencies — tables near each other enable cross-pollination
    trail.link("lobby", "graph-theory")
    trail.link("lobby", "evolution")
    trail.link("lobby", "mirror")
    trail.link("lobby", "providers")
    trail.link("lobby", "self-healing")
    trail.link("graph-theory", "evolution")  # algorithms serve evolution
    trail.link("evolution", "mirror")  # evolution trains mirror brains
    trail.link("mirror", "providers")  # mirror uses providers
    trail.link("providers", "self-healing")  # providers need monitoring

    return trail
