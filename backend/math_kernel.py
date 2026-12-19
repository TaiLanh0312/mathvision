"""MathVision PRO — math_kernel.py

Bộ giải TOÁN ký hiệu (symbolic engine) kiểu Photomath: giải theo LUẬT bằng
SymPy -> đáp số CHÍNH XÁC + các bước deterministic, KHÔNG để LLM tự nghĩ.

Triết lý giống geokernel.js của phần hình học: thử kernel TRƯỚC; chỉ khi kernel
không nhận dạng được dạng bài (trả None) thì mới để AI (flash-lite) giải thay.

Entry point:
    solve_math(problem: str, subject: str = "auto") -> dict | None

Trả về cùng định dạng với bộ giải AI (solve_study_problem):
    {subject, title, recognized_problem, steps:[{title, explanation}],
     answer, notes:[...], source:"math-kernel"}
hoặc None nếu KHÔNG chắc chắn (để fallback sang AI). Tuyệt đối không trả lời sai:
mọi mơ hồ/parse lỗi -> None.
"""
from __future__ import annotations

import re
import unicodedata

try:
    import sympy as sp
    from sympy.parsing.sympy_parser import (
        parse_expr, standard_transformations,
        implicit_multiplication_application, convert_xor,
    )
    _TRANSFORMS = standard_transformations + (
        implicit_multiplication_application, convert_xor,
    )
except Exception:  # SymPy chưa cài -> kernel tắt, caller fallback AI
    sp = None
    _TRANSFORMS = None


# ----------------------------------------------------------------------------
# Chuẩn hoá đầu vào
# ----------------------------------------------------------------------------
def _fold(s: str) -> str:
    """Bỏ dấu tiếng Việt + hạ chữ thường để dò từ khoá lệnh."""
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D").lower()


_LATEX_FUNCS = ("sin", "cos", "tan", "cot", "ln", "log", "exp",
                "sqrt", "frac", "cdot", "times", "div", "left", "right",
                "pi", "le", "ge", "neq", "cdots", "ldots", "infty")


def _latex_to_plain(s: str) -> str:
    """Đổi các mẫu LaTeX phổ biến (từ OCR) về dạng SymPy đọc được."""
    s = s or ""
    s = s.replace("$", " ").replace("\\!", "").replace("\\,", " ").replace("\\;", " ")
    s = s.replace("\\left", "").replace("\\right", "")
    s = s.replace("\\cdot", "*").replace("\\times", "*").replace("\\div", "/")
    s = s.replace("\\pi", "pi").replace("\\infty", "oo")
    s = re.sub(r"\\leq?\b", "<=", s)
    s = re.sub(r"\\geq?\b", ">=", s)
    s = s.replace("\\neq", "!=")
    # \frac{a}{b} -> ((a)/(b))  (lặp để lồng nhau)
    for _ in range(6):
        new = re.sub(r"\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"((\1)/(\2))", s)
        if new == s:
            break
        s = new
    # \sqrt{a} -> sqrt(a) ; \sqrt[n]{a} -> (a)**(1/(n))
    s = re.sub(r"\\sqrt\s*\[([^\]]*)\]\s*\{([^{}]*)\}", r"((\2)**(1/(\1)))", s)
    for _ in range(4):
        new = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"sqrt(\1)", s)
        if new == s:
            break
        s = new
    # ^{...} -> **(...)
    s = re.sub(r"\^\s*\{([^{}]*)\}", r"**(\1)", s)
    # _{...} (chỉ số) -> bỏ, tránh gây lỗi
    s = re.sub(r"_\s*\{[^{}]*\}", "", s)
    s = s.replace("_", "")
    # \sin -> sin ...
    s = re.sub(r"\\(" + "|".join(_LATEX_FUNCS) + r")", r"\1", s)
    s = s.replace("{", "(").replace("}", ")")
    return s


_UNICODE_MAP = {
    "×": "*", "·": "*", "⋅": "*", "÷": "/", "–": "-", "—": "-", "−": "-",
    "√": " sqrt ", "π": "pi", "∞": "oo", "≤": "<=", "≥": ">=", "≠": "!=",
    "⇔": "=", "“": '"', "”": '"', "’": "'",
    "⁰": "**0", "¹": "**1", "²": "**2", "³": "**3", "⁴": "**4",
    "⁵": "**5", "⁶": "**6", "⁷": "**7", "⁸": "**8", "⁹": "**9",
}


