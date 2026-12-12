"""Tamil narration with gTTS.

The client asks for a couplet or a chapter by number; the server builds the text itself, so nobody can send
arbitrary text through this endpoint. Files are cached on disk by name (k<number>.mp3 / c<number>.mp3), so each one
is synthesized at most once. Only cache misses count against the per-IP rate limit.
"""
from __future__ import annotations

import re
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, request, send_from_directory, url_for

from .extensions import limiter

bp = Blueprint("audio", __name__)
NAME = re.compile(r"^[kc]\d{1,4}\.mp3$")


def _target() -> tuple[str, str] | None:
    """(file name, text) for the JSON body {"kural": n} or {"chapter": n}."""
    library = current_app.extensions["library"]
    body = request.get_json(silent=True) or {}
    try:
        if "kural" in body:
            n = int(body["kural"])
            k = library.kurals.get(n)
            return (f"k{n}.mp3", f"{k.line1}\n{k.line2}") if k else None
        if "chapter" in body:
            n = int(body["chapter"])
            ch = library.chapters.get(n)
            return (f"c{n}.mp3", "\n".join(f"{k.line1}\n{k.line2}" for k in ch.kurals)) if ch else None
    except (TypeError, ValueError):
        return None
    return None


def _cache_dir() -> Path:
    return Path(current_app.config["AUDIO_CACHE_DIR"])


def _is_cached() -> bool:
    t = _target()
    return bool(t) and (_cache_dir() / t[0]).is_file()


def synthesize(text: str, path: Path) -> None:
    from gtts import gTTS
    gTTS(text=text, lang="ta").save(str(path))


@bp.route("/api/speak", methods=["POST"])
@limiter.limit("20 per minute;200 per day", exempt_when=_is_cached)
def speak():
    target = _target()
    if target is None:
        return jsonify({"error": "Send {\"kural\": 1-1330} or {\"chapter\": 1-133}."}), 400
    name, text = target
    path = _cache_dir() / name
    if not (path.is_file() and path.stat().st_size > 0):
        if not current_app.config["TTS_ENABLED"]:
            return jsonify({"error": "Narration is turned off on this server."}), 503
        tmp = path.with_suffix(".part")
        try:
            current_app.extensions.get("synthesize", synthesize)(text, tmp)
            tmp.replace(path)
        except Exception:
            current_app.logger.exception("TTS failed for %s", name)
            tmp.unlink(missing_ok=True)
            return jsonify({"error": "The speech service is unavailable right now. Please try again later."}), 502
    return jsonify({"audio": url_for("audio.file", name=name)})


@bp.route("/audio/<name>")
def file(name: str):
    if not NAME.match(name):
        abort(404)
    resp = send_from_directory(_cache_dir(), name, mimetype="audio/mpeg", max_age=60 * 60 * 24 * 30)
    return resp
