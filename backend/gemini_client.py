"""Gemini wrapper cho bóc tách hình học (SDK mới: google-genai).

Dùng model FLASH-LITE (không "thinking") để phản hồi nhanh (~2s) cho MỌI đề,
thay vì model pro/thinking (60-90s). Trả về scene-spec dict, hoặc None nếu
chưa cấu hình khoá (caller sẽ fallback mock).
"""
import os
import json
import re
import unicodedata
import json5
from ai_capacity import gate
from functools import lru_cache

import base64

from prompts import (SYSTEM_PROMPT, USER_TEMPLATE, ONE_SHOT_PROBLEM, ONE_SHOT_JSON,
                     GRAPH_SYSTEM, GRAPH_USER, SOLUTION_SYSTEM, SOLUTION_USER,
                     OCR_SYSTEM, OCR_USER, SOLVE_SYSTEM, SOLVE_USER,
                     VERIFY_SOLVE_SYSTEM, VERIFY_SOLVE_USER,
                     LATEX_SYSTEM, LATEX_USER, REPAIR_SCENE_SYSTEM, REPAIR_SCENE_USER,
                     REPAIR_SOLUTION_SYSTEM, REPAIR_SOLUTION_USER,
                     STUDY_SYSTEM, STUDY_USER)

try:  # SDK mới, hỗ trợ tắt thinking + nhanh
    from google import genai
    from google.genai import types
except ImportError:  # pragma: no cover
    genai = None
    types = None


def is_configured() -> bool:
    return bool(os.getenv("GEMINI_API_KEY")) and genai is not None


# Model NHANH mặc định. Tránh gemini-3.*-flash (bật "thinking" -> 60-150s mỗi lệnh).
DEFAULT_MODEL = "gemini-flash-lite-latest"


def _fast(model: str) -> str:
    """Chốt chặn tốc độ: mọi model KHÔNG phải 'lite' đều 150-280s với key này
    -> ép về flash-lite. Đặt ALLOW_SLOW_MODEL=1 nếu muốn dùng model mạnh (chậm)."""
    if os.getenv("ALLOW_SLOW_MODEL") == "1":
        return model or DEFAULT_MODEL
    if model and "lite" in model.lower():
        return model
    return DEFAULT_MODEL


def _geom_model() -> str:
    return _fast(os.getenv("GEMINI_GEOMETRY_MODEL") or os.getenv("GEMINI_MODEL"))


def _reason_model() -> str:
    return _fast(os.getenv("GEMINI_REASONING_MODEL") or os.getenv("GEMINI_MODEL"))


def _thinking(model: str, level: str):
    """ThinkingConfig cho model hỗ trợ; None cho flash-lite (không có thinking -> nhanh)."""
    if not model or "lite" in model.lower():
        return None
    try:
        return types.ThinkingConfig(thinking_level=level)
    except Exception:
        return None


def _cfg(system, *, thinking=None, mime="application/json", temperature=0.15, max_tokens=8192):
    kwargs = dict(system_instruction=system, response_mime_type=mime,
                  temperature=temperature, max_output_tokens=max_tokens)
    if thinking is not None:
        kwargs["thinking_config"] = thinking
    return types.GenerateContentConfig(**kwargs)


@lru_cache(maxsize=4)
def _cached_client(api_key: str, timeout_ms: int):
    http_options = types.HttpOptions(
        timeout=timeout_ms,
        retry_options=types.HttpRetryOptions(attempts=1),
    )
    return genai.Client(api_key=api_key, http_options=http_options)


def _client():
    """Reuse connections and cap retries/request time so transient faults don't stall for minutes."""
    timeout_ms = max(10000, int(os.getenv("GEMINI_TIMEOUT_MS", "90000")))
    return _cached_client(os.getenv("GEMINI_API_KEY", ""), timeout_ms)


