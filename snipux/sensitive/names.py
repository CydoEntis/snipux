"""Names that mark their value as a credential: `API_KEY`, `db.password`."""

from __future__ import annotations

import re

# Parts of a *name* -- a variable, a config key, a query parameter -- that
# mark its value as a credential. When a `:` or `=` ties the name to a
# value, the value is hidden whatever it looks like and however short. With
# only a space between, the value must also look like a credential,
# because "forgot your password below" is a sentence.
_STRONG_NAME_PARTS = frozenset({
    "password", "passwd", "pwd", "passcode", "passphrase", "secret", "token",
    "apikey", "privatekey", "pin", "otp", "totp", "mfa", "2fa", "bearer",
    "cvv", "cvc", "ssn", "iban", "session", "sessionid", "cookie", "csrf", "jwt",
})

# Too common as words to trust without a `:` or `=` ("press any key"), and
# only as the last part of a name, so `KEY` in `API_KEY` counts and
# `keyboard` does not.
_WEAK_NAME_PARTS = frozenset({"key", "pass", "auth", "credential", "credentials", "cred", "sig", "signature"})

NAME_AND_VALUE = re.compile(r"^(?P<label>[A-Za-z][A-Za-z0-9_.-]*?)(?P<sep>[:=])(?P<value>.*)$")


def name_strength(label: str) -> str | None:
    """`"strong"`, `"weak"` or None for a name that might mark a credential.

    Names are split at `_`, `-` and `.`, so `DB_PASSWORD`, `client-secret`
    and `aws.secret.key` all count, and joined again so `api_key` reads as
    `apikey`.
    """
    parts = [part.lower() for part in re.split(r"[_.\-]+", label) if part]
    if not parts:
        return None
    if "".join(parts) in _STRONG_NAME_PARTS or any(part in _STRONG_NAME_PARTS for part in parts):
        return "strong"
    if parts[-1] in _WEAK_NAME_PARTS:
        return "weak"
    return None
