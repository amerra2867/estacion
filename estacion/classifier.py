"""Query classifier — map free-text queries to typed intents.

R1590: 5 query types for the Estacion MVP.
"""

from __future__ import annotations

from enum import Enum


class QueryType(Enum):
    """The five query types Estacion can route."""

    FACTUAL = "factual"  # lookup, search, knowledge
    CODE = "code"  # programming, scripts, debugging
    ANALYSIS = "analysis"  # summarize, compare, evaluate
    CREATIVE = "creative"  # write, brainstorm, design
    TOOL = "tool"  # call external APIs, fetch data


# Keyword maps for each type — simple but effective for MVP.
# Future: replace with a small classifier model (Phi-3 distillation).
KEYWORD_MAP: dict[QueryType, set[str]] = {
    QueryType.FACTUAL: {
        "what",
        "who",
        "when",
        "where",
        "why",
        "how",
        "explain",
        "define",
        "lookup",
        "search",
        "find",
        "wiki",
        "wikipedia",
        "history",
        "science",
        "math",
        "physics",
        "biology",
    },
    QueryType.CODE: {
        "code",
        "program",
        "script",
        "function",
        "class",
        "debug",
        "error",
        "exception",
        "python",
        "javascript",
        "rust",
        "go",
        "sql",
        "regex",
        "api",
        "json",
        "xml",
        "yaml",
        "refactor",
        "optimize",
        "compile",
        "build",
        "test",
    },
    QueryType.ANALYSIS: {
        "analyze",
        "compare",
        "contrast",
        "evaluate",
        "assess",
        "review",
        "summary",
        "summarize",
        "synthesize",
        "report",
        "pros and cons",
        "strengths",
        "weaknesses",
        "swot",
        "trend",
        "pattern",
        "correlation",
        "statistics",
    },
    QueryType.CREATIVE: {
        "write",
        "draft",
        "compose",
        "create",
        "design",
        "story",
        "poem",
        "song",
        "blog",
        "email",
        "letter",
        "proposal",
        "brainstorm",
        "ideate",
        "imagine",
        "novel",
        "fiction",
    },
    QueryType.TOOL: {
        "fetch",
        "scrape",
        "download",
        "call",
        "invoke",
        "run",
        "execute",
        "query",
        "get",
        "post",
        "curl",
        "wget",
        "weather",
        "stock",
        "price",
        "news",
        "translate",
    },
}


class QueryClassifier:
    """Simple keyword-based query classifier.

    Scores each QueryType by counting keyword matches in the query.
    Ties break toward FACTUAL (safest default).
    """

    def classify(self, query: str) -> QueryType:
        """Classify a query string into a QueryType."""
        low = query.lower()
        words = set(low.split())
        # Also check for multi-word phrases
        phrases = {low[i:j] for i in range(len(low)) for j in range(i + 3, min(i + 40, len(low) + 1))}

        scores: dict[QueryType, int] = {}
        for qtype, keywords in KEYWORD_MAP.items():
            score = len(words & keywords)
            # Bonus for phrase matches
            score += sum(1 for ph in phrases if any(kw in ph for kw in keywords if len(kw) > 4))
            scores[qtype] = score

        best = max(scores, key=lambda k: (scores[k], k != QueryType.FACTUAL))
        # If no keywords matched at all, default to FACTUAL
        if scores[best] == 0:
            return QueryType.FACTUAL
        return best

    def classify_with_score(self, query: str) -> tuple[QueryType, dict[QueryType, int]]:
        """Classify and return all scores for transparency."""
        low = query.lower()
        words = set(low.split())
        phrases = {low[i:j] for i in range(len(low)) for j in range(i + 3, min(i + 40, len(low) + 1))}

        scores: dict[QueryType, int] = {}
        for qtype, keywords in KEYWORD_MAP.items():
            score = len(words & keywords)
            score += sum(1 for ph in phrases if any(kw in ph for kw in keywords if len(kw) > 4))
            scores[qtype] = score

        best = max(scores, key=lambda k: (scores[k], k != QueryType.FACTUAL))
        if scores[best] == 0:
            best = QueryType.FACTUAL
        return best, scores