def _reasoning_level(problem: str) -> str:
    """Use more reasoning for long, multi-part, or proof-heavy geometry prompts."""
    text = unicodedata.normalize("NFD", (problem or "").lower().replace("đ", "d"))
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    parts = re.findall(r"(?<![a-z0-9])([a-z])\)\s*\S", text)
    hard_markers = (
        "thiet dien", "khoang cach", "chung minh", "hinh chieu", "dong phang",
        "vuong goc", "song song", "mat phang", "goc giua", "hsg", "dinh ly",
    )
    marker_count = sum(text.count(marker) for marker in hard_markers)
    return "high" if len(text) > 450 or len(parts) > 1 or marker_count >= 2 else "medium"


def _extract_json(text: str) -> dict:
    """Parse strict JSON first, then tolerate common JSON5 formatting mistakes."""
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.split("```", 2)[1]
        if t.lower().startswith("json"):
            t = t[4:]
        t = t.strip()

    # Extract one balanced object without mistaking braces inside quoted text.
    start = t.find("{")
    if start >= 0:
        quote = None
        escaped = False
        depth = 0
        end = None
        for index in range(start, len(t)):
            char = t[index]
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
            elif char in ("\"", "'"):
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        t = t[start:end] if end is not None else t[start:]

    # Commands such as \frac and \theta also happen to start with legal JSON
    # escapes (\f, \t). Protect known commands before strict decoding succeeds
    # with silently corrupted text. Already escaped backslashes stay intact.
    latex_commands = {
        "frac", "bar", "theta", "neq", "rho", "nu", "tan", "times", "text",
        "right", "begin", "binom", "beta", "boxed", "forall", "nabla", "not",
        "rightarrow", "rangle", "triangle", "tau", "tilde", "tag", "rm",
    }
    t = re.sub(r'\\\\|\\([A-Za-z]+)',
               lambda m: "\\" + m.group(0) if m.group(1) in latex_commands else m.group(0), t)
    try:
        result = json.loads(t)
    except json.JSONDecodeError as strict_error:
        # AI thường trả LaTeX "\dfrac", "\(", "\sqrt"... "\d"/"\(" KHÔNG phải escape JSON
        # hợp lệ -> json5 sẽ NUỐT dấu "\" (\dfrac -> dfrac) làm hỏng công thức.
        # Nhân đôi mọi backslash không thuộc escape hợp lệ để giữ nguyên LaTeX.
        fixed = _fix_latex_backslashes(t)
        try:
            result = json.loads(fixed)
        except json.JSONDecodeError:
            try:
                result = json5.loads(fixed, allow_duplicate_keys=False)
            except Exception as tolerant_error:
                raise ValueError(f"Phản hồi AI không phải JSON hợp lệ: {strict_error}") from tolerant_error
    if not isinstance(result, dict):
        raise ValueError("Phản hồi AI phải là một object JSON.")
    return _restore_whitespace(result)


_WS_ESCAPE = re.compile(r'\\([nrt])(?![A-Za-z])')  # \n \r \t KHÔNG theo sau bởi chữ -> là xuống dòng/tab


