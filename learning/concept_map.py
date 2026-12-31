"""Project the current Learn catalog onto one concept and its required foundations."""

from collections import defaultdict

from django.http import Http404

from learning.interactive import interactive_example


def _layers(goal, prerequisites):
    """Visit each reachable ID once. Keep direct edges even when a longer path exists."""
    pending = {}
    children = defaultdict(list)
    stack = [goal]
    while stack:
        key = stack.pop()
        if key in pending:
            continue
        parents = prerequisites[key]
        pending[key] = len(parents)
        for parent in parents:
            children[parent].append(key)
            stack.append(parent)

    levels = []
    ready = [key for key, count in pending.items() if not count]
    while ready:
        # Keep siblings near their parents to avoid crossing between independent branches.
        previous = {key: i for i, key in enumerate(levels[-1])} if levels else {}

        def position(key, previous=previous):
            indices = [previous[p] for p in prerequisites[key] if p in previous]
            return (sum(indices) / len(indices) if indices else 0, key)

        levels.append(sorted(ready, key=position))
        ready = []
        for key in levels[-1]:
            del pending[key]
            for child in children[key]:
                pending[child] -= 1
                if not pending[child]:
                    ready.append(child)
    # A damaged catalog should not suggest that any partial ordering is complete.
    return [] if pending else levels


def build(nodes, cards, *, goal="", focus=""):
    """Use the same published nodes, translated cards and verified passes as the topic pages."""
    concepts = {key: n for key, n in nodes.items() if n["kind"] == "concept"}
    if goal and goal not in concepts:
        raise Http404
    if not concepts:
        return {}
    required = {
        key: [e["target"] for e in n["relations"] if e["kind"] == "required"]
        for key, n in concepts.items()
    }
    practice = defaultdict(list)
    for card in cards:
        for key in dict.fromkeys(card["concepts"]):
            if key in concepts:
                practice[key].append(card)

    if not goal:
        # Open on a worked example with a branch when the catalog provides one.
        goal = min(
            concepts,
            key=lambda key: (not practice.get(key), -min(len(required[key]), 2), key),
        )
    levels = _layers(goal, required)
    shown = {key for level in levels for key in level}
    changed = bool(focus and focus != goal and focus not in shown)
    if not focus or changed:
        focus = goal

    def tile(key):
        exercises = practice[key]
        return {
            "node": concepts[key],
            "requires": [concepts[p] for p in required[key]],
            "total": len(exercises),
            "passed": sum(card["state"] == "completed" for card in exercises),
        }

    def links(keys):
        return [{"node": concepts[key], "in_map": key in shown} for key in keys]

    current = concepts[focus]
    outgoing = defaultdict(list)
    incoming = defaultdict(list)
    for key, concept in concepts.items():
        for edge in concept["relations"]:
            if key == focus:
                outgoing[edge["kind"]].append(edge["target"])
            if edge["target"] == focus:
                incoming[edge["kind"]].append(key)

    tutorials = [
        {"node": n, "experiment": interactive_example(key, n)}
        for key, n in nodes.items()
        if n["kind"] == "tutorial" and focus in n["concepts"]
    ]
    return {
        "choices": sorted(concepts.values(), key=lambda n: (n["title"].casefold(), n["id"])),
        "goal": concepts[goal],
        "focus": current,
        "changed": changed,
        "levels": [[tile(key) for key in level] for level in levels],
        "required": links(required[focus]),
        "recommended": links(outgoing["recommended"]),
        "related": links(dict.fromkeys(outgoing["related"] + incoming["related"])),
        "required_by": links(incoming["required"]),
        "recommended_by": links(incoming["recommended"]),
        "exercises": practice[focus],
        "tutorials": tutorials,
    }
