from __future__ import annotations

from datetime import UTC, datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db
from .library import COMMENTATORS, DEFAULT_COMMENTATOR

THEMES = ("system", "dark", "light")
SPEECH_RATES = (0.8, 0.9, 1.0, 1.1, 1.2, 1.3)
DEFAULT_PREFS = {"theme": "system", "commentator": DEFAULT_COMMENTATOR, "show_english": True, "speech_rate": 1.0}


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def clean_prefs(raw: dict) -> dict:
    """Validate a prefs dict (from a form, JSON or the session) and fill in defaults."""
    out = dict(DEFAULT_PREFS)
    if raw.get("theme") in THEMES:
        out["theme"] = raw["theme"]
    if raw.get("commentator") in COMMENTATORS:
        out["commentator"] = raw["commentator"]
    if "show_english" in raw:
        v = raw["show_english"]
        out["show_english"] = v if isinstance(v, bool) else str(v).lower() in {"1", "true", "on", "yes"}
    try:
        rate = float(raw.get("speech_rate", out["speech_rate"]))
        out["speech_rate"] = min(SPEECH_RATES, key=lambda r: abs(r - rate))
    except (TypeError, ValueError):
        pass
    return out


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, index=True)
    password_hash = db.Column(db.String(255))
    name = db.Column(db.String(120))
    phone = db.Column(db.String(32), unique=True, index=True)
    phone_verified = db.Column(db.Boolean, default=False)
    oauth_provider = db.Column(db.String(50))
    oauth_sub = db.Column(db.String(255), index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    theme = db.Column(db.String(10), default="system", nullable=False)
    commentator = db.Column(db.String(32), default=DEFAULT_COMMENTATOR, nullable=False)
    show_english = db.Column(db.Boolean, default=True, nullable=False)
    speech_rate = db.Column(db.Float, default=1.0, nullable=False)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)

    @property
    def prefs(self) -> dict:
        return clean_prefs({"theme": self.theme, "commentator": self.commentator, "show_english": self.show_english,
                            "speech_rate": self.speech_rate})

    def apply_prefs(self, prefs: dict) -> None:
        for key, value in clean_prefs(prefs).items():
            setattr(self, key, value)

    @property
    def display_name(self) -> str:
        return self.name or (self.email or self.phone or "Reader").split("@")[0]


class PhoneOTP(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(32), index=True, nullable=False)
    code_hash = db.Column(db.String(255), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False)
    attempts = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
