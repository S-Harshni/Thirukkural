"""Flask app: reader routes, auth, CSRF, settings, search/ask APIs, narration and rate limits."""
import re

import pytest

from kuralweb import config as cfg
from kuralweb.extensions import db
from kuralweb.models import PhoneOTP, User
from tests.conftest import make_app, signup


# ---------- reader ----------
def test_home_shows_three_books_and_daily_couplet(client):
    html = client.get("/").get_data(as_text=True)
    for name in ("அறத்துப்பால்", "பொருட்பால்", "காமத்துப்பால்"):
        assert name in html
    assert "Couplet of the day" in html and "1,330" in html


def test_chapter_page_lists_its_ten_couplets(client):
    html = client.get("/chapter/1").get_data(as_text=True)
    assert "கடவுள் வாழ்த்து" in html and "The Praise of God" in html
    assert len(re.findall(r'id="kural-\d+"', html)) == 10
    assert "அகர முதல எழுத்தெல்லாம் ஆதி" in html


def test_every_chapter_renders(client):
    for no in (1, 38, 39, 108, 109, 133):
        assert client.get(f"/chapter/{no}").status_code == 200
    assert client.get("/chapter/0").status_code == 404
    assert client.get("/chapter/134").status_code == 404


def test_kural_permalink_and_jump_box(client):
    r = client.get("/kural/1330")
    assert r.status_code == 302 and r.headers["Location"].startswith("/chapter/133?k=1330")
    assert client.get("/kural/1331").status_code == 404
    assert client.get("/go?q=55").headers["Location"] == "/kural/55"
    assert client.get("/go?q=9999").status_code == 404
    assert client.get("/go?q=anger").headers["Location"].startswith("/ask?q=anger")


def test_legacy_part_urls_redirect(client):
    assert client.get("/part/x?page=40").headers["Location"] == "/chapter/40"
    assert client.get("/part/x?search=7").headers["Location"] == "/kural/7"
    assert client.get("/part/nothing").status_code == 404


def test_security_headers(client):
    r = client.get("/")
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"


# ---------- auth ----------
def test_signup_login_logout(client):
    r = signup(client)
    assert r.status_code == 302
    assert "Reader" in client.get("/").get_data(as_text=True)
    client.post("/logout")
    assert "Sign in" in client.get("/").get_data(as_text=True)
    r = client.post("/login", data={"email": "reader@example.com", "password": "kural-1330"})
    assert r.status_code == 302
    client.post("/logout")
    r = client.post("/login", data={"email": "reader@example.com", "password": "wrong"})
    assert "do not match" in r.get_data(as_text=True)


def test_signup_validation(client):
    r = signup(client, email="not-an-email")
    assert r.status_code == 400 and "valid email" in r.get_data(as_text=True)
    r = signup(client, password="short")
    assert r.status_code == 400 and "at least 8" in r.get_data(as_text=True)
    signup(client)
    client.post("/logout")
    r = signup(client)
    assert r.status_code == 400 and "already exists" in r.get_data(as_text=True)


def test_login_does_not_redirect_offsite(client):
    signup(client)
    client.post("/logout")
    r = client.post("/login?next=https://evil.example/", data={"email": "reader@example.com", "password": "kural-1330"})
    assert r.headers["Location"] == "/"
    r = client.post("/logout")
    r = client.post("/login?next=/chapter/5", data={"email": "reader@example.com", "password": "kural-1330"})
    assert r.headers["Location"] == "/chapter/5"


def test_logout_requires_post(client):
    assert client.get("/logout").status_code == 405


def test_optional_providers_are_hidden_when_not_configured(client):
    html = client.get("/login").get_data(as_text=True)
    assert "Continue with Google" not in html and "Text me a code" not in html
    assert client.get("/auth/google").status_code == 404
    assert client.post("/auth/phone", data={"phone": "+919876543210"}).status_code == 404


