#!/usr/bin/env python3
"""Read-only recipe reachability probe. Python 3.10+, standard library only."""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import sys

VERSION = "0.1.0"
MAX_BYTES = 2 * 1024 * 1024
MAX_ITEMS = 5000
MAX_RECIPES = 10000
MAX_EDGES = 100000
ASSUMPTIONS = [
    "Seeds are initially available items.",
    "All inputs of one recipe are required (AND); alternative recipes are OR.",
    "Items are unlimited and reusable; quantities, consumption, time and costs are ignored.",
    "Only declared items, seeds and recipes are considered; cycles are review information.",
]


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON property: {key!r}")
        obj[key] = value
    return obj


def reject_constant(value):
    raise ValueError(f"Non-standard JSON constant: {value}")


def load_model(path: Path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError(f"Input exceeds {MAX_BYTES} bytes")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)


def validate(model):
    """Return errors; never analyze invalid input."""
    errors = []

    def err(message):
        if len(errors) < 50:
            errors.append(message)

    def fields(obj, expected, where):
        for name in sorted(expected - obj.keys()):
            err(f"{where}: missing field {name!r}")
        for name in sorted(obj.keys() - expected):
            err(f"{where}: unknown field {name!r}")

    def item_id(value, where):
        if not isinstance(value, str) or not value or len(value) > 128:
            err(f"{where}: ID must be a nonempty string of at most 128 characters")
            return None
        if value != value.strip() or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
            err(f"{where}: ID must not have edge whitespace, control characters or lone Unicode surrogates")
            return None
        return value

    def id_list(value, where):
        if not isinstance(value, list):
            err(f"{where}: expected an array")
            return []
        values, seen = [], set()
        for index, value_id in enumerate(value):
            valid_id = item_id(value_id, f"{where}[{index}]")
            if valid_id is None:
                continue
            if valid_id in seen:
                err(f"{where}[{index}]: duplicate ID {valid_id!r}")
            seen.add(valid_id)
            values.append(valid_id)
        return values

    if not isinstance(model, dict):
        return ["Root must be a JSON object"]
    fields(model, {"items", "seeds", "recipes"}, "root")
    items = id_list(model.get("items"), "items")
    seeds = id_list(model.get("seeds"), "seeds")
    known = set(items)
    if len(items) > MAX_ITEMS:
        err(f"items: at most {MAX_ITEMS} entries supported")
    for seed in seeds:
        if seed not in known:
            err(f"seeds: unknown item {seed!r}")
    recipes = model.get("recipes")
    if not isinstance(recipes, list):
        err("recipes: expected an array")
        return errors
    if len(recipes) > MAX_RECIPES:
        err(f"recipes: at most {MAX_RECIPES} entries supported")
    seen_recipes, edges = set(), 0
    for index, recipe in enumerate(recipes):
        where = f"recipes[{index}]"
        if not isinstance(recipe, dict):
            err(f"{where}: expected an object")
            continue
        fields(recipe, {"id", "output", "inputs"}, where)
        rid = item_id(recipe.get("id"), f"{where}.id")
        if rid in seen_recipes:
            err(f"{where}.id: duplicate recipe ID {rid!r}")
        if rid is not None:
            seen_recipes.add(rid)
        output = item_id(recipe.get("output"), f"{where}.output")
        if output is not None and output not in known:
            err(f"{where}.output: unknown item {output!r}")
        inputs = id_list(recipe.get("inputs"), f"{where}.inputs")
        edges += len(inputs)
        for source in inputs:
            if source not in known:
                err(f"{where}.inputs: unknown item {source!r}")
    if edges > MAX_EDGES:
        err(f"recipes: at most {MAX_EDGES} input relationships supported")
    return errors


