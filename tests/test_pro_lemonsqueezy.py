"""The License API, answered from here: what each answer means, and what is
sent."""

from __future__ import annotations

import urllib.error

import pytest

from pro_support import (  # noqa: F401 - fixtures
    _no_card_left, activated, enforced, lemon, valid,
)
from snipux.pro import lemonsqueezy
from snipux.pro.lemonsqueezy import Outcome


class TestActivate:
    def test_a_good_key_gives_this_computer_an_instance(self, enforced, lemon):
        lemon.answer(200, activated("inst-9"))

        answer = lemonsqueezy.activate("KEY", "desk")

        assert answer.ok and answer.instance_id == "inst-9"
        assert lemon.asked == [("activate", {"license_key": "KEY", "instance_name": "desk"})]

    def test_a_bad_key_says_so(self, enforced, lemon):
        lemon.answer(404, {"activated": False, "error": "license_key not found."})

        answer = lemonsqueezy.activate("NOPE", "desk")

        assert answer.outcome is Outcome.REFUSED
        assert "does not know that key" in answer.problem

    def test_another_product_s_key_is_refused_and_its_place_given_back(self, enforced, lemon):
        lemon.answer(200, activated("inst-x", product=999)).answer(
            200, {"deactivated": True, "error": None}
        )

        answer = lemonsqueezy.activate("OTHER", "desk")

        assert answer.outcome is Outcome.REFUSED
        assert answer.problem == lemonsqueezy.NOT_OURS
        assert lemon.asked[1] == ("deactivate", {"license_key": "OTHER", "instance_id": "inst-x"})

    def test_another_store_s_too(self, enforced, lemon):
        lemon.answer(200, activated(store=5)).answer(200, {"deactivated": True})

        assert lemonsqueezy.activate("OTHER", "desk").problem == lemonsqueezy.NOT_OURS

    def test_unfilled_ids_accept_nobody(self, lemon):
        # As it ships: 0 and 0, which no real store or product is.
        lemon.answer(200, activated()).answer(200, {"deactivated": True})

        assert lemonsqueezy.activate("KEY", "desk").outcome is Outcome.REFUSED

    def test_the_limit_says_how_to_free_a_computer(self, enforced, lemon):
        lemon.answer(400, {
            "activated": False,
            "error": "This license key has reached the activation limit.",
            "license_key": {"status": "active", "activation_limit": 3},
        })

        answer = lemonsqueezy.activate("KEY", "desk")

        assert answer.outcome is Outcome.REFUSED
        assert "3 computers" in answer.problem
        assert "Deactivate" in answer.problem

    @pytest.mark.parametrize("trouble", [
        urllib.error.URLError("no route"), TimeoutError(), ConnectionResetError(),
    ])
    def test_no_network_is_unanswered(self, enforced, lemon, trouble):
        lemon.answer(0, trouble)

        answer = lemonsqueezy.activate("KEY", "desk")

        assert answer.outcome is Outcome.UNANSWERED
        assert answer.problem == lemonsqueezy.UNREACHABLE

    @pytest.mark.parametrize("status", [500, 503, 429, 422])
    def test_nor_is_a_server_s_own_trouble_an_answer(self, enforced, lemon, status):
        lemon.answer(status, {"error": "busy"})

        assert lemonsqueezy.activate("KEY", "desk").outcome is Outcome.UNANSWERED

    def test_nor_is_a_reply_that_is_not_json(self, enforced, monkeypatch):
        monkeypatch.setattr(lemonsqueezy, "_post", lambda url, fields: (200, b"<html>"))

        assert lemonsqueezy.activate("KEY", "desk").outcome is Outcome.UNANSWERED


class TestValidate:
    def test_a_good_key(self, enforced, lemon):
        lemon.answer(200, valid())

        assert lemonsqueezy.validate("KEY", "inst-1").ok
        assert lemon.asked == [("validate", {"license_key": "KEY", "instance_id": "inst-1"})]

    @pytest.mark.parametrize("status, words", [
        ("disabled", "turned off"), ("expired", "expired"),
    ])
    def test_a_key_turned_off_is_refused(self, enforced, lemon, status, words):
        lemon.answer(200, {**valid(status), "valid": False})

        answer = lemonsqueezy.validate("KEY", "inst-1")

        assert answer.outcome is Outcome.REFUSED
        assert words in answer.problem

    def test_an_instance_deleted_in_the_dashboard(self, enforced, lemon):
        lemon.answer(404, {"valid": False, "error": "license_key instance not found."})

        answer = lemonsqueezy.validate("KEY", "inst-1")

        assert answer.outcome is Outcome.REFUSED
        assert answer.problem == lemonsqueezy.NOT_ACTIVATED

    def test_another_product_s(self, enforced, lemon):
        lemon.answer(200, valid(product=1))

        assert lemonsqueezy.validate("KEY", "inst-1").problem == lemonsqueezy.NOT_OURS

    def test_offline(self, enforced, lemon):
        lemon.answer(0, OSError("down"))

        assert lemonsqueezy.validate("KEY", "inst-1").outcome is Outcome.UNANSWERED


class TestDeactivate:
    def test_frees_the_place(self, enforced, lemon):
        lemon.answer(200, {"deactivated": True, "error": None})

        assert lemonsqueezy.deactivate("KEY", "inst-1").ok
        assert lemon.asked == [("deactivate", {"license_key": "KEY", "instance_id": "inst-1"})]

    def test_already_gone_is_as_good(self, enforced, lemon):
        lemon.answer(404, {"deactivated": False, "error": "not found"})

        assert lemonsqueezy.deactivate("KEY", "inst-1").ok

    def test_offline_it_is_not_done(self, enforced, lemon):
        lemon.answer(0, OSError("down"))

        assert lemonsqueezy.deactivate("KEY", "inst-1").outcome is Outcome.UNANSWERED


class TestTheRequest:
    def test_a_form_post_asking_for_json(self, monkeypatch):
        from snipux.updates import request

        sent = {}

        class Reply:
            status = 200

            def read(self):
                return b'{"deactivated": true}'

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def open_url(url, timeout, headers, data):
            sent.update(url=url, headers=headers, data=data)
            return Reply()

        monkeypatch.setattr(request, "open_url", open_url)

        assert lemonsqueezy.deactivate("A B", "i-1").ok
        assert sent["url"] == "https://api.lemonsqueezy.com/v1/licenses/deactivate"
        assert sent["headers"]["Accept"] == "application/json"
        assert sent["data"] == b"license_key=A+B&instance_id=i-1"

    def test_a_4xx_is_read_as_an_answer(self, monkeypatch):
        import io

        from snipux.updates import request

        def open_url(url, timeout, headers, data):
            body = io.BytesIO(b'{"activated": false, "error": "license_key not found."}')
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, body)

        monkeypatch.setattr(request, "open_url", open_url)

        answer = lemonsqueezy.activate("NOPE", "desk")

        assert answer.outcome is Outcome.REFUSED
        assert "does not know that key" in answer.problem
