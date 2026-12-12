"""Snipux Pro for the tests: the switch, a key that is or is not held, and a
Lemon Squeezy that answers from here."""

from __future__ import annotations

import json
import time

import pytest

from snipux.pro import gate, lemonsqueezy, licence, shop
from snipux.pro.licence import DAY_S, Licence

STORE, PRODUCT = 11, 22


@pytest.fixture
def enforced(monkeypatch):
    monkeypatch.setenv("SNIPUX_PRO_ENFORCE", "1")
    monkeypatch.setattr(shop, "STORE_ID", STORE)
    monkeypatch.setattr(shop, "PRODUCT_ID", PRODUCT)


@pytest.fixture(autouse=True)
def _no_card_left():
    yield
    card = gate.showing()
    if card is not None:
        card.close()


class FakeLemonSqueezy:
    """Answers `post` from a queue of (status, body), and keeps what it was
    asked. Asked with nothing queued, the test is wrong."""

    def __init__(self):
        self.answers: list[tuple[int, dict | Exception]] = []
        self.asked: list[tuple[str, dict]] = []

    def answer(self, status: int, body: dict | Exception) -> FakeLemonSqueezy:
        self.answers.append((status, body))
        return self

    def __call__(self, url: str, fields: dict) -> tuple[int, bytes]:
        self.asked.append((url.rsplit("/", 1)[-1], dict(fields)))
        assert self.answers, f"nothing to answer {url} with"
        status, body = self.answers.pop(0)
        if isinstance(body, Exception):
            raise body
        return status, json.dumps(body).encode()


@pytest.fixture
def lemon(monkeypatch):
    fake = FakeLemonSqueezy()
    monkeypatch.setattr(lemonsqueezy, "_post", fake)
    return fake


@pytest.fixture
def no_network(monkeypatch):
    """Any request at all fails the test."""
    import urllib.request

    def refuse(*args, **kwargs):
        raise AssertionError("a request was made")

    monkeypatch.setattr(lemonsqueezy, "_post", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def meta(store=STORE, product=PRODUCT) -> dict:
    return {"store_id": store, "product_id": product, "product_name": "Snipux Pro"}


def activated(instance="inst-1", **more) -> dict:
    return {
        "activated": True, "error": None,
        "license_key": {"status": "active", "activation_limit": 3, "activation_usage": 1},
        "instance": {"id": instance, "name": "desk"}, "meta": meta(**more),
    }


def valid(status="active", **more) -> dict:
    return {
        "valid": True, "error": None, "license_key": {"status": status},
        "instance": {"id": "inst-1"}, "meta": meta(**more),
    }


def hold(days_ago: float = 0.0, refused: str = "") -> Licence:
    """A key on this computer, last checked `days_ago`."""
    held = Licence("KEY-1234", "inst-1", "desk", time.time() - days_ago * DAY_S, refused)
    licence.save(held)
    return held
