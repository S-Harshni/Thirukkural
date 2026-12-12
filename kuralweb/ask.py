"""Ask / Search page and JSON APIs over Thirukkural AI."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request

from .ai import MAX_QUERY, METHODS
from .extensions import csrf, limiter

bp = Blueprint("ask", __name__)


def ai():
    return current_app.extensions["kuralai"]


def _kurals(numbers: list[int]):
    library = current_app.extensions["library"]
    return [library.kurals[n] for n in numbers if n in library.kurals]


@bp.route("/ask")
@limiter.limit("40 per minute")
def ask():
    engine = ai()
    q = (request.args.get("q") or "").strip()[:MAX_QUERY]
    method = request.args.get("method") or "bm25"
    if method not in engine.methods():
        method = "bm25"
    lang = request.args.get("lang") or "auto"
    results, used, tutor = [], method, None
    if q:
        numbers, used = engine.search(q, method, k=10)
        results = _kurals(numbers)
        tutor = engine.ask(q, None if lang == "auto" else lang)
    return render_template(
        "ask.html", q=q, method=used, lang=lang, methods={m: METHODS[m] for m in engine.methods()},
        results=results, tutor=tutor, cited=_kurals(tutor.cited) if tutor else [],
        status=engine.status(), examples=engine.recorded_examples(),
        library=current_app.extensions["library"],
    )


@bp.route("/api/search")
@limiter.limit("60 per minute")
def api_search():
    engine = ai()
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"error": "Missing query parameter q"}), 400
    method = request.args.get("method") or "bm25"
    if method not in METHODS:
        return jsonify({"error": f"method must be one of {sorted(METHODS)}"}), 400
    k = max(1, min(request.args.get("k", default=10, type=int) or 10, 30))
    numbers, used = engine.search(q, method, k=k)
    return jsonify({
        "query": q[:MAX_QUERY], "method": used, "requested_method": method,
        "results": [{"no": x.no, "tamil": [x.line1, x.line2], "translation": x.translation,
                     "explanation": x.explanation, "chapter": x.chapter_no} for x in _kurals(numbers)],
    })


@bp.route("/api/ask", methods=["POST"])
@csrf.exempt  # JSON API for scripts: no cookies are read or changed, so CSRF does not apply; rate limited instead
@limiter.limit("15 per minute")
def api_ask():
    body = request.get_json(silent=True) or {}
    q = str(body.get("q") or "").strip()
    if not q:
        return jsonify({"error": "Missing field q"}), 400
    lang = body.get("lang")
    return jsonify({"question": q[:MAX_QUERY], **ai().ask(q, lang if lang in ("en", "hi", "ta") else None).as_dict()})


@bp.route("/api/status")
def api_status():
    return jsonify(ai().status())