def cycle_groups(items, recipes, reachable):
    """Iterative SCCs of ingredient->output edges, not feasibility judgments."""
    graph = {item: set() for item in items}
    reverse = {item: set() for item in items}
    for recipe in recipes:
        for ingredient in recipe["inputs"]:
            graph[ingredient].add(recipe["output"])
            reverse[recipe["output"]].add(ingredient)
    visited, order = set(), []
    for start in sorted(graph):
        if start in visited:
            continue
        stack = [(start, False)]
        while stack:
            node, expanded = stack.pop()
            if expanded:
                order.append(node)
            elif node not in visited:
                visited.add(node)
                stack.append((node, True))
                stack.extend((child, False) for child in sorted(graph[node], reverse=True)
                             if child not in visited)
    visited, cycles = set(), []
    for start in reversed(order):
        if start in visited:
            continue
        members, stack = [], [start]
        visited.add(start)
        while stack:
            node = stack.pop()
            members.append(node)
            for child in sorted(reverse[node], reverse=True):
                if child not in visited:
                    visited.add(child)
                    stack.append(child)
        if len(members) > 1 or start in graph[start]:
            cycles.append({"items": sorted(members), "review_only": True,
                           "all_items_reachable": set(members) <= reachable})
    return sorted(cycles, key=lambda group: group["items"])


def analyze(model):
    errors = validate(model)
    if errors:
        return {"version": VERSION, "status": "invalid_input", "errors": errors}, 2
    items, seeds, recipes = model["items"], model["seeds"], model["recipes"]
    reachable = set(seeds)
    witness = {seed: {"kind": "seed"} for seed in seeds}
    pending, consumers, ready = [], defaultdict(list), deque()
    by_output = defaultdict(list)
    for index, recipe in enumerate(recipes):
        by_output[recipe["output"]].append(recipe["id"])
        missing = [item for item in recipe["inputs"] if item not in reachable]
        pending.append(len(missing))
        if not missing:
            ready.append(index)
        for item in missing:
            consumers[item].append(index)
    fired = set()
    while ready:
        index = ready.popleft()
        recipe = recipes[index]
        fired.add(recipe["id"])
        output = recipe["output"]
        if output in reachable:
            continue
        reachable.add(output)
        witness[output] = {"kind": "recipe", "recipe_id": recipe["id"]}
        for affected in consumers[output]:
            pending[affected] -= 1
            if pending[affected] == 0:
                ready.append(affected)
    unreachable = sorted(set(items) - reachable)
    blocked = [{"recipe_id": recipe["id"], "output": recipe["output"],
                "unavailable_inputs": [x for x in recipe["inputs"] if x not in reachable]}
               for recipe in recipes if recipe["id"] not in fired]
    reasons = [{"item": item,
                "reason": "all_declared_recipes_blocked" if by_output[item]
                          else "not_a_seed_and_no_declared_recipe",
                "recipe_ids": by_output[item]} for item in unreachable]
    report = {
        "version": VERSION,
        "status": "unreachable_under_model" if unreachable else "all_items_reachable_under_model",
        "assumptions": ASSUMPTIONS,
        "counts": {"items": len(items), "recipes": len(recipes), "seeds": len(seeds)},
        "reachable_items": sorted(reachable), "unreachable_items": unreachable,
        "available_recipes": sorted(fired), "blocked_recipes": blocked,
        "unreachable_reasons": reasons, "witness": dict(sorted(witness.items())),
        "cycle_groups": cycle_groups(items, recipes, reachable),
        "warning": "Structural analysis only. A cycle alone is not an error; this does not prove a game runs.",
    }
    return report, 1 if unreachable else 0


def show_text(report):
    print(f"Recipe Reachability Probe {VERSION}")
    print(f"Status: {report['status']}")
    if report["status"] == "invalid_input":
        for error in report["errors"]:
            print(f"INPUT ERROR: {error}")
        print("No reachability verdict was produced.")
        return
    print("Model: reusable/unlimited items; all recipe inputs required; alternatives allowed.")
    print("Reachable items: " + ", ".join(report["reachable_items"]))
    print("Unreachable under these inputs: " + (", ".join(report["unreachable_items"]) or "none"))
    for recipe in report["blocked_recipes"]:
        print(f"BLOCKED {recipe['recipe_id']}: unavailable inputs "
              + ", ".join(recipe["unavailable_inputs"]))
    for group in report["cycle_groups"]:
        print("REVIEW CYCLE: " + ", ".join(group["items"])
              + f"; all items reachable={group['all_items_reachable']}")
    print(report["warning"])


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="UTF-8 JSON model; input is read only")
    parser.add_argument("--json", action="store_true", help="write JSON report to stdout")
    args = parser.parse_args(argv)
    try:
        report, exit_code = analyze(load_model(args.input))
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        report = {"version": VERSION, "status": "invalid_input", "errors": [str(exc)]}
        exit_code = 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        show_text(report)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