def _normalize(s: str) -> str:
    s = _latex_to_plain(s)
    for k, v in _UNICODE_MAP.items():
        s = s.replace(k, v)
    # sqrt theo sau là số/biến mà không có ngoặc: "sqrt 2" -> sqrt(2)
    s = re.sub(r"sqrt\s+([0-9a-zA-Z]+)", r"sqrt(\1)", s)
    # dấu phẩy thập phân VN giữa 2 chữ số -> dấu chấm
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    return s.strip()


def _var_of(*exprs) -> "sp.Symbol":
    syms = set()
    for e in exprs:
        if e is not None:
            syms |= e.free_symbols
    if not syms:
        return sp.Symbol("x")
    for name in ("x", "y", "t", "n"):
        for sym in syms:
            if sym.name == name:
                return sym
    return sorted(syms, key=lambda s: s.name)[0]


def _parse(expr_str: str, *, evaluate: bool = True):
    expr_str = _normalize(expr_str)
    # Only accept the arithmetic grammar handled by the symbolic engine.
    if (not re.fullmatch(r"[a-zA-Z0-9+*/^().\s-]{1,512}", expr_str)
            or re.search(r"(?<!\d)\.(?!\d)|[A-Za-z)]\.", expr_str)
            or any(name.lower() not in _ALLOWED_ALPHA for name in re.findall(r"[a-zA-Z]+", expr_str))):
        raise ValueError("Unsupported expression")
    local = {"e": sp.E, "E": sp.E, "pi": sp.pi, "oo": sp.oo, "I": sp.I}
    return parse_expr(expr_str, transformations=_TRANSFORMS, local_dict=local, evaluate=evaluate)


def _tex(e) -> str:
    """LaTeX của biểu thức (để frontend render KaTeX)."""
    try:
        return sp.latex(e)
    except Exception:
        return str(e)


def L(e) -> str:
    r"""Bọc biểu thức trong \( \) cho KaTeX."""
    return r"\(" + _tex(e) + r"\)"


_fmt = _tex  # tương thích ngược


def _step(title: str, explanation: str) -> dict:
    return {"title": title, "explanation": explanation}


