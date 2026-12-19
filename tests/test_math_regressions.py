import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient
from math_kernel import solve_math
from geometry_validation import _question_parts, validate_scene_spec
from gemini_client import _extract_json
from main import app
from special_cases import exact_scene
from prompts import ONE_SHOT_JSON, ONE_SHOT_PROBLEM


class MathRegressions(unittest.TestCase):
    def solve(self, problem):
        result = solve_math(problem)
        self.assertIsNotNone(result, problem)
        return result

    def test_identity_has_all_real_solutions(self):
        answer = self.solve("Giải phương trình x=x")["answer"]
        self.assertIn(r"\mathbb{R}", answer)
        self.assertNotIn("Vô nghiệm", answer)

    def test_identity_preserves_denominator_exclusion(self):
        answer = self.solve("Giải phương trình x/x=1")["answer"]
        self.assertIn("0", answer)
        self.assertNotIn("Vô nghiệm", answer)

    def test_cancelled_root_is_excluded(self):
        answer = self.solve("Giải phương trình (x^2-1)/(x-1)=2")["answer"]
        self.assertIn("Vô nghiệm", answer)

    def test_quadratic_real_roots(self):
        answer = self.solve("Giải phương trình x^2-5*x+6=0")["answer"]
        self.assertIn("x = 2", answer)
        self.assertIn("x = 3", answer)

    def test_no_real_roots(self):
        self.assertIn("Vô nghiệm", self.solve("Giải phương trình x^2+1=0")["answer"])

    def test_contradiction(self):
        self.assertIn("Vô nghiệm", self.solve("Giải phương trình x=x+1")["answer"])

    def test_two_sided_pole_does_not_exist(self):
        answer = self.solve("Giới hạn 1/x khi x -> 0")["answer"]
        self.assertIn("không tồn tại", answer)

    def test_left_limit(self):
        self.assertIn(r"-\infty", self.solve("Giới hạn 1/x khi x -> 0-")["answer"])

    def test_right_limit(self):
        answer = self.solve("Giới hạn 1/x khi x -> 0+")["answer"]
        self.assertIn(r"\infty", answer)
        self.assertNotIn(r"-\infty", answer)

    def test_latex_left_limit(self):
        self.assertIn(r"-\infty", self.solve(r"lim_{x \to 0^-} 1/x")["answer"])

    def test_latex_braced_right_limit(self):
        self.assertEqual(self.solve(r"\lim_{x \to 0^{+}} 1/x")["answer"], r"\(\infty\)")

    def test_oscillating_limit_is_not_an_interval_answer(self):
        self.assertIsNone(solve_math("Giới hạn sin(1/x) khi x -> 0"))

    def test_identity_keeps_radical_domain(self):
        answer = self.solve("Giải phương trình sqrt(x)=sqrt(x)")["answer"]
        self.assertIn("0", answer)
        self.assertIn(r"\infty", answer)

    def test_extraneous_radical_root_is_excluded(self):
        self.assertIn("Vô nghiệm", self.solve("Giải phương trình sqrt(x)=-1")["answer"])

    def test_two_sided_removable_discontinuity(self):
        self.assertEqual(self.solve("Giới hạn sin(x)/x khi x -> 0")["answer"], r"\(1\)")

    def test_two_sided_infinite_limit(self):
        self.assertEqual(self.solve("Giới hạn 1/x^2 khi x -> 0")["answer"], r"\(\infty\)")

    def test_limit_at_negative_infinity(self):
        self.assertEqual(self.solve("Giới hạn 1/x khi x -> -∞")["answer"], r"\(0\)")

    def test_missing_limit_point_is_not_assumed_zero(self):
        self.assertIsNone(solve_math("Giới hạn 1/x"))

    def test_latex_inequality(self):
        result = self.solve(r"Giải bất phương trình x \leq 2")
        self.assertEqual(result["title"], "Giải bất phương trình")
        self.assertIn("2", result["answer"])

    def test_study_api_keeps_correct_kernel_result(self):
        with patch("main.solve_study_problem", side_effect=AssertionError("unexpected AI call")):
            client = TestClient(app)
            for problem, fragment in [("x=x", r"\mathbb{R}"), ("Giới hạn 1/x khi x -> 0", "không tồn tại")]:
                with self.subTest(problem=problem):
                    response = client.post("/api/study/solve", json={"problem": problem})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["source"], "math-kernel")
                    self.assertIn(fragment, response.json()["answer"])

    def test_existing_symbolic_operations(self):
        cases = [
            ("Tính đạo hàm x^3+2*x", r"3 x^{2} + 2"),
            ("Tính nguyên hàm 2*x", r"x^{2} + C"),
            ("Tính tích phân từ 0 đến 1 2*x dx", r"\(1\)"),
            ("Giải hệ phương trình x+y=3; x-y=1", "x = 2"),
            ("Phân tích thành nhân tử x^2-1", "x - 1"),
            ("Tính 2+3*4", "14"),
        ]
        for problem, expected in cases:
            with self.subTest(problem=problem):
                self.assertIn(expected, self.solve(problem)["answer"])


