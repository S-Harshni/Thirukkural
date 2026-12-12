"""Accounts: email + password always; Google OAuth when configured; phone OTP only when Twilio is configured."""
from __future__ import annotations

import re
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

import requests
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, limiter, oauth
from .models import PhoneOTP, User, clean_prefs, utcnow

bp = Blueprint("auth", __name__)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE = re.compile(r"^\+[1-9]\d{7,14}$")
MIN_PASSWORD = 8
OTP_TTL = timedelta(minutes=10)
OTP_MAX_ATTEMPTS = 5
OTP_PER_PHONE_PER_HOUR = 3


def _safe_next(default: str = "reader.index") -> str:
    target = request.values.get("next") or ""
    parts = urlsplit(target)
    if target.startswith("/") and not target.startswith("//") and not parts.netloc and not parts.scheme:
        return target
    return url_for(default)


def _sign_in(user: User, message: str) -> None:
    guest_prefs = session.get("prefs")
    login_user(user, remember=True)
    if guest_prefs and user.created_at and (utcnow() - user.created_at).total_seconds() < 60:
        user.apply_prefs(clean_prefs(guest_prefs))  # a new account keeps the settings chosen as a guest
        db.session.commit()
    flash(message, "success")


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("reader.index"))
    email = ""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        user = User.query.filter_by(email=email).first() if email else None
        if user and user.check_password(password):
            _sign_in(user, "Welcome back.")
            return redirect(_safe_next())
        flash("That email and password do not match an account.", "error")
    return render_template("auth/login.html", email=email, pending_phone=session.get("pending_phone"))


@bp.route("/signup", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("reader.index"))
    form = {"name": "", "email": ""}
    errors: dict[str, str] = {}
    if request.method == "POST":
        form = {"name": (request.form.get("name") or "").strip()[:120], "email": (request.form.get("email") or "").strip().lower()}
        password = request.form.get("password") or ""
        if not EMAIL.match(form["email"]):
            errors["email"] = "Enter a valid email address."
        elif User.query.filter_by(email=form["email"]).first():
            errors["email"] = "An account with this email already exists. Sign in instead."
        if len(password) < MIN_PASSWORD:
            errors["password"] = f"Use at least {MIN_PASSWORD} characters."
        elif password != (request.form.get("confirm") or ""):
            errors["confirm"] = "The passwords do not match."
        if not errors:
            user = User(email=form["email"], name=form["name"] or None)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            _sign_in(user, "Your account is ready.")
            return redirect(_safe_next())
    return render_template("auth/signup.html", form=form, errors=errors, min_password=MIN_PASSWORD), (400 if errors else 200)


@bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("You have signed out.", "success")
    return redirect(url_for("reader.index"))


# ---------- Google ----------
@bp.route("/auth/google")
@limiter.limit("20 per minute")
def google_login():
    if not current_app.config["GOOGLE_ENABLED"]:
        abort(404)
    return oauth.google.authorize_redirect(url_for("auth.google_callback", _external=True))


@bp.route("/auth/google/callback")
@limiter.limit("20 per minute")
def google_callback():
    if not current_app.config["GOOGLE_ENABLED"]:
        abort(404)
    try:
        token = oauth.google.authorize_access_token()
        info = token.get("userinfo") or oauth.google.userinfo()
    except Exception:
        current_app.logger.exception("Google sign-in failed")
        flash("Google sign-in did not complete. Please try again.", "error")
        return redirect(url_for("auth.login"))
    sub, email = info.get("sub"), (info.get("email") or "").lower()
    if not sub:
        flash("Google did not return an account id.", "error")
        return redirect(url_for("auth.login"))
    user = User.query.filter_by(oauth_provider="google", oauth_sub=sub).first()
    if not user and email and info.get("email_verified"):
        user = User.query.filter_by(email=email).first()  # link only a verified Google email
        if user and not user.oauth_provider:
            user.oauth_provider, user.oauth_sub = "google", sub
    if not user:
        user = User(email=email or None, name=info.get("name") or None, oauth_provider="google", oauth_sub=sub)
        db.session.add(user)
    db.session.commit()
    _sign_in(user, "Signed in with Google.")
    return redirect(url_for("reader.index"))