# ---------- CSRF ----------
def test_csrf_blocks_forms_without_token(tmp_path):
    app = make_app(tmp_path, WTF_CSRF_ENABLED=True)
    c = app.test_client()
    r = c.post("/signup", data={"email": "a@b.co", "password": "kural-1330", "confirm": "kural-1330"})
    assert r.status_code == 400 and "Form expired" in r.get_data(as_text=True)
    assert c.post("/api/speak", json={"kural": 1}).status_code == 400
    html = c.get("/signup").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    r = c.post("/signup", data={"csrf_token": token, "email": "a@b.co", "password": "kural-1330", "confirm": "kural-1330"})
    assert r.status_code == 302


# ---------- settings ----------
def test_guest_settings_live_in_the_session(client):
    client.post("/settings", data={"theme": "light", "commentator": "pari_melakar", "speech_rate": "1.2"})
    html = client.get("/chapter/1").get_data(as_text=True)
    assert 'data-theme="light"' in html and 'data-speech-rate="1.2"' in html
    assert "பரிமேலழகர்" in html
    assert "A, as its first of letters" not in html  # show_english unchecked


def test_user_settings_persist_and_validate(client, app):
    signup(client)
    client.post("/settings", data={"theme": "nonsense", "commentator": "salaman_papa", "show_english": "on", "name": "Valli"})
    with app.app_context():
        u = User.query.one()
        assert (u.theme, u.commentator, u.show_english, u.name) == ("system", "salaman_papa", True, "Valli")
    r = client.post("/api/prefs", json={"theme": "dark", "is_admin": True})
    assert r.get_json()["theme"] == "dark"


def test_change_password_and_delete_account(client, app):
    signup(client)
    client.post("/settings/password", data={"current": "wrong", "new": "new-password-1", "confirm": "new-password-1"})
    client.post("/settings/password", data={"current": "kural-1330", "new": "new-password-1", "confirm": "new-password-1"})
    client.post("/settings/delete", data={"confirm": "DELETE", "password": "kural-1330"})
    with app.app_context():
        assert User.query.count() == 1  # wrong password: not deleted
    client.post("/settings/delete", data={"confirm": "DELETE", "password": "new-password-1"})
    with app.app_context():
        assert User.query.count() == 0


# ---------- Ask / search ----------
def test_search_api(client):
    data = client.get("/api/search?q=help given at the right time though small is greater than the world&k=5").get_json()
    assert data["method"] == "bm25" and 102 in [r["no"] for r in data["results"]]
    assert client.get("/api/search").status_code == 400
    assert client.get("/api/search?q=x&method=nope").status_code == 400
    # semantic is off on this server: the API says which method it actually used
    assert client.get("/api/search?q=rain&method=dense").get_json()["method"] == "bm25"


def test_ask_page_labels_recorded_answers(client):
    html = client.get("/ask?q=Why should we control anger?").get_data(as_text=True)
    assert "Recorded answer" in html and "Live tutor off" in html
    assert re.search(r'id="kural-\d+"', html)


def test_ask_in_tamil_returns_verbatim_commentary(client):
    data = client.post("/api/ask", json={"q": "நட்பு"}).get_json()
    assert data["mode"] == "verbatim" and data["lang"] == "ta" and data["answer"].startswith("குறள்")


def test_ask_api_validation_and_status(client):
    assert client.post("/api/ask", json={}).status_code == 400
    assert client.get("/api/status").get_json()["tutor_live"] is False


def test_live_tutor_falls_back_when_model_unreachable(tmp_path):
    from kuralweb.ai import KuralAI
    ai = KuralAI(llm_url="http://127.0.0.1:9/api/chat")
    app = make_app(tmp_path, KURALAI=ai)
    data = app.test_client().post("/api/ask", json={"q": "Why should we control anger?"}).get_json()
    assert data["mode"] == "recorded" and "could not be reached" in data["note"]


# ---------- narration ----------
def test_speak_builds_text_server_side_and_caches(app, client):
    calls = []
    app.extensions["synthesize"] = lambda text, path: (calls.append(text), path.write_bytes(b"ID3"))
    r = client.post("/api/speak", json={"kural": 1})
    assert r.status_code == 200 and r.get_json()["audio"] == "/audio/k1.mp3"
    assert calls == ["அகர முதல எழுத்தெல்லாம் ஆதி\nபகவன் முதற்றே உலகு."]
    client.post("/api/speak", json={"kural": 1})
    assert len(calls) == 1  # cached
    assert client.get("/audio/k1.mp3").data == b"ID3"
    assert client.post("/api/speak", json={"chapter": 2}).status_code == 200 and calls[-1].count("\n") == 19
    assert client.post("/api/speak", json={"text": "arbitrary"}).status_code == 400
    assert client.post("/api/speak", json={"kural": 5000}).status_code == 400
    assert client.get("/audio/..%2Fsecret.mp3").status_code == 404


