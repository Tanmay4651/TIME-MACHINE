"""Local AI engine for the TIME MACHINE project.

Provides dependency-free (stdlib-only) memory summarization and reflection
helpers so the feature works without external API keys or paid services.
"""

import re
from collections import Counter
from datetime import datetime, timezone


def _clean(text):
    return re.sub(r"\s+", " ", text or "").strip()


def _sentences(text):
    text = _clean(text)
    if not text:
        return []
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def summarize_memory(title, content, max_sentences=3, max_chars=300):
    """Summarize a single memory by keeping its leading sentences."""
    content = _clean(content)
    if not content:
        return ""

    title = _clean(title)
    lead = f"{title}. " if title else ""

    selected = _sentences(content)[:max_sentences]
    if not selected:
        return (lead + content[:max_chars]).strip()

    summary = lead + " ".join(selected)
    if len(summary) > max_chars:
        summary = summary[:max_chars].rsplit(" ", 1)[0] + "…"

    return summary.strip()


def reflect_on_memories(memories):
    """Produce a 'time travel' reflection across a list of memories."""
    if not memories:
        return (
            "Your time machine is empty. Create your first memory to begin "
            "travelling through your own history."
        )

    count = len(memories)
    categories = Counter(m.get("category") or "General" for m in memories)
    top_category, top_count = categories.most_common(1)[0]

    total_words = sum(len((m.get("content") or "").split()) for m in memories)
    avg_words = total_words // count if count else 0

    dated = []
    for m in memories:
        raw = m.get("created_at") or m.get("uploaded_at") or ""
        try:
            dated.append(datetime.fromisoformat(raw.replace(" ", "T", 1)))
        except ValueError:
            continue

    if dated:
        oldest = min(dated).strftime("%B %Y")
        newest = max(dated).strftime("%B %Y")
        span = f"from {oldest} to {newest}"
    else:
        span = "undated"

    lines = [
        f"You have {count} {'memory' if count == 1 else 'memories'} recorded {span}.",
        f"Most entries are in the '{top_category}' category ({top_count}).",
        f"Roughly {total_words} words have been captured "
        f"(about {avg_words} words per memory).",
    ]

    recent = sorted(
        memories,
        key=lambda m: m.get("created_at") or "",
        reverse=True,
    )[:3]
    if recent:
        names = ", ".join(m.get("title", "Untitled") for m in recent)
        lines.append(f"Recent stops: {names}.")

    lines.append(
        "Keep adding entries and your time machine will grow richer with every visit."
    )
    return " ".join(lines)


def category_insights(memories):
    """Return a breakdown of memories by category."""
    categories = Counter(m.get("category") or "General" for m in memories)
    return [
        {"category": category, "count": count}
        for category, count in categories.most_common()
    ]


def search_relevance(query, memories):
    """Rank memories by keyword relevance to a query (stdlib-only)."""
    query = _clean(query).lower()
    if not query:
        return memories

    terms = [t for t in query.split() if t]
    if not terms:
        return memories

    scored = []
    for m in memories:
        haystack = (
            f"{m.get('title','')} {m.get('content','')} {m.get('category','')}"
        ).lower()
        score = sum(haystack.count(t) for t in terms)
        if score > 0:
            scored.append((score, m))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [m for _, m in scored]
