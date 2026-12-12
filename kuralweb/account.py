"""Settings: reading preferences for everyone (kept in the session for guests), account management when signed in."""
from __future__ import annotations

from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, logout_user

from . import current_prefs
from .auth import MIN_PASSWORD
from .extensions import db
from .models import SPEECH_RATES, THEMES, clean_prefs

bp = Blueprint("account", __name__)


def save_prefs(prefs: dict) -> dict:
    prefs = clean_prefs(prefs)
    if current_user.is_authenticated:
        current_user.apply_prefs(prefs)
        db.session.commit()
    else:
        session["prefs"] = prefs
    return prefs


@bp.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        form = request.form
        save_prefs({"theme": form.get("theme"), "commentator": form.get("commentator"),
                    "show_english": form.get("show_english") == "on", "speech_rate": form.get("speech_rate")})
        if current_user.is_authenticated and "name" in form:
            current_user.name = form.get("name", "").strip()[:120] or None
            db.session.commit()
        flash("Settings saved.", "success")
        return redirect(url_for("account.settings"))
    return render_template("settings.html", themes=THEMES, rates=SPEECH_RATES, min_password=MIN_PASSWORD)


@bp.route("/api/prefs", methods=["POST"])
def api_prefs():
    """Used by the theme toggle and the reader's commentary picker. CSRF token goes in the X-CSRFToken header."""
    body = request.get_json(silent=True) or {}
    return jsonify(save_prefs({**current_prefs(), **{k: v for k, v in body.items() if k in clean_prefs({})}}))


@bp.route("/settings/password", methods=["POST"])
@login_required
def change_password():
    current = request.form.get("current") or ""
    new = request.form.get("new") or ""
    if current_user.password_hash and not current_user.check_password(current):
        flash("Your current password is not correct.", "error")
    elif len(new) < MIN_PASSWORD:
        flash(f"Use at least {MIN_PASSWORD} characters for the new password.", "error")
    elif new != (request.form.get("confirm") or ""):
        flash("The new passwords do not match.", "error")
    else:
        current_user.set_password(new)
        db.session.commit()
        flash("Password updated.", "success")
    return redirect(url_for("account.settings") + "#security")


@bp.route("/settings/delete", methods=["POST"])
@login_required
def delete_account():
    if (request.form.get("confirm") or "").strip() != "DELETE":
        flash("Type DELETE to confirm.", "error")
        return redirect(url_for("account.settings") + "#danger")
    if current_user.password_hash and not current_user.check_password(request.form.get("password") or ""):
        flash("Your password is not correct.", "error")
        return redirect(url_for("account.settings") + "#danger")
    user = current_user._get_current_object()
    logout_user()
    db.session.delete(user)
    db.session.commit()
    session.pop("prefs", None)
    flash("Your account and its settings were deleted.", "success")
    return redirect(url_for("reader.index"))


@bp.route("/profile")
def profile():
    return redirect(url_for("account.settings"))
