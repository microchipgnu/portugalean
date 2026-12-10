"""The dependency graph: who cites what, and what is cited by whom.

Edges are the resolved references. Queries work at any level: asking for the
references into an article also returns those into its números and alíneas.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict

from ptlaw.analysis import model as M

_RESOLVED = (M.RESOLVED, M.RESOLVED_REVOKED, M.RESOLVED_SUSPENDED)


def outgoing(conn: sqlite3.Connection, provision_id: str) -> list[sqlite3.Row]:
    """References made by a provision or anything inside it, in text order."""
    return conn.execute(
        "SELECT * FROM reference WHERE source_id = ? OR source_id LIKE ? ORDER BY source_article_id, start, id",
        (provision_id, provision_id + "/%"),
    ).fetchall()


def incoming(conn: sqlite3.Connection, provision_id: str) -> list[sqlite3.Row]:
    """Resolved references that point at a provision or anything inside it."""
    return conn.execute(
        "SELECT * FROM reference WHERE target_id = ? OR target_id LIKE ? ORDER BY source_article_id, start, id",
        (provision_id, provision_id + "/%"),
    ).fetchall()


def article_graph(conn: sqlite3.Connection) -> dict[str, set[str]]:
    """Article -> articles it cites (resolved references only, self-citations dropped)."""
    edges: dict[str, set[str]] = defaultdict(set)
    rows = conn.execute(
        f"SELECT r.source_article_id AS source, t.article_id AS target FROM reference r JOIN provision t ON t.id = r.target_id"
        f" WHERE r.status IN ({','.join('?' * len(_RESOLVED))})",
        _RESOLVED,
    )
    for row in rows:
        if row["target"] and row["target"] != row["source"]:
            edges[row["source"]].add(row["target"])
    return edges


def strongly_connected(edges: dict[str, set[str]]) -> list[list[str]]:
    """Components with more than one article (Tarjan, iterative), largest first."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[list[str]] = []
    counter = 0
    for root in sorted(set(edges) | {t for targets in edges.values() for t in targets}):
        if root in index:
            continue
        work = [(root, iter(sorted(edges.get(root, ()))))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, successors = work[-1]
            for successor in successors:
                if successor not in index:
                    index[successor] = low[successor] = counter
                    counter += 1
                    stack.append(successor)
                    on_stack.add(successor)
                    work.append((successor, iter(sorted(edges.get(successor, ())))))
                    break
                if successor in on_stack:
                    low[node] = min(low[node], index[successor])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    component = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    if len(component) > 1:
                        components.append(sorted(component))
    return sorted(components, key=lambda c: (-len(c), c))


def cycle_summary(conn: sqlite3.Connection) -> dict:
    """Circular references between articles. Mutual citation is normal drafting
    ("sem prejuízo do artigo seguinte" / "nos termos do artigo anterior"); the
    numbers describe the graph, they are not defects."""
    edges = article_graph(conn)
    components = strongly_connected(edges)
    mutual = sorted((a, b) for a, targets in edges.items() for b in targets if a < b and a in edges.get(b, ()))
    self_citations = conn.execute(
        "SELECT count(*) FROM reference r JOIN provision t ON t.id = r.target_id"
        " WHERE t.article_id = r.source_article_id AND r.target_article IS NOT NULL AND r.method IN ('implicit_same_instrument', 'named_instrument')"
    ).fetchone()[0]
    return {
        "articles_with_outgoing_references": len(edges),
        "article_to_article_edges": sum(len(t) for t in edges.values()),
        "mutual_pairs": len(mutual),
        "mutual_pairs_sample": [list(pair) for pair in mutual[:10]],
        "strongly_connected_components": len(components),
        "largest_component_size": len(components[0]) if components else 0,
        "largest_component_sample": components[0][:12] if components else [],
        "articles_citing_themselves_by_number": self_citations,
    }