class GeometryValidationRegressions(unittest.TestCase):
    def test_plane_names_are_not_question_labels(self):
        self.assertEqual(_question_parts("a) Xét mặt phẳng (P) qua A. b) Xét (Q) qua B."), {"a", "b"})

    def test_exact_section_recognizes_natural_wording(self):
        problem = ("Cho hình chóp đều S.ABCD cạnh đáy bằng a, chiều cao bằng 2a. "
                   "Mặt phẳng chứa CD vuông góc với mặt phẳng (SAB). Tính diện tích thiết diện.")
        scene = exact_scene(problem)
        self.assertIsNotNone(scene)
        self.assertEqual(validate_scene_spec(scene, problem), [])

    def test_prompt_example_passes_its_own_validator(self):
        self.assertEqual(validate_scene_spec(json.loads(ONE_SHOT_JSON), ONE_SHOT_PROBLEM), [])

    def test_exact_section_api_does_not_need_ai(self):
        problem = ("Cho hình chóp đều S.ABCD cạnh đáy bằng a, chiều cao bằng 2a. "
                   "Mặt phẳng chứa CD vuông góc với mặt phẳng (SAB). Tính diện tích thiết diện.")
        with patch("main.parse_geometry", side_effect=AssertionError("unexpected AI call")), \
             patch("main.solve_detailed", side_effect=AssertionError("unexpected AI call")):
            client = TestClient(app)
            response = client.post("/api/geometry/parse", json={"problem": problem})
            self.assertEqual(response.status_code, 200)
            scene = response.json()
            self.assertEqual(scene["source"], "analytic-special-case")
            response = client.post("/api/geometry/solve", json={"problem": problem, "points": scene["points"]})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["status"], "verified")
            self.assertIn("64√17/289", response.json()["answer"])


class AiResponseTests(unittest.TestCase):
    def test_quota(self):
        with patch("main.ocr_problem", side_effect=Exception("RESOURCE_EXHAUSTED retry in 12.5s")):
            response = TestClient(app).post("/api/ocr", json={"image":"fixture"})
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers["retry-after"], "13")

    def test_labels_do_not_discard_valid_solution(self):
        step = {"title":"Pythagore", "body":"BC = 5", "draw":{"labels":{"A":"left"}, "segments":[["A","B"]]}}
        result = {"solution":[step], "answer":"5"}
        with patch("main.solve_detailed", return_value=result), patch("main.verify_detailed", return_value={**result,"status":"verified","issues":[]}):
            response = TestClient(app).post("/api/geometry/solve",json={"problem":"Tính BC", "points":{"A":[0,0,0],"B":[3,0,0]}})
            self.assertEqual(response.json()["answer"], "5")
            self.assertTrue(response.json()["solution"][0]["draw"]["segments"])

    def test_bad_review_does_not_claim_verification(self):
        result = {"solution":[{"title":"Tính", "body":"BC = 5"}], "answer":"5"}
        with patch("main.solve_detailed", return_value=result), patch("main.verify_detailed", return_value={"status":"verified"}):
            response = TestClient(app).post("/api/geometry/solve",json={"problem":"Tính BC"})
            self.assertEqual(response.json()["status"],"uncertain")


class LatexJsonRegressions(unittest.TestCase):
    def test_unescaped_latex_commands(self):
        for command in [r"\frac{1}{2}", r"\bar{x}", r"\theta", r"\neq", r"\rho", r"\dfrac{1}{2}"]:
            with self.subTest(command=command):
                self.assertEqual(_extract_json('{"answer":"' + command + '"}')["answer"], command)

    def test_correct_json_keeps_latex_and_newlines(self):
        text = "Dòng 1\n" + r"\frac{1}{2} \theta \neq"
        self.assertEqual(_extract_json(json.dumps({"answer": text}))["answer"], text)


if __name__ == "__main__":
    unittest.main()
