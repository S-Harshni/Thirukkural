"""Thirukkural web app: reader, audio, accounts, settings and Thirukkural AI search/tutor."""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from flask import Flask, render_template, session
from flask_login import current_user
from flask_wtf.csrf import CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix

from . import config as cfg
from .extensions import csrf, db, limiter, login_manager, oauth
from .library import COMMENTATORS, load_library
from .models import DEFAULT_PREFS, User, clean_prefs

ROOT = Path(__file__).resolve().parents[1]

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; media-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def current_prefs() -> dict:
    if current_user.is_authenticated:
        return current_user.prefs
    return clean_prefs(session.get("prefs") or DEFAULT_PREFS)


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=str(ROOT / "static"), template_folder=str(ROOT / "templates"),
                instance_path=str(ROOT / "instance"))
    app.config.update(cfg.from_env())
    if overrides:
        app.config.update(overrides)
    Path(app.config["INSTANCE_DIR"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["AUDIO_CACHE_DIR"]).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO)

    if app.config.get("PRODUCTION"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to continue."
    login_manager.login_message_category = "info"
    oauth.init_app(app)

    app.config["GOOGLE_ENABLED"] = bool(app.config["GOOGLE_CLIENT_ID"] and app.config["GOOGLE_CLIENT_SECRET"])
    app.config["PHONE_ENABLED"] = bool(app.config["TWILIO_ACCOUNT_SID"] and app.config["TWILIO_AUTH_TOKEN"]
                                       and app.config["TWILIO_FROM"])
    if app.config["GOOGLE_ENABLED"] and "google" not in oauth._registry:
        oauth.register(
            name="google",
            client_id=app.config["GOOGLE_CLIENT_ID"],
            client_secret=app.config["GOOGLE_CLIENT_SECRET"],
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )

    from .ai import KuralAI
    app.extensions["library"] = load_library()
    app.extensions["kuralai"] = app.config.get("KURALAI") or KuralAI(
        semantic=app.config["SEMANTIC_SEARCH"], llm_url=app.config["LLM_URL"], llm_model=app.config["LLM_MODEL"])

    from .account import bp as account_bp
    from .ask import bp as ask_bp
    from .audio import bp as audio_bp
    from .auth import bp as auth_bp
    from .reader import bp as reader_bp

    for bp in (reader_bp, auth_bp, account_bp, ask_bp, audio_bp):
        app.register_blueprint(bp)

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    @app.context_processor
    def inject_globals():
        lib = app.extensions["library"]
        return {
            "prefs": current_prefs(),
            "commentators": COMMENTATORS,
            "paals": lib.paals,
            "google_enabled": app.config["GOOGLE_ENABLED"],
            "phone_enabled": app.config["PHONE_ENABLED"],
            "today": date.today(),
        }

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("Content-Security-Policy", CSP)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if app.config.get("PRODUCTION"):
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp

    def error_page(code: int, title: str, message: str):
        return render_template("error.html", code=code, title=title, message=message), code

    @app.errorhandler(404)
    def not_found(_e):
        return error_page(404, "Page not found", "That page is not in the book. Try a couplet number or the search.")

    @app.errorhandler(429)
    def too_many(_e):
        return error_page(429, "Slow down", "Too many requests from your connection. Please wait a minute and try again.")

    @app.errorhandler(CSRFError)
    def csrf_error(_e):
        return error_page(400, "Form expired", "Your form session expired. Go back, reload the page and try again.")

    @app.errorhandler(500)
    def server_error(_e):
        return error_page(500, "Something went wrong", "An unexpected error occurred. It has been logged.")

    @app.cli.command("init-db")
    def init_db_command():
        """Create database tables."""
        db.create_all()
        print("Database tables created.")

    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
        with app.app_context():
            db.create_all()

    return app