# ----------------------------------------------------------------------------
# Các handler theo dạng bài
# ----------------------------------------------------------------------------
def _solve_equation(body: str) -> dict | None:
    if "=" not in body:
        return None
    lhs_s, rhs_s = body.split("=", 1)
    # Preserve denominators/radicals until the domain has been determined.
    # Otherwise x/x simplifies to 1 and its exclusion x != 0 is lost.
    lhs, rhs = _parse(lhs_s, evaluate=False), _parse(rhs_s, evaluate=False)
    if len(lhs.free_symbols | rhs.free_symbols) > 1:
        return None  # Parameter-dependent cases need assumptions not supplied here.
    var = _var_of(lhs, rhs)
    vt = _tex(var)
    from sympy.calculus.util import continuous_domain
    domain = continuous_domain(lhs, var, sp.S.Reals).intersect(
        continuous_domain(rhs, var, sp.S.Reals))
    expr = sp.expand(lhs - rhs)
    steps = [_step("Đưa về một vế",
                   rf"Phương trình: \({_tex(lhs)} = {_tex(rhs)}\)" + "\n" +
                   rf"Chuyển vế: \({_tex(expr)} = 0\)")]

    solution_set = sp.solveset(expr, var, domain=domain)
    if solution_set.has(sp.ConditionSet):
        return None
    recognized = rf"\({_tex(lhs)} = {_tex(rhs)}\)"
    if domain != sp.S.Reals:
        steps.append(_step("Điều kiện xác định", rf"\({vt} \in {_tex(domain)}\)"))
    if solution_set == sp.S.EmptySet:
        answer = "Vô nghiệm (trên ℝ)"
        steps.append(_step("Kết luận", answer))
        return _pack("Giải phương trình", recognized, steps, answer)
    if not isinstance(solution_set, sp.FiniteSet):
        answer = rf"\({vt} \in {_tex(solution_set)}\)"
        steps.append(_step("Tập nghiệm", answer))
        return _pack("Giải phương trình", recognized, steps, answer)

    # The set solver is authoritative; the branches below explain finite roots.
    sols = list(solution_set)
    poly = sp.Poly(expr, var) if expr.free_symbols == {var} and expr.is_polynomial(var) else None
    if poly is not None and poly.degree() == 1:
        a, b = poly.all_coeffs()
        root = sp.simplify(-b / a)
        steps.append(_step("Giải phương trình bậc nhất",
                           rf"\({_tex(a)}{vt} + {_tex(b)} = 0 \Rightarrow {vt} = {_tex(root)}\)"))
    elif poly is not None and poly.degree() == 2:
        a, b, c = poly.all_coeffs()
        disc = sp.simplify(b**2 - 4*a*c)
        steps.append(_step("Xác định hệ số",
                           rf"\(a = {_tex(a)},\ b = {_tex(b)},\ c = {_tex(c)}\)"))
        steps.append(_step("Tính biệt thức Δ",
                           rf"\(\Delta = b^2 - 4ac = {_tex(disc)}\)"))
        if disc == 0:
            r = sp.simplify(-b / (2*a))
            steps.append(_step("Δ = 0 ⇒ nghiệm kép",
                               rf"\({vt} = -\dfrac{{b}}{{2a}} = {_tex(r)}\)"))
        else:
            r1 = sp.simplify((-b + sp.sqrt(disc)) / (2*a))
            r2 = sp.simplify((-b - sp.sqrt(disc)) / (2*a))
            steps.append(_step("Δ > 0 ⇒ hai nghiệm phân biệt",
                               rf"\({vt} = \dfrac{{-b \pm \sqrt{{\Delta}}}}{{2a}}\)" + "\n"
                               + rf"\({vt}_1 = {_tex(r1)}\)" + "\n" + rf"\({vt}_2 = {_tex(r2)}\)"))
    else:
        factored = sp.factor(expr)
        if factored != expr:
            steps.append(_step("Phân tích thành nhân tử", rf"\({_tex(factored)} = 0\)"))
        steps.append(_step("Nghiệm", "Giải ra: " +
                           (", ".join(rf"\({vt} = {_tex(s)}\)" for s in sols) if sols else "vô nghiệm")))

    # Xác minh bằng cách thế lại (đặc trưng của kernel: luôn kiểm chứng)
    for root in sols:
        if sp.simplify((lhs - rhs).subs(var, root)) != 0:
            return None  # Do not present a candidate that cannot be checked.

    answer = ("Vô nghiệm (trên ℝ)" if not sols
              else "; ".join(rf"\({vt} = {_tex(s)}\)" for s in sols))
    return _pack("Giải phương trình", rf"\({_tex(lhs)} = {_tex(rhs)}\)", steps, answer)


def _solve_inequality(body: str) -> dict | None:
    m = re.search(r"(<=|>=|<|>)", body)
    if not m:
        return None
    lhs = _parse(body[:m.start()])
    rhs = _parse(body[m.end():])
    op = m.group(1)
    var = _var_of(lhs, rhs)
    rel = {"<=": sp.Le, ">=": sp.Ge, "<": sp.Lt, ">": sp.Gt}[op]
    ineq = rel(lhs, rhs)
    vt = _tex(var)
    ot = {"<=": r"\le", ">=": r"\ge", "<": "<", ">": ">"}[op]
    try:
        sol = sp.solve_univariate_inequality(ineq, var, relational=False)
    except Exception:
        sol = sp.reduce_inequalities(ineq, var)
    steps = [
        _step("Bất phương trình", rf"\({_tex(lhs)} {ot} {_tex(rhs)}\)"),
        _step("Chuyển vế", rf"\({_tex(sp.expand(lhs - rhs))} {ot} 0\)"),
        _step("Tập nghiệm", rf"\({vt} \in {_tex(sol)}\)"),
    ]
    return _pack("Giải bất phương trình", rf"\({_tex(lhs)} {ot} {_tex(rhs)}\)", steps, rf"\({vt} \in {_tex(sol)}\)")


def _derivative(body: str) -> dict | None:
    expr = _parse(body)
    var = _var_of(expr)
    vt = _tex(var)
    d = sp.diff(expr, var)
    ds = sp.simplify(d)
    steps = [_step("Hàm số", rf"\(f({vt}) = {_tex(expr)}\)"),
             _step("Tính đạo hàm", rf"\(f'({vt}) = {_tex(d)}\)")]
    if ds != d:
        steps.append(_step("Rút gọn", rf"\(f'({vt}) = {_tex(ds)}\)"))
    return _pack("Tính đạo hàm", rf"\(f({vt}) = {_tex(expr)}\)", steps, rf"\(f'({vt}) = {_tex(ds)}\)")