def test_speak_reports_provider_failure_without_details(app, client):
    def boom(text, path):
        raise RuntimeError("secret upstream detail")
    app.extensions["synthesize"] = boom
    r = client.post("/api/speak", json={"kural": 3})
    assert r.status_code == 502 and "secret" not in r.get_data(as_text=True)


# ---------- rate limits ----------
def test_login_is_rate_limited(tmp_path):
    c = make_app(tmp_path, RATELIMIT_ENABLED=True).test_client()
    codes = [c.post("/login", data={"email": "x@y.z", "password": "nope"}).status_code for _ in range(11)]
    assert codes[-1] == 429 and 429 not in codes[:10]


def test_speak_limit_only_counts_cache_misses(tmp_path):
    app = make_app(tmp_path, RATELIMIT_ENABLED=True)
    app.extensions["synthesize"] = lambda text, path: path.write_bytes(b"ID3")
    c = app.test_client()
    assert all(c.post("/api/speak", json={"kural": 1}).status_code == 200 for _ in range(30))  # cached after the first
    codes = [c.post("/api/speak", json={"kural": n}).status_code for n in range(2, 25)]
    assert 429 in codes


# ---------- phone OTP (only with Twilio configured) ----------
@pytest.fixture
def phone_app(tmp_path):
    app = make_app(tmp_path, TWILIO_ACCOUNT_SID="AC1", TWILIO_AUTH_TOKEN="t", TWILIO_FROM="+15550000000")
    app.config["PHONE_ENABLED"] = True
    sent = []
    app.extensions["send_sms"] = lambda phone, code: (sent.append(code), True)[1]
    app.sent = sent
    return app


def test_phone_otp_flow_and_attempt_limit(phone_app):
    c = phone_app.test_client()
    assert "Text me a code" in c.get("/login").get_data(as_text=True)
    c.post("/auth/phone", data={"phone": "+91 98765 43210"})
    code = phone_app.sent[-1]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        c.post("/auth/phone/verify", data={"code": wrong})
    r = c.post("/auth/phone/verify", data={"code": code})  # the code is burned after 5 wrong tries
    with phone_app.app_context():
        assert User.query.count() == 0 and PhoneOTP.query.filter_by(used=False).count() == 0
    c.post("/auth/phone", data={"phone": "+919876543210"})
    r = c.post("/auth/phone/verify", data={"code": phone_app.sent[-1]})
    assert r.status_code == 302
    with phone_app.app_context():
        assert User.query.one().phone_verified


def test_phone_rejects_bad_numbers_and_hides_twilio_errors(phone_app):
    c = phone_app.test_client()
    c.post("/auth/phone", data={"phone": "12345"})
    assert phone_app.sent == []
    phone_app.extensions["send_sms"] = lambda phone, code: False
    r = c.post("/auth/phone", data={"phone": "+919876543210"}, follow_redirects=True)
    assert "could not send a code" in r.get_data(as_text=True)


# ---------- configuration ----------
def test_production_requires_secret_key(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        cfg.from_env()
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    conf = cfg.from_env()
    assert conf["SESSION_COOKIE_SECURE"] and conf["PRODUCTION"]


def test_database_url_is_optional_and_normalised(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert cfg.from_env()["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:///")
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    assert cfg.from_env()["SQLALCHEMY_DATABASE_URI"] == "postgresql://u:p@h/db"


def test_db_unused_by_reader(client, app):
    with app.app_context():
        db.drop_all()
    assert client.get("/chapter/7").status_code == 200


def test_tamil_text_has_no_unassigned_codepoints(app):
    import unicodedata
    lib = app.extensions["library"]
    bad = [k.no for k in lib.kurals.values() for ch in k.text if "஀" <= ch <= "௿" and unicodedata.name(ch, None) is None]
    assert bad == []