def _restore_whitespace(obj):
    r"""Sau khi giữ LaTeX, "\n"/"\t" do AI dùng để xuống dòng còn ở dạng chữ "\n".
    Đổi về khoảng trắng thật — chỉ khi KHÔNG theo sau bởi chữ cái (để không đụng
    lệnh LaTeX \neq, \nu, \tan, \times, \theta, \rho...)."""
    if isinstance(obj, str):
        return _WS_ESCAPE.sub(lambda m: '\n' if m.group(1) == 'n' else ' ', obj)
    if isinstance(obj, list):
        return [_restore_whitespace(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _restore_whitespace(v) for k, v in obj.items()}
    return obj


def _fix_latex_backslashes(t: str) -> str:
    r"""Nhân đôi backslash của LaTeX để json.loads giữ nguyên công thức.

    CHỈ giữ các escape JSON thực sự cần cho cấu trúc chuỗi: \" \\ \/ và \uXXXX.
    CỐ Ý nhân đôi cả \b \f \n \r \t vì trong ngữ cảnh này chúng hầu như luôn là
    lệnh LaTeX (\frac, \neq, \times, \text, \bar, \rho...) chứ không phải ký tự điều
    khiển; nếu giữ nguyên sẽ biến \frac -> formfeed+"rac", \neq -> xuống dòng+"eq"."""
    def repl(m):
        g = m.group(0)              # '\uXXXX' (6) | '\"' '\\' '\/' (2) | '\' đơn (1)
        return '\\\\' if len(g) == 1 else g
    return re.sub(r'\\u[0-9a-fA-F]{4}|\\["\\/]|\\', repl, t)


def _generate_json_with_retry(client, model: str, contents, config):
    """Make one fresh-format retry if a model response cannot be parsed."""
    conversation = list(contents) if isinstance(contents, list) else [
        types.Content(role="user", parts=[types.Part(text=str(contents))])
    ]
    for attempt in range(2):
        response = gate.generate(lambda: client.models.generate_content(
            model=model, contents=conversation, config=config))
        raw = response.text or ""
        try:
            return _extract_json(raw)
        except (ValueError, TypeError) as exc:
            if attempt:
                raise ValueError(f"AI vẫn trả JSON không đọc được sau khi thử lại: {exc}") from exc
            conversation.extend([
                types.Content(role="model", parts=[types.Part(text=raw)]),
                types.Content(role="user", parts=[types.Part(text=(
                    "Phản hồi ngay trước bị lỗi định dạng JSON. Hãy tạo lại TOÀN BỘ kết quả, "
                    "đúng schema đã yêu cầu, chỉ dùng dấu nháy kép cho key và chuỗi, "
                    "không thêm markdown hay lời dẫn."
                ))]),
            ])
    raise RuntimeError("Không nhận được kết quả JSON.")


def parse_geometry(problem: str) -> dict | None:
    """Gọi Gemini flash-lite -> scene-spec dict. None nếu chưa cấu hình."""
    if not is_configured():
        return None

    client = _client()
    model = _geom_model()

    # One-shot: ví dụ chuẩn (user->model) rồi tới đề thật.
    contents = [
        types.Content(role="user", parts=[types.Part(text=USER_TEMPLATE.format(problem=ONE_SHOT_PROBLEM))]),
        types.Content(role="model", parts=[types.Part(text=ONE_SHOT_JSON)]),
        types.Content(role="user", parts=[types.Part(text=USER_TEMPLATE.format(problem=problem))]),
    ]
    config = _cfg(SYSTEM_PROMPT, thinking=_thinking(model, _reasoning_level(problem)),
                  temperature=0.15, max_tokens=8192)
    return _generate_json_with_retry(client, model, contents, config)


def _vision_json(image_data_url: str | list[str], system: str, user: str, max_tokens: int = 4096) -> dict | None:
    """Gọi Gemini Vision với 1 ảnh + prompt, trả JSON. None nếu chưa cấu hình."""
    if not is_configured():
        return None
    image_data_urls = image_data_url if isinstance(image_data_url, list) else [image_data_url]
    image_parts = []
    for data_url in image_data_urls:
        header, separator, b64 = (data_url or "").partition(",")
        if not separator:
            b64, mime = header, "image/jpeg"  # data base64 trần
        else:
            mime = header.split(";", 1)[0].removeprefix("data:").lower()
            if mime == "image/jpg":
                mime = "image/jpeg"
        if mime not in ("image/jpeg", "image/png", "image/webp"):
            raise ValueError(f"Định dạng ảnh không được hỗ trợ: {mime or 'không xác định'}")
        image_parts.append(types.Part.from_bytes(data=base64.b64decode(b64, validate=True), mime_type=mime))

    client = _client()
    model = _reason_model()
    contents = [types.Content(role="user", parts=[types.Part(text=user), *image_parts])]
    config = _cfg(system, thinking=_thinking(model, "low"), temperature=0.2, max_tokens=max_tokens)
    return _generate_json_with_retry(client, model, contents, config)


def grade_graph(image_data_url: str, problem: str) -> dict | None:
    return _vision_json(image_data_url, GRAPH_SYSTEM, GRAPH_USER.format(problem=problem or "(không nêu)"))


def grade_solution(image_data_url: str, problem: str) -> dict | None:
    return _vision_json(image_data_url, SOLUTION_SYSTEM, SOLUTION_USER.format(problem=problem or "(không nêu)"))


def ocr_problem(image_data_url: str | list[str]) -> dict | None:
    return _vision_json(image_data_url, OCR_SYSTEM, OCR_USER, max_tokens=4096)


def ocr_latex(image_data_url: str) -> dict | None:
    return _vision_json(image_data_url, LATEX_SYSTEM, LATEX_USER, max_tokens=2048)


def _text_json(system: str, user: str, max_tokens: int = 8192,
               thinking_level: str = "high") -> dict | None:
    """Gọi Gemini chỉ với văn bản, trả JSON."""
    if not is_configured():
        return None
    client = _client()
    model = _reason_model()
    config = _cfg(system, thinking=_thinking(model, thinking_level), temperature=0.1, max_tokens=max_tokens)
    return _generate_json_with_retry(client, model, [types.Content(role="user", parts=[types.Part(text=user)])], config)


def repair_geometry(problem: str, candidate: dict, errors: list[str]) -> dict | None:
    """Ask Gemini to repair a structurally rejected scene once."""
    user = REPAIR_SCENE_USER.format(
        problem=problem,
        candidate=json.dumps(candidate, ensure_ascii=False),
        errors=json.dumps(errors, ensure_ascii=False),
    )
    return _text_json(REPAIR_SCENE_SYSTEM, user, max_tokens=16384)


def solve_detailed(problem: str, points: dict | None = None, constraints: list | None = None) -> dict | None:
    pts = json.dumps(points or {}, ensure_ascii=False)
    rels = json.dumps(constraints or [], ensure_ascii=False)
    level = _reasoning_level(problem)
    return _text_json(SOLVE_SYSTEM, SOLVE_USER.format(problem=problem, points=pts, constraints=rels),
                      max_tokens=16384 if level == "high" else 8192, thinking_level=level)


def solve_study_problem(problem: str, subject: str = "auto", images: list[str] | None = None) -> dict | None:
    """Solve a general school question from text and/or scanned image pages."""
    user = STUDY_USER.format(subject=subject or "auto", problem=problem or "(đọc đề trong ảnh)")
    if images:
        return _vision_json(images, STUDY_SYSTEM, user, max_tokens=8192)
    if not (problem or "").strip():
        raise ValueError("Hãy nhập đề bài hoặc chụp ảnh đề.")
    return _text_json(STUDY_SYSTEM, user, max_tokens=8192, thinking_level="low")


def verify_detailed(problem: str, points: dict | None, constraints: list | None, candidate: dict) -> dict | None:
    """Use a separate model turn to re-solve and correct the proposed answer."""
    pts = json.dumps(points or {}, ensure_ascii=False)
    rels = json.dumps(constraints or [], ensure_ascii=False)
    draft = json.dumps(candidate or {}, ensure_ascii=False)
    level = _reasoning_level(problem)
    return _text_json(VERIFY_SOLVE_SYSTEM,
                      VERIFY_SOLVE_USER.format(problem=problem, points=pts, constraints=rels, candidate=draft),
                      max_tokens=16384 if level == "high" else 8192, thinking_level=level)


def repair_detailed_solution(problem: str, points: dict | None, constraints: list | None,
                             candidate: dict, errors: list[str]) -> dict | None:
    """Repair missing answer/steps/drawing structure before independent review."""
    user = REPAIR_SOLUTION_USER.format(
        problem=problem,
        points=json.dumps(points or {}, ensure_ascii=False),
        constraints=json.dumps(constraints or [], ensure_ascii=False),
        candidate=json.dumps(candidate or {}, ensure_ascii=False),
        errors=json.dumps(errors, ensure_ascii=False),
    )
    return _text_json(REPAIR_SOLUTION_SYSTEM, user, max_tokens=16384)