def _integral(body: str, definite=None) -> dict | None:
    expr = _parse(body)
    var = _var_of(expr)
    vt = _tex(var)
    if definite:
        lo, hi = definite
        a, b = _parse(lo), _parse(hi)
        F = sp.integrate(expr, var)
        val = sp.simplify(sp.integrate(expr, (var, a, b)))
        steps = [
            _step("Nguyên hàm", rf"\(\int {_tex(expr)}\,d{vt} = {_tex(F)} + C\)"),
            _step("Thay cận", rf"\(\left[{_tex(F)}\right]_{{{_tex(a)}}}^{{{_tex(b)}}} = {_tex(F.subs(var, b))} - {_tex(F.subs(var, a))}\)"),
            _step("Kết quả", rf"\(= {_tex(val)}\)"),
        ]
        return _pack("Tính tích phân", rf"\(\int_{{{_tex(a)}}}^{{{_tex(b)}}} {_tex(expr)}\,d{vt}\)", steps, L(val))
    F = sp.integrate(expr, var)
    steps = [_step("Hàm dưới dấu tích phân", L(expr)),
             _step("Tìm nguyên hàm", rf"\(\int {_tex(expr)}\,d{vt} = {_tex(F)} + C\)")]
    return _pack("Tìm nguyên hàm", rf"\(\int {_tex(expr)}\,d{vt}\)", steps, rf"\({_tex(F)} + C\)")


def _limit(body: str, point: str, direction: str = "+-", variable: str = "x") -> dict | None:
    expr = _parse(body)
    var = sp.Symbol(variable)
    if expr.free_symbols - {var}:
        return None
    vt = _tex(var)
    p = _parse(point)
    target = _tex(p) + (rf"^{{{direction}}}" if direction in ("+", "-") and p.is_finite else "")
    lt = rf"\lim_{{{vt} \to {target}}} {_tex(expr)}"
    steps = [_step("Biểu thức", rf"\({lt}\)")]
    if p.is_finite and direction == "+-":
        left = sp.limit(expr, var, p, dir="-")
        right = sp.limit(expr, var, p, dir="+")
        if any(value.has(sp.Limit, sp.AccumBounds) or value in (sp.nan, sp.zoo) for value in (left, right)):
            return None
        steps.extend([
            _step("Giới hạn bên trái", L(left)),
            _step("Giới hạn bên phải", L(right)),
        ])
        if left != right:
            if (left - right).equals(0) is not False:
                return None
            answer = "Giới hạn hai phía không tồn tại vì hai giới hạn một phía khác nhau."
            steps.append(_step("Kết luận", answer))
            return _pack("Tính giới hạn", rf"\({lt}\)", steps, answer)
        lim = left
    else:
        lim = sp.limit(expr, var, p, dir=direction if direction in ("+", "-") else "+")
    if lim.has(sp.Limit, sp.AccumBounds) or lim in (sp.nan, sp.zoo):
        return None
    steps.append(_step("Kết quả", rf"\(= {_tex(lim)}\)"))
    return _pack("Tính giới hạn", rf"\({lt}\)", steps, L(lim))


def _factor(body: str) -> dict | None:
    expr = _parse(body)
    f = sp.factor(expr)
    steps = [_step("Biểu thức", L(expr)),
             _step("Phân tích thành nhân tử", L(f))]
    return _pack("Phân tích thành nhân tử", L(expr), steps, L(f))


def _expand(body: str) -> dict | None:
    expr = _parse(body)
    e = sp.expand(expr)
    steps = [_step("Biểu thức", L(expr)), _step("Khai triển", L(e))]
    return _pack("Khai triển", L(expr), steps, L(e))


def _simplify(body: str) -> dict | None:
    expr = _parse(body)
    e = sp.simplify(expr)
    steps = [_step("Biểu thức", L(expr)), _step("Rút gọn", L(e))]
    return _pack("Rút gọn biểu thức", L(expr), steps, L(e))


