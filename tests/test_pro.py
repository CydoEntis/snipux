"""Snipux Pro's rules, with no widget and no network: the switch, the
registry, and what a held key is worth as the days go by."""

from __future__ import annotations

import time

import pytest

from pro_support import (  # noqa: F401 - fixtures
    _no_card_left, enforced, hold, lemon, no_network,
)
from snipux import config, pro
from snipux.pro import account, features, licence, switch
from snipux.pro.lemonsqueezy import Answer, Outcome
from snipux.pro.licence import DAY_S, GRACE_S, RECHECK_S, Licence, Standing

PRO = sorted(features.PRO_FEATURES)


class TestTheSwitchOff:
    def test_it_ships_off(self):
        assert switch.ENFORCED is False
        assert not pro.is_enforced()

    @pytest.mark.parametrize("feature", PRO)
    def test_every_feature_is_unlocked_and_says_nothing(self, feature, no_network):
        assert pro.is_unlocked(feature)
        assert not pro.is_locked(feature)
        assert pro.badge_text(feature) == ""

    def test_a_refused_key_changes_nothing_either(self, no_network):
        hold(days_ago=400, refused="Refunded")

        assert all(pro.is_unlocked(feature) for feature in PRO)

    def test_only_one_means_on(self, monkeypatch):
        monkeypatch.setenv("SNIPUX_PRO_ENFORCE", "0")
        assert not pro.is_enforced()
        monkeypatch.setenv("SNIPUX_PRO_ENFORCE", "1")
        assert pro.is_enforced()


class TestTheRegistry:
    def test_the_owner_s_list(self):
        assert set(features.PRO_FEATURES) == {
            "instant_replay", "ai_tool", "record_steps", "close_ups", "cut_silence",
            "speed_up", "hide_sensitive_recordings", "backdrop",
        }

    def test_what_it_does_not_list_is_free(self, enforced):
        assert pro.is_unlocked("snip")
        assert pro.badge_text("snip") == ""

    def test_a_feature_taken_off_it_is_free_at_once(self, enforced, monkeypatch):
        monkeypatch.delitem(features.PRO_FEATURES, "backdrop")

        assert pro.is_unlocked("backdrop")
        assert pro.is_locked("cut_silence")


class TestEnforced:
    @pytest.mark.parametrize("feature", PRO)
    def test_locked_without_a_key(self, enforced, feature):
        assert pro.is_locked(feature)
        assert pro.badge_text(feature) == "Pro"

    @pytest.mark.parametrize("feature", PRO)
    def test_unlocked_with_one_checked_lately(self, enforced, feature):
        hold(days_ago=3)

        assert pro.is_unlocked(feature)
        assert pro.badge_text(feature) == ""

    def test_locked_once_lemon_squeezy_refused_it(self, enforced):
        hold(days_ago=3, refused="This key has been turned off.")

        assert pro.is_locked("backdrop")


class TestStanding:
    NOW = 1_800_000_000.0

    def held(self, days_ago: float, refused: str = "") -> Licence:
        return Licence("K", "I", "desk", self.NOW - days_ago * DAY_S, refused)

    def test_no_key_is_none(self):
        assert Licence().standing(self.NOW) is Standing.NONE
        assert Licence(key="K").standing(self.NOW) is Standing.NONE

    def test_active_through_the_grace(self):
        assert self.held(59.9).standing(self.NOW) is Standing.ACTIVE

    def test_offline_past_sixty_days(self):
        assert self.held(60.1).standing(self.NOW) is Standing.OFFLINE

    def test_refused_whenever_it_was_checked(self):
        assert self.held(1, "Refunded").standing(self.NOW) is Standing.REFUSED

    def test_due_after_thirty_days_and_not_before(self):
        assert not self.held(29.9).is_due(self.NOW)
        assert self.held(30).is_due(self.NOW)
        assert RECHECK_S < GRACE_S

    def test_a_clock_moved_back_is_asked_about(self):
        assert self.held(-5).is_due(self.NOW)

    def test_nothing_to_ask_about_without_a_key_or_once_refused(self):
        assert not Licence().is_due(self.NOW)
        assert not self.held(90, "Refunded").is_due(self.NOW)


class TestStoring:
    def test_kept_in_config_json(self):
        held = hold(days_ago=1)

        assert licence.load() == held
        assert config.load_pro_licence()["key"] == "KEY-1234"

    def test_what_a_hand_edit_broke_is_empty(self):
        from snipux.config import store

        store.write("pro_licence", {"key": 5, "checked_at": "soon", "refused": None})

        assert licence.load() == Licence()

    def test_an_answered_check_moves_the_date(self):
        hold(days_ago=40)

        after = account.remember_check(Answer(Outcome.OK), now=time.time())

        assert after.standing() is Standing.ACTIVE
        assert not licence.load().is_due()

    def test_an_unanswered_one_changes_nothing(self):
        before = hold(days_ago=40)

        account.remember_check(Answer(Outcome.UNANSWERED, problem="offline"))

        assert licence.load() == before

    def test_a_refusal_locks_and_is_kept(self):
        hold(days_ago=40)

        account.remember_check(Answer(Outcome.REFUSED, problem="Refunded"))

        assert licence.load().standing() is Standing.REFUSED
        assert licence.load().refused == "Refunded"

    def test_deactivated_it_is_forgotten(self):
        hold()

        assert account.remember_deactivation(Answer(Outcome.OK))
        assert licence.load() == Licence()

    def test_not_while_lemon_squeezy_cannot_be_asked(self):
        held = hold()

        assert not account.remember_deactivation(Answer(Outcome.UNANSWERED))
        assert licence.load() == held

    def test_a_change_is_told(self):
        told = []
        licence.listen(lambda: told.append(True))
        try:
            hold()
        finally:
            licence._listeners.pop()

        assert told == [True]
