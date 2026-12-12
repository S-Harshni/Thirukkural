import pytest

from kuralweb import create_app
from kuralweb.ai import KuralAI
from kuralweb.extensions import db, limiter

_AI = None


def shared_ai():
    global _AI
    if _AI is None:
        _AI = KuralAI()  # keyword search + recorded answers; no model needed
    return _AI


def make_app(tmp_path, **overrides):
    config = {
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "AUDIO_CACHE_DIR": str(tmp_path / "audio"),
        "INSTANCE_DIR": str(tmp_path),
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
        "KURALAI": shared_ai(),
        **overrides,
    }
    app = create_app(config)
    with app.app_context():
        db.create_all()
    if config["RATELIMIT_ENABLED"]:
        with app.app_context():
            limiter.reset()
    return app


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path)


@pytest.fixture
def client(app):
    return app.test_client()


def signup(client, email="reader@example.com", password="kural-1330", name="Reader"):
    return client.post("/signup", data={"name": name, "email": email, "password": password, "confirm": password})