def _evaluate(body: str) -> dict | None:
    if "=" in body or re.search(r"[a-zA-Z]", _normalize(body).replace("sqrt", "").replace("pi", "")):
        return None  # có ẩn -> không phải tính số
    expr = _parse(body)
    val = sp.simplify(expr)
    num = sp.N(val, 10)
    if val != num and not val.is_Integer:
        ans = rf"\({_tex(val)} \approx {_tex(num)}\)"
    else:
        ans = L(val)
    steps = [_step("Phép tính", L(expr)), _step("Kết quả", ans)]
    return _pack("Tính giá trị biểu thức", L(expr), steps, ans)


def _solve_system(parts: list[str]) -> dict | None:
    eqs = []
    for p in parts:
        if "=" not in p:
            return None
        l, r = p.split("=", 1)
        eqs.append(sp.Eq(_parse(l), _parse(r)))
    syms = sorted({s for e in eqs for s in e.free_symbols}, key=lambda s: s.name)
    if not syms:
        return None
    sol = sp.solve(eqs, syms, dict=True)
    recognized = " ; ".join(rf"\({_tex(e.lhs)} = {_tex(e.rhs)}\)" for e in eqs)
    steps = [_step("Hệ phương trình", "\n".join(rf"\({_tex(e.lhs)} = {_tex(e.rhs)}\)" for e in eqs))]
    if not sol:
        steps.append(_step("Kết luận", "Hệ vô nghiệm."))
        return _pack("Giải hệ phương trình", recognized, steps, "Vô nghiệm")
    ans = " ; ".join(", ".join(rf"\({_tex(k)} = {_tex(v)}\)" for k, v in s.items()) for s in sol)
    steps.append(_step("Nghiệm", ans))
    return _pack("Giải hệ phương trình", recognized, steps, ans)


def _pack(title, recognized, steps, answer) -> dict:
    return {
        "subject": "math",
        "title": title,
        "recognized_problem": recognized,
        "steps": steps,
        "answer": str(answer),
        "notes": ["Giải bằng bộ máy ký hiệu (SymPy) — đáp số được tính chính xác theo luật, không do AI suy đoán."],
        "source": "math-kernel",
    }


# ----------------------------------------------------------------------------
# Bộ phân loại + điều phối
# ----------------------------------------------------------------------------
_CONNECTORS = {
    "cua", "cho", "so", "ham", "sau", "day", "bieu", "thuc", "gia", "tri",
    "cac", "la", "voi", "phai", "theo", "bang", "khi", "ta", "co",
}
_ALLOWED_ALPHA = {
    "x", "y", "z", "t", "n", "a", "b", "c", "k", "m", "e", "pi", "oo", "i",
    "sqrt", "sin", "cos", "tan", "cot", "sec", "csc", "ln", "log", "exp", "abs",
}


def _strip_connectors(body: str) -> str:
    """Bỏ các từ nối tiếng Việt lọt vào biểu thức (của, hàm, cho...)."""
    out = []
    for tok in re.split(r"(\s+)", body):
        core = tok.strip()
        if core and _fold(core) in _CONNECTORS:
            continue
        out.append(tok)
    return "".join(out).strip()


def _looks_mathy(normalized: str) -> bool:
    """Chuỗi chỉ gồm số/toán tử/biến-hàm hợp lệ -> an toàn để tính như biểu thức."""
    if not re.search(r"[0-9]|[+\-*/^]", normalized):
        return False
    for word in re.findall(r"[a-zA-Z]+", normalized):
        if word.lower() not in _ALLOWED_ALPHA:
            return False
    return True


def _strip_command(folded_text: str, original: str) -> str:
    """Bỏ cụm lệnh tiếng Việt ở đầu để lấy biểu thức."""
    patterns = [
        r"^\s*(hay|h[aã]y)?\s*",
        r"(giai|tim|tinh|rut gon|phan tich|khai trien)\s+",
        r"(phuong trinh|bat phuong trinh|he phuong trinh|he|dao ham|nguyen ham|tich phan|gioi han|thanh nhan tu|nhan tu|bieu thuc|gia tri)\s*",
        r"(sau|sau day|cua)?\s*[:：]?\s*",
    ]
    # Cắt theo vị trí tương ứng trên chuỗi gốc bằng độ dài đã khớp trên folded
    cut = 0
    probe = folded_text
    for pat in patterns:
        m = re.match(pat, probe)
        if m:
            cut += m.end()
            probe = probe[m.end():]
    return original[cut:].strip() if cut < len(original) else original.strip()


