"""Lemon Squeezy's License API: activate, validate and deactivate a key.

Three form-encoded POSTs to api.lemonsqueezy.com, needing no API key. What is
sent is the key and either this computer's name (activating) or the
instance id Lemon Squeezy gave it (checking, freeing). Nothing else.

Every call returns an `Answer` and none raises: a network that is down is
`UNANSWERED`, which is not a reason to lock anything (`licence.GRACE_S`).
Only Lemon Squeezy saying no is `REFUSED`.

`post` is the network call, injected so a test never reaches the internet.
"""

from __future__ import annotations

import enum
import json
import urllib.parse
from dataclasses import dataclass
from typing import Callable

from ..i18n import ntr, tr
from . import shop

API = "https://api.lemonsqueezy.com/v1/licenses/"
_TIMEOUT_S = 10.0
_DEFAULT_LIMIT = 3

# (url, form fields) -> (HTTP status, body)
Post = Callable[[str, dict[str, str]], tuple[int, bytes]]


class Outcome(enum.Enum):
    OK = "ok"
    REFUSED = "refused"
    UNANSWERED = "unanswered"


@dataclass(frozen=True)
class Answer:
    outcome: Outcome
    instance_id: str = ""
    # For the user, when it is not OK.
    problem: str = ""

    @property
    def ok(self) -> bool:
        return self.outcome is Outcome.OK


def activate(key: str, computer: str, post: Post | None = None) -> Answer:
    asked = _ask(post, "activate", {"license_key": key, "instance_name": computer})
    if isinstance(asked, Answer):
        return asked
    status, body = asked
    if body.get("activated") is not True:
        return Answer(Outcome.REFUSED, problem=_why(status, body))
    instance_id = _instance_id(body)
    if not instance_id:
        return Answer(Outcome.UNANSWERED, problem=UNREACHABLE)
    if not _is_ours(body):
        # It took a place on another product's key: give it back.
        deactivate(key, instance_id, post)
        return Answer(Outcome.REFUSED, problem=NOT_OURS)
    return Answer(Outcome.OK, instance_id=instance_id)


def validate(key: str, instance_id: str, post: Post | None = None) -> Answer:
    asked = _ask(post, "validate", {"license_key": key, "instance_id": instance_id})
    if isinstance(asked, Answer):
        return asked
    status, body = asked
    if status == 404:
        return Answer(Outcome.REFUSED, problem=NOT_ACTIVATED)
    if body.get("valid") is not True or _key_status(body) in ("expired", "disabled"):
        return Answer(Outcome.REFUSED, problem=_why(status, body))
    if not _is_ours(body):
        return Answer(Outcome.REFUSED, problem=NOT_OURS)
    return Answer(Outcome.OK, instance_id=instance_id)


def deactivate(key: str, instance_id: str, post: Post | None = None) -> Answer:
    asked = _ask(post, "deactivate", {"license_key": key, "instance_id": instance_id})
    if isinstance(asked, Answer):
        return asked
    status, body = asked
    # Already gone is as good as freed.
    if body.get("deactivated") is True or status == 404:
        return Answer(Outcome.OK)
    return Answer(Outcome.REFUSED, problem=_why(status, body))


NOT_OURS = tr("That key is not for Snipux Pro.")
NOT_ACTIVATED = tr("This computer is no longer activated with that key. Enter it again.")
UNREACHABLE = tr("Snipux could not reach Lemon Squeezy. Try again when you are online.")


def _ask(post: Post | None, action: str, fields: dict[str, str]):
    """(status, body) for an answer, or an UNANSWERED `Answer`."""
    from ..updates.request import network_errors

    try:
        status, payload = (post or _post)(API + action, fields)
    except network_errors():
        return Answer(Outcome.UNANSWERED, problem=UNREACHABLE)
    # Rate limits and the server's own troubles say nothing about the key,
    # and neither does a 422, which is a request this code got wrong.
    if status >= 500 or status in (422, 429):
        return Answer(Outcome.UNANSWERED, problem=UNREACHABLE)
    try:
        body = json.loads(payload)
    except ValueError:
        return Answer(Outcome.UNANSWERED, problem=UNREACHABLE)
    if not isinstance(body, dict):
        return Answer(Outcome.UNANSWERED, problem=UNREACHABLE)
    return status, body


def _why(status: int, body: dict) -> str:
    error = body.get("error") if isinstance(body.get("error"), str) else ""
    if "activation limit" in error.lower():
        limit = _part(body, "license_key").get("activation_limit")
        return ntr(
            "This key is already in use on {n} computer, all it allows. Deactivate it "
            "there (Settings → Pro on that computer), then try again.",
            "This key is already in use on {n} computers, all it allows. Deactivate it "
            "on one you no longer use (Settings → Pro on that computer), then try again.",
            limit if isinstance(limit, int) else _DEFAULT_LIMIT,
        )
    if status == 404:
        return tr("Lemon Squeezy does not know that key. Check it and try again.")
    if _key_status(body) == "expired":
        return tr("This key has expired.")
    if _key_status(body) == "disabled":
        return tr("This key has been turned off. A refunded order turns its key off.")
    return tr("Lemon Squeezy refused the key: {reason}", reason=error or status)


def _is_ours(body: dict) -> bool:
    meta = _part(body, "meta")
    return meta.get("store_id") == shop.STORE_ID and meta.get("product_id") == shop.PRODUCT_ID


def _instance_id(body: dict) -> str:
    instance_id = _part(body, "instance").get("id")
    return instance_id if isinstance(instance_id, str) else ""


def _key_status(body: dict) -> str:
    return str(_part(body, "license_key").get("status", ""))


def _part(body: dict, name: str) -> dict:
    part = body.get(name)
    return part if isinstance(part, dict) else {}


def _post(url: str, fields: dict[str, str]) -> tuple[int, bytes]:
    import urllib.error

    from ..updates.request import open_url

    data = urllib.parse.urlencode(fields).encode("ascii")
    headers = {"Accept": "application/json", "User-Agent": "snipux"}
    try:
        with open_url(url, _TIMEOUT_S, headers, data) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        # A 4xx is an answer, with its reason in the body.
        with exc:
            return exc.code, exc.read()
