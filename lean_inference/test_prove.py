import os
import subprocess
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import prove


class ProtocolTests(unittest.TestCase):
    def test_model_output_is_a_closed_menu(self):
        self.assertEqual(prove.select_candidate("1", prove.STRATEGIES), "rfl")
        self.assertEqual(prove.select_candidate("simp", prove.STRATEGIES), "simp")
        for raw in ["", "0", "5", "01", "by sorry", "rfl\n#eval 42"]:
            self.assertIsNone(prove.select_candidate(raw, prove.STRATEGIES))

    def test_axiom_report(self):
        self.assertEqual(prove.proof_axioms("'katalaCheckedGoal' does not depend on any axioms"), [])
        self.assertEqual(prove.proof_axioms("'katalaCheckedGoal' depends on axioms: [propext,\n Quot.sound]"),
                         ["propext", "Quot.sound"])
        with self.assertRaises(RuntimeError):
            prove.proof_axioms("the compiler printed no audit")

    def test_out_of_menu_stops_before_proof(self):
        with patch.object(prove, "compile_lean", return_value=(0, "")) as compiler, \
                patch.object(prove, "infer", new=AsyncMock(return_value="by sorry")):
            code, data = prove.run(arguments("True"))
            self.assertEqual((code, data["status"], compiler.call_count), (1, "invalid_model_choice", 1))

    def test_search_continues_after_candidate_timeout(self):
        outputs = [(0, "Prop"), subprocess.TimeoutExpired("lean", 60),
                   (0, "'katalaCheckedGoal' does not depend on any axioms")]
        with patch.object(prove, "compile_lean", side_effect=outputs), \
                patch.object(prove, "infer", new=AsyncMock(return_value="decide")):
            code, data = prove.run(arguments("True", search=True, premise="True.intro"))
            self.assertEqual(code, 0)
            self.assertEqual([(a["strategy"], a["status"]) for a in data["attempts"]],
                             [("decide", "timeout"), ("reference", "checked")])


def arguments(goal, *, search=False, premise=None):
    return Namespace(goal=goal, config=None, server="test", modules=[], hint="", search=search,
                     project=None, timeout=60, lean=os.environ.get("LEAN_BIN", "lean"), lake="lake", premise=premise)


@unittest.skipUnless(os.environ.get("LEAN_BIN"), "set LEAN_BIN to run the real compiler")
class LeanTests(unittest.TestCase):
    def test_arithmetic_strategies_in_initial_environment(self):
        for tactic, goal in [("simp", "True"),
                             ("omega", "∀ m n : Nat, m < n → m + 1 ≤ n"),
                             ("decide", "(4 : Nat)^33 * 1431 < 5^33")]:
            with self.subTest(tactic=tactic), patch.object(prove, "infer", new=AsyncMock(return_value=tactic)):
                code, data = prove.run(arguments(goal))
                self.assertEqual(code, 0, data)
                self.assertEqual(data["attempts"][0]["origin"], "model")

    def test_checked_and_rejected(self):
        with patch.object(prove, "infer", new=AsyncMock(return_value="rfl")):
            code, data = prove.run(arguments("∀ n : Nat, n + 0 = n"))
            self.assertEqual((code, data["status"]), (0, "checked"), data)
            self.assertEqual(data["attempts"][0]["origin"], "model")
            code, data = prove.run(arguments("(0 : Nat) = 1", search=True))
            self.assertEqual((code, data["status"]), (1, "unproved"), data)
            self.assertEqual(len(data["attempts"]), len(prove.STRATEGIES))

    def test_existing_reference_and_search_origin(self):
        with patch.object(prove, "infer", new=AsyncMock(return_value="reference")):
            code, data = prove.run(arguments("∀ n : Nat, n + 0 = n", premise="Nat.add_zero"))
            self.assertEqual(code, 0, data)
            self.assertEqual(data["attempts"][0]["strategy"], "reference")
        with patch.object(prove, "infer", new=AsyncMock(return_value="out of menu")):
            code, data = prove.run(arguments("(2 : Nat) = 2", search=True))
            self.assertEqual(code, 0, data)
            self.assertEqual(data["attempts"][0]["origin"], "search")

    def test_invalid_goal_never_calls_model(self):
        with patch.object(prove, "infer", new=AsyncMock()) as model:
            code, data = prove.run(arguments("unknownProposition"))
            self.assertEqual((code, data["status"]), (2, "invalid_goal_or_environment"))
            model.assert_not_awaited()

@unittest.skipUnless(os.environ.get("WATSON_PROJECT"), "set WATSON_PROJECT to a built Watson workspace")
class WatsonTest(unittest.TestCase):
    def test_reference(self):
        goal = "WatsonBinaryRank.binRank (WatsonBinaryRank.kronPow WatsonBinaryRank.watsonM 33) < 5 ^ 33"
        args = arguments(goal, premise="WatsonBinaryRank.watson_conjecture_fails")
        args.project = Path(os.environ["WATSON_PROJECT"])
        args.modules = ["WatsonBinaryRank.Main"]
        with patch.object(prove, "infer", new=AsyncMock(return_value="reference")):
            code, data = prove.run(args)
        self.assertEqual(code, 0, data)
        self.assertEqual(data["attempts"][0]["strategy"], "reference")
        print(data["proof"], data["attempts"][0]["axioms"])


if __name__ == "__main__":
    unittest.main()