def solve_math(problem: str, subject: str = "auto") -> dict | None:
    """Thử giải bằng kernel ký hiệu. None nếu không nhận dạng được dạng bài."""
    if sp is None or not (problem or "").strip():
        return None
    if subject not in ("auto", "math"):
        return None

    raw = unicodedata.normalize("NFC", problem.strip())
    folded = _fold(raw)

    try:
        # --- Giới hạn ---
        if "gioi han" in folded or re.search(r"(?<![A-Za-z])\\?lim(?![A-Za-z])", folded):
            mp = re.search(
                r"(?P<var>[xytn])\s*(?:->|→|\\to\b|tien\s+(?:den|toi)|den|toi|to)\s*"
                r"(?P<point>[+-]?(?:\\infty|infty|oo|∞|pi|\d+(?:\.\d+)?))"
                r"(?P<side>\s*\^?\s*(?:\{[+-]\}|[+-]))?", folded)
            if not mp:
                return None  # A missing approach point must not silently mean 0.
            point = mp.group("point").replace("infty", "oo").replace("\\", "").replace("∞", "oo")
            body = raw[:mp.start()] + raw[mp.end():]
            body = re.sub(r"\\?lim\s*(?:_\s*\{\s*\})?", "", body, flags=re.IGNORECASE)
            body = _strip_command(_fold(body), body)
            side = mp.group("side") or ""
            direction = "-" if "-" in side else "+" if "+" in side else "+-"
            return _limit(_strip_connectors(body), point, direction, mp.group("var"))

        # --- Tích phân ---
        if "tich phan" in folded or "∫" in raw or "nguyen ham" in folded:
            body = raw.replace("∫", " ")
            mb = re.search(r"(?:từ|tu)\s+([0-9a-zA-Z\.\-]+)\s+(?:đến|den|tới|toi|->)\s+([0-9a-zA-Z\.\-]+)",
                           body, flags=re.IGNORECASE)
            definite = None
            if mb:
                definite = (mb.group(1), mb.group(2))
                body = (body[:mb.start()] + " " + body[mb.end():])
            body = _strip_command(_fold(body), body)
            body = re.sub(r"(?i)d\s*x\s*$", "", body.strip()).strip()
            body = _strip_connectors(body)
            return _integral(body, definite=definite)

        # --- Đạo hàm ---
        if "dao ham" in folded or "f'(" in raw:
            body = _strip_command(folded, raw)
            body = re.sub(r"(?i)^f\s*\(\s*x\s*\)\s*=\s*", "", body)
            return _derivative(_strip_connectors(body))

        # --- Hệ phương trình ---
        if "he phuong trinh" in folded or re.search(r"\bhe\b", folded):
            body = _strip_command(folded, raw)
            parts = re.split(r"[;\n]|\bva\b", body)
            parts = [p.strip() for p in parts if "=" in p]
            if len(parts) >= 2:
                return _solve_system(parts)

        # --- Phân tích nhân tử / khai triển ---
        if "nhan tu" in folded:
            return _factor(_strip_command(folded, raw))
        if "khai trien" in folded:
            return _expand(_strip_command(folded, raw))

        # --- Rút gọn ---
        if "rut gon" in folded:
            return _simplify(_strip_command(folded, raw))

        body = _normalize(_strip_command(folded, raw))

        # --- Bất phương trình (có dấu so sánh) ---
        if re.search(r"(<=|>=|<|>)", body) and "=" not in re.sub(r"(<=|>=)", "", body):
            return _solve_inequality(_normalize(body))

        # --- Phương trình (có dấu =) ---
        if "=" in body:
            return _solve_equation(body)

        # --- "giải ..." mà không có = nhưng là biểu thức: thử rút gọn/tính ---
        if "giai" in folded or "tinh" in folded:
            # có ẩn -> rút gọn; không ẩn -> tính số
            ev = _evaluate(_strip_connectors(body))
            if ev is not None:
                return ev
            return _simplify(_strip_connectors(body))

        # --- Biểu thức trần (không có từ khoá lệnh) chỉ gồm toán: tính/rút gọn ---
        if _looks_mathy(_normalize(body)):
            ev = _evaluate(body)
            if ev is not None:
                return ev
            return _simplify(body)

        return None
    except Exception:
        # Kernel không chắc -> nhường AI
        return None