# ---------- Phone OTP (Twilio) ----------
def _require_phone():
    if not current_app.config["PHONE_ENABLED"]:
        abort(404)


def send_sms(phone: str, code: str) -> bool:
    cfg = current_app.config
    try:
        resp = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{cfg['TWILIO_ACCOUNT_SID']}/Messages.json",
            data={"From": cfg["TWILIO_FROM"], "To": phone, "Body": f"Your Thirukkural sign-in code is {code}"},
            auth=(cfg["TWILIO_ACCOUNT_SID"], cfg["TWILIO_AUTH_TOKEN"]), timeout=10,
        )
    except requests.RequestException:
        current_app.logger.exception("Twilio request failed")
        return False
    if resp.status_code >= 400:
        current_app.logger.error("Twilio error %s: %s", resp.status_code, resp.text[:500])  # never shown to users
        return False
    return True


@bp.route("/auth/phone", methods=["POST"])
@limiter.limit("3 per 10 minutes")
def phone_start():
    _require_phone()
    phone = re.sub(r"[\s()-]", "", request.form.get("phone") or "")
    if not PHONE.match(phone):
        flash("Enter the number in international format, for example +919876543210.", "error")
        return redirect(url_for("auth.login"))
    recent = PhoneOTP.query.filter(PhoneOTP.phone == phone, PhoneOTP.created_at > utcnow() - timedelta(hours=1)).count()
    if recent >= OTP_PER_PHONE_PER_HOUR:
        flash("Too many codes were requested for this number. Try again in an hour.", "error")
        return redirect(url_for("auth.login"))
    code = f"{secrets.randbelow(1_000_000):06d}"
    PhoneOTP.query.filter_by(phone=phone, used=False).update({"used": True})  # only the newest code is valid
    db.session.add(PhoneOTP(phone=phone, code_hash=generate_password_hash(code), expires_at=utcnow() + OTP_TTL))
    db.session.commit()
    if not current_app.extensions.get("send_sms", send_sms)(phone, code):
        flash("We could not send a code right now. Please try again later.", "error")
        return redirect(url_for("auth.login"))
    session["pending_phone"] = phone
    flash("We sent a 6-digit code. It is valid for 10 minutes.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/auth/phone/verify", methods=["POST"])
@limiter.limit("10 per 10 minutes")
def phone_verify():
    _require_phone()
    phone = session.get("pending_phone") or ""
    code = (request.form.get("code") or "").strip()
    otp = PhoneOTP.query.filter_by(phone=phone, used=False).order_by(PhoneOTP.created_at.desc()).first() if phone else None
    if not otp or otp.expires_at < utcnow():
        flash("That code has expired. Request a new one.", "error")
        return redirect(url_for("auth.login"))
    otp.attempts += 1
    if not (code.isdigit() and len(code) == 6 and check_password_hash(otp.code_hash, code)):
        if otp.attempts >= OTP_MAX_ATTEMPTS:
            otp.used = True
            session.pop("pending_phone", None)
            flash("Too many wrong codes. Request a new one.", "error")
        else:
            flash(f"Wrong code. {OTP_MAX_ATTEMPTS - otp.attempts} attempts left.", "error")
        db.session.commit()
        return redirect(url_for("auth.login"))
    otp.used = True
    user = User.query.filter_by(phone=phone).first()
    if not user:
        user = User(phone=phone)
        db.session.add(user)
    user.phone_verified = True
    db.session.commit()
    session.pop("pending_phone", None)
    _sign_in(user, "Signed in with your phone.")
    return redirect(url_for("reader.index"))
