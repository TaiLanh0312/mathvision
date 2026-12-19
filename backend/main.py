"""MathVision PRO — FastAPI backend (Phase 3).

- Serves the static thin-client frontend (so ES modules load over http,
  no file:// CORS issue).
- POST /api/geometry/parse : turn a THPT problem into a validated 3D scene spec via Gemini.
- POST /api/geometry/solve : solve, then independently review the complete problem via Gemini.

Run:
    cd backend
    pip install -r requirements.txt
    uvicorn main:app --reload --port 8000
Then open http://localhost:8000
"""
import os
import re
import mimetypes
from ai_capacity import Busy, shared, gate, stats
from pathlib import Path

# Ensure .js is served as a JS module MIME (Windows registry often maps it to text/plain).
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from gemini_client import (parse_geometry, grade_graph, grade_solution,
                           ocr_problem, ocr_latex, solve_detailed, verify_detailed,
                           repair_geometry, repair_detailed_solution, solve_study_problem, is_configured)
from geometry_validation import validate_scene_spec, validate_solution_spec
from special_cases import exact_scene, exact_solution
try:
    from math_kernel import solve_math
except Exception:  # SymPy chưa cài -> kernel tắt, dùng AI
    solve_math = None
from samples import (mock_grade, mock_solution, mock_ocr,
                     mock_latex)

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILT_FRONTEND_DIR = REPO_ROOT / "www"
FRONTEND_DIR = BUILT_FRONTEND_DIR if BUILT_FRONTEND_DIR.joinpath("index.html").exists() else REPO_ROOT

app = FastAPI(title="MathVision PRO API", version="0.3.0")

class Admission:
    """Limit simultaneous bodies before reading large Base64 uploads."""
    def __init__(self, app):
        self.app = app
        self.count = 0
        self.size = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        raw = dict(scope["headers"]).get(b"content-length", b"")
        size = int(raw) if raw.isdigit() else 25000000
        if size > 25000000:
            return await JSONResponse({"error":"Tệp quá lớn. Hãy giảm số trang."}, 413)(scope, receive, send)
        if self.count >= 20 or self.size+size > 36000000:
            return await _api_error(Busy(6))(scope, receive, send)
        self.count += 1
        self.size += size
        try:
            await self.app(scope, receive, send)
        finally:
            self.count -= 1
            self.size -= size


app.add_middleware(Admission)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ParseRequest(BaseModel):
    problem: str
    image: str | None = None  # reserved: base64 for "Quét ảnh" (Phase later)


class GradeRequest(BaseModel):
    image: str                # data URL (base64) ảnh bài thi
    problem: str | None = ""  # hàm số / đề bài
    mode: str | None = None   # "graph" | "solution"


class OcrRequest(BaseModel):
    image: str | None = None  # ảnh đơn (data URL)
    images: list[str] | None = None  # nhiều trang được Google Document Scanner quét


class SolveRequest(BaseModel):
    problem: str
    points: dict | None = None   # {tên: [x,y,z]} các điểm đã có trong hình
    constraints: list[dict] | None = None  # quan hệ hình học đã kiểm tra từ scene
    text_only: bool = False      # vẫn giải khi scene chưa dựng được


class StudySolveRequest(BaseModel):
    problem: str | None = ""
    subject: str = "auto"
    images: list[str] | None = None


STUDY_SUBJECTS = {
    "auto", "math", "physics", "chemistry", "biology", "literature", "english",
    "chinese_simplified", "chinese_traditional", "history", "geography", "civics",
    "informatics", "other",
}


def _remove_solution_drawings(result: dict | None) -> dict | None:
    if not isinstance(result, dict):
        return result
    cleaned = dict(result)
    if isinstance(cleaned.get("solution"), list):
        cleaned["solution"] = [
            {**step, "draw": {"points": {}, "segments": [], "dashed": [], "labels": {}}}
            if isinstance(step, dict) else step
            for step in cleaned["solution"]
        ]
    return cleaned


def _api_error(exc):
    if isinstance(exc, Busy):
        message = ("AI đã hết hạn mức ngày hoặc chưa được cấp hạn mức. Hãy kiểm tra lại sau."
                   if exc.daily else "AI đang bận. Yêu cầu có thể thử lại.")
        return JSONResponse({"error": message, "retry_after": exc.seconds, "daily": exc.daily},
                            status_code=429, headers={"Retry-After":str(exc.seconds)})
    message = str(exc)
    code = getattr(exc, "code", None)
    if code == 429 or "RESOURCE_EXHAUSTED" in message:
        delay = re.search(r"(?:retry in |retryDelay['\"]?:\s*['\"])([0-9.]+)s", message, re.I)
        seconds = int(float(delay[1])) + 1 if delay else 60
        return JSONResponse({"error": "AI đã chạm hạn mức. Hãy thử lại sau.",
                             "retry_after": seconds}, status_code=429,
                            headers={"Retry-After": str(seconds)})
    if code in (502, 503, 504) or isinstance(exc, TimeoutError):
        return JSONResponse({"error": "Dịch vụ AI đang bận. Hãy thử lại sau."}, status_code=503)
    return JSONResponse({"error": "Không xử lý được yêu cầu AI.", "type": type(exc).__name__}, status_code=500)


