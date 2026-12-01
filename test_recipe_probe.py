"""Behavior checks using original synthetic recipe models only."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
from recipe_probe import analyze
SCRIPT = Path(__file__).with_name("recipe_probe.py")


def model(items, seeds, recipes):
    return {"items": items, "seeds": seeds, "recipes": recipes}


def recipe(rid, output, inputs):
    return {"id": rid, "output": output, "inputs": inputs}


class ReachabilityTests(unittest.TestCase):
    def test_seeded_cycle_is_reachable_and_review_only(self):
        data = model(["a", "b"], ["a"],
                     [recipe("ab", "b", ["a"]), recipe("ba", "a", ["b"])])
        report, code = analyze(data)
        self.assertEqual(code, 0)
        self.assertEqual(report["unreachable_items"], [])
        self.assertEqual(report["cycle_groups"],
                         [{"items": ["a", "b"], "review_only": True, "all_items_reachable": True}])

    def test_alternative_route_can_bootstrap_a_cycle(self):
        data = model(["seed", "a", "b"], ["seed"], [
            recipe("ab", "b", ["a"]), recipe("ba", "a", ["b"]),
            recipe("from_seed", "b", ["seed"])])
        report, code = analyze(data)
        self.assertEqual(code, 0)
        self.assertEqual(report["witness"]["b"]["recipe_id"], "from_seed")
        self.assertTrue(report["cycle_groups"][0]["all_items_reachable"])

    def test_all_inputs_are_required_not_any_one(self):
        report, code = analyze(model(["a", "b", "c"], ["a"], [recipe("mix", "c", ["a", "b"])]))
        self.assertEqual(code, 1)
        self.assertEqual(report["unreachable_items"], ["b", "c"])
        self.assertEqual(report["blocked_recipes"][0]["unavailable_inputs"], ["b"])

    def test_unseeded_cycle_stays_unreachable(self):
        report, code = analyze(model(["a", "b"], [],
                                    [recipe("ab", "b", ["a"]), recipe("ba", "a", ["b"])]))
        self.assertEqual(code, 1)
        self.assertEqual(report["reachable_items"], [])
        self.assertFalse(report["cycle_groups"][0]["all_items_reachable"])

    def test_empty_input_recipe_produces_an_item(self):
        report, code = analyze(model(["gift", "box"], [],
                                    [recipe("gift", "gift", []), recipe("wrap", "box", ["gift"])]))
        self.assertEqual(code, 0)
        self.assertEqual(report["reachable_items"], ["box", "gift"])

    def test_unknown_item_prevents_reachability_verdict(self):
        report, code = analyze(model(["a"], [], [recipe("bad", "a", ["missing"])]))
        self.assertEqual(code, 2)
        self.assertEqual(report["status"], "invalid_input")
        self.assertNotIn("reachable_items", report)
        self.assertIn("unknown item", " ".join(report["errors"]))

    def test_duplicate_items_seeds_recipe_ids_and_inputs_rejected(self):
        original = model(["a", "b"], ["a"], [recipe("r", "b", ["a"])])
        variants = []
        for field in ("items", "seeds"):
            value = copy.deepcopy(original)
            value[field].append("a")
            variants.append(value)
        value = copy.deepcopy(original)
        value["recipes"].append(recipe("r", "a", []))
        variants.append(value)
        value = copy.deepcopy(original)
        value["recipes"][0]["inputs"] = ["a", "a"]
        variants.append(value)
        for value in variants:
            with self.subTest(value=value):
                self.assertEqual(analyze(value)[1], 2)

    def test_string_ids_preserve_leading_zero_and_case(self):
        report, code = analyze(model(["001", "1", "A", "a"], ["001", "A"], []))
        self.assertEqual(code, 1)
        self.assertEqual(report["unreachable_items"], ["1", "a"])

    def test_bad_types_unknown_fields_and_edge_whitespace_rejected(self):
        invalids = [[], {"items": [], "seeds": []},
                    model([1], [], []), model([" a"], [], []),
                    model(["a"], ["not-known"], []),
                    {**model([], [], []), "typo": True}]
        for value in invalids:
            with self.subTest(value=value):
                self.assertEqual(analyze(value)[1], 2)

    def test_cli_exit_codes_and_input_hash_are_unchanged(self):
        cases = [(model(["a"], ["a"], []), 0),
                 (model(["a"], [], []), 1),
                 (model(["a"], [], [recipe("r", "a", ["unknown"])]), 2)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.json"
            for data, expected in cases:
                with self.subTest(expected=expected):
                    path.write_text(json.dumps(data), encoding="utf-8")
                    before = hashlib.sha256(path.read_bytes()).digest()
                    files_before = set(Path(tmp).iterdir())
                    run = subprocess.run([sys.executable, "-B", str(SCRIPT), str(path), "--json"],
                                         capture_output=True, text=True, encoding="utf-8", check=False)
                    self.assertEqual(run.returncode, expected, run.stderr)
                    self.assertIn("status", json.loads(run.stdout))
                    self.assertEqual(before, hashlib.sha256(path.read_bytes()).digest())
                    self.assertEqual(files_before, set(Path(tmp).iterdir()))

    def test_duplicate_json_properties_and_nonstandard_constants_rejected(self):
        raw_cases = ['{"items":[],"items":[],"seeds":[],"recipes":[]}',
                     '{"items":[NaN],"seeds":[],"recipes":[]}', '{broken json']
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.json"
            for raw in raw_cases:
                path.write_text(raw, encoding="utf-8")
                run = subprocess.run([sys.executable, "-B", str(SCRIPT), str(path), "--json"],
                                     capture_output=True, text=True, encoding="utf-8", check=False)
                self.assertEqual(run.returncode, 2)
                self.assertEqual(json.loads(run.stdout)["status"], "invalid_input")

    def test_lone_unicode_surrogates_are_invalid(self):
        report, code = analyze(model(["\ud800"], [], []))
        self.assertEqual(code, 2)
        self.assertEqual(report["status"], "invalid_input")
        self.assertNotIn("reachable_items", report)

    def test_disconnected_cycles_and_self_loop_are_all_reported(self):
        data = model(["a", "b", "c", "d"], ["a"], [recipe("ab", "b", ["a"]),
                     recipe("ba", "a", ["b"]), recipe("self", "c", ["c"]),
                     recipe("d", "d", ["b", "c"])])
        report, code = analyze(data)
        self.assertEqual(code, 1)
        self.assertEqual([g["items"] for g in report["cycle_groups"]], [["a", "b"], ["c"]])
        self.assertEqual(report["unreachable_items"], ["c", "d"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