def _clean_drawings(result, points, problem, reviewed=False):
    """Discard optional broken labels first, then drawings, never skip content checks."""
    validate = lambda obj: validate_solution_spec(obj, points, require_status=reviewed, problem=problem)
    errors = validate(result)
    if not errors or not isinstance(result, dict) or not isinstance(result.get("solution"), list):
        return result, errors
    for step in result["solution"]:
        if isinstance(step, dict) and isinstance(step.get("draw"), dict):
            step["draw"].pop("labels", None)
    if not validate(result):
        return result, []
    text = _remove_solution_drawings(result)
    if not validate(text):
        text["issues"] = [*text.get("issues", []), "Đã bỏ hình vẽ phụ không khớp tọa độ."]
        return text, []
    return result, errors


@app.get("/api/health")
async def health():
    return {"ok": True, "gemini": is_configured(), "version": "1.2",
            "ai": {**stats, "calls": gate.calls, "waiting": len(gate.waiters), "active":gate.active},
            "revision": os.getenv("RENDER_GIT_COMMIT", "")[:12]}


@app.post("/api/geometry/parse")
@shared
def parse(req: ParseRequest):
    problem = (req.problem or "").strip()
    if not problem:
        return JSONResponse({"error": "Đề bài trống."}, status_code=400)
    try:
        exact = exact_scene(problem)
        if exact is not None and not validate_scene_spec(exact, problem):
            return exact
        spec = parse_geometry(problem)
        if spec is None:
            return JSONResponse({"error": "Chưa cấu hình Gemini. Không tạo hình mẫu thay cho đề của bạn."}, status_code=503)
        errors = validate_scene_spec(spec, problem)
        if errors:
            repaired = repair_geometry(problem, spec, errors)
            if repaired is not None:
                spec = repaired
                errors = validate_scene_spec(spec, problem)
        if errors:
            return JSONResponse({"error": "Scene AI trả về không hợp lệ.", "details": errors}, status_code=422)
        if spec.get("unresolved"):
            return JSONResponse({
                "error": "Đề còn thiếu hoặc mâu thuẫn dữ kiện; chưa thể khẳng định hình này đúng.",
                "unresolved": spec["unresolved"],
            }, status_code=422)
        spec["source"] = "gemini"
        return spec
    except Exception as exc:  # surface a clean error to the frontend
        return _api_error(exc)


@app.post("/api/graph/grade")
@shared
def grade(req: GradeRequest):
    if not req.image:
        return JSONResponse({"error": "Thiếu ảnh bài thi."}, status_code=400)
    try:
        result = grade_graph(req.image, req.problem or "")
        if result is None:
            result = mock_grade(req.problem or "")
            result["source"] = "mock"
        else:
            result["source"] = "gemini"
        return result
    except Exception as exc:
        return _api_error(exc)


@app.post("/api/solution/grade")
@shared
def grade_sol(req: GradeRequest):
    if not req.image:
        return JSONResponse({"error": "Thiếu ảnh bài giải."}, status_code=400)
    try:
        result = grade_solution(req.image, req.problem or "")
        if result is None:
            result = mock_solution(req.problem or "")
            result["source"] = "mock"
        else:
            result["source"] = "gemini"
        return result
    except Exception as exc:
        return _api_error(exc)


@app.post("/api/ocr")
@shared
def ocr(req: OcrRequest):
    images = req.images or ([req.image] if req.image else [])
    if not images:
        return JSONResponse({"error": "Thiếu ảnh."}, status_code=400)
    if len(images) > 6:
        return JSONResponse({"error": "Chỉ nhận tối đa 6 trang mỗi lần quét."}, status_code=400)
    try:
        result = ocr_problem(images)
        if result is None:
            result = mock_ocr("")
            result["source"] = "mock"
        else:
            result["source"] = "gemini"
        return result
    except Exception as exc:
        return _api_error(exc)


@app.post("/api/geometry/solve")
@shared
def solve(req: SolveRequest):
    problem = (req.problem or "").strip()
    if not problem:
        return JSONResponse({"error": "Đề bài trống."}, status_code=400)
    try:
        if req.text_only:
            points = None
            constraints = None
        else:
            points = req.points
            constraints = req.constraints
        exact = exact_solution(problem)
        if exact is not None:
            exact_result = _remove_solution_drawings(exact) if req.text_only else exact
            if not validate_solution_spec(exact_result, points, require_status=True, problem=problem):
                return exact_result
        result = solve_detailed(problem, points, constraints)
        if result is None:
            return JSONResponse({"error": "Chưa cấu hình Gemini; không có lời giải mẫu thay cho đề này."}, status_code=503)
        if req.text_only:
            result = _remove_solution_drawings(result)
        result, errors = _clean_drawings(result, points, problem)
        if errors:
            repaired = repair_detailed_solution(problem, points, constraints, result, errors)
            if repaired is not None:
                result = repaired
                if req.text_only:
                    repaired = _remove_solution_drawings(repaired)
                    result = repaired
                result, errors = _clean_drawings(result, points, problem)
        if errors:
            return JSONResponse({"error": "Lời giải AI còn thiếu hoặc sai cấu trúc sau khi tự sửa.", "details": errors}, status_code=422)
        review_error = None
        try:
            reviewed = verify_detailed(problem, points, constraints, result)
        except Exception as exc:
            reviewed = None
            review_error = ("AI đã chạm hạn mức khi kiểm tra. Lời giải chưa được xác minh."
                            if getattr(exc, "code", None) == 429 else "Lượt kiểm tra AI bị gián đoạn. Lời giải chưa được xác minh.")
        if reviewed is None:
            # Preserve the valid first-pass solution. A failed second call means
            # it is unverified, not that the already generated solution vanished.
            reviewed = dict(result)
            reviewed["status"] = "uncertain"
            reviewed["issues"] = [review_error or "AI kiểm tra độc lập không phản hồi; lời giải chưa được xác nhận."]
        if req.text_only:
            reviewed = _remove_solution_drawings(reviewed)
        reviewed, errors = _clean_drawings(reviewed, points, problem, reviewed=True)
        if errors:
            review_error = "Lượt kiểm tra AI sai định dạng. Chỉ hiển thị lời giải nháp chưa xác minh."
            reviewed = {**result, "status": "uncertain", "issues": [review_error]}
        reviewed["source"] = ("gemini-independent-review" if reviewed.get("status") != "uncertain"
                               or not review_error else "gemini-unverified")
        return reviewed
    except Exception as exc:
        return _api_error(exc)


@app.post("/api/study/solve")
@shared
def solve_study(req: StudySolveRequest):
    problem = (req.problem or "").strip()
    images = req.images or []
    if len(images) > 6:
        return JSONResponse({"error": "Tối đa 6 trang ảnh mỗi lần."}, status_code=400)
    if not problem and not images:
        return JSONResponse({"error": "Hãy nhập đề bài hoặc chụp ảnh đề."}, status_code=400)
    if req.subject not in STUDY_SUBJECTS:
        return JSONResponse({"error": "Môn học không hợp lệ."}, status_code=400)
    if sum(len(image) for image in images) > 24_000_000:
        return JSONResponse({"error": "Ảnh quá lớn. Hãy chụp lại hoặc giảm số trang."}, status_code=413)
    if len(problem) > 24_000:
        return JSONResponse({"error": "Đề văn bản quá dài (tối đa 24.000 ký tự)."}, status_code=413)
    try:
        # Bộ máy ký hiệu TRƯỚC (kiểu Photomath): toán thuần -> đáp số chính xác,
        # deterministic. Chỉ khi kernel không nhận dạng được (None) mới để AI giải.
        if solve_math is not None and not images and problem:
            try:
                kernel = solve_math(problem, req.subject)
            except Exception:
                kernel = None
            if kernel is not None:
                return kernel
        result = solve_study_problem(problem, req.subject, images)
        if result is None:
            return JSONResponse({"error": "Gemini chưa được cấu hình trên máy chủ."}, status_code=503)
        if not isinstance(result.get("steps"), list) or not isinstance(result.get("answer"), str):
            return JSONResponse({"error": "AI trả về lời giải sai định dạng. Hãy thử lại."}, status_code=502)
        return result
    except Exception as exc:
        return _api_error(exc)


@app.post("/api/latex/ocr")
@shared
def latex_ocr(req: OcrRequest):
    if not req.image:
        return JSONResponse({"error": "Thiếu ảnh."}, status_code=400)
    try:
        result = ocr_latex(req.image)
        if result is None:
            result = mock_latex(""); result["source"] = "mock"
        else:
            result["source"] = "gemini"
        return result
    except Exception as exc:
        return _api_error(exc)


# Static frontend LAST so API routes take precedence.
if FRONTEND_DIR.joinpath("index.html").exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
