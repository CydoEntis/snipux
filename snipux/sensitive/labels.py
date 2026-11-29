"""Field labels as people write them on forms and pages."""

from __future__ import annotations

# Field labels as people write them on forms and pages. A *token* label's
# value is one word (a password has no spaces); a *text* label's value runs
# on (an address, a name, a date written out, a grouped account number).
_TOKEN_LABELS = (
    "password", "passcode", "passphrase", "pin", "pin code", "pwd", "secret",
    "secret key", "api key", "api token", "api secret", "access token", "access key",
    "auth token", "token", "private key", "client secret", "recovery code",
    "recovery codes", "backup code", "backup codes", "verification code",
    "security code", "one-time code", "one-time password", "one time code", "otp",
    "2fa code", "mfa code", "authenticator code", "wifi password", "wi-fi password",
    "network key", "network password", "license key", "product key", "activation key",
    "seed phrase", "recovery phrase", "mnemonic", "session id", "session token",
    "cookie", "cvv", "cvc", "cvv2", "cvc2", "csc",
)

_TEXT_LABELS = (
    "card number", "credit card number", "debit card number", "card no", "expiry",
    "expiry date", "expiration", "expiration date", "exp date", "valid thru",
    "valid through", "cardholder name", "name on card", "account number",
    "bank account number", "account no", "routing number", "sort code", "iban",
    "bsb", "tax id", "tax number", "social security number", "ssn",
    "social insurance number", "national insurance number", "ni number",
    "national id", "national id number", "id number", "passport number",
    "passport no", "driver's license", "drivers license", "driver license",
    "driver's license number", "license number", "date of birth", "birth date",
    "birthdate", "birthday", "dob", "place of birth", "mother's maiden name",
    "maiden name", "security answer", "secret answer", "medical record number",
    "health card number", "health insurance number", "insurance number",
    "policy number", "member id", "medicare number", "nhs number", "full name",
    "first name", "last name", "legal name", "middle name", "surname", "address",
    "street address", "home address", "billing address", "shipping address",
    "mailing address", "address line 1", "address line 2", "postal code",
    "zip code", "zip", "postcode", "phone number", "mobile number", "cell number",
    "telephone", "email address", "ip address", "vin",
)

LABELS: dict[tuple[str, ...], str] = {
    **{tuple(label.split()): "token" for label in _TOKEN_LABELS},
    **{tuple(label.split()): "text" for label in _TEXT_LABELS},
}

# Words that may come before a label on a form without changing what the
# field holds: "Confirm password", "Enter your PIN", "Current password".
_LABEL_QUALIFIERS = frozenset({
    "new", "confirm", "current", "old", "repeat", "re-enter", "reenter", "retype",
    "your", "enter", "verify", "primary", "secondary", "admin", "master", "root",
    "user", "account",
})

_LABEL_TRAILERS = frozenset({"required", "optional"})


def label_at(normalised: list[str], index: int, labels=None) -> tuple[int, str] | None:
    """(word count, category) of the longest field label starting at
    `index`, or None. `labels` carries the user's own labels alongside the
    built-in ones; None means the built-in table."""
    labels = LABELS if labels is None else labels
    for length in sorted({len(label) for label in labels}, reverse=True):
        category = labels.get(tuple(normalised[index:index + length]))
        if category and index + length <= len(normalised):
            return length, category
    return None


def is_label_line(normalised: list[str], labels=None) -> bool:
    """Whether a whole line is a field label and nothing else:
    `Password`, `Confirm password *`, `Date of birth (required)`."""
    labels = LABELS if labels is None else labels
    words = [word for word in normalised if word]
    while words and words[-1] in _LABEL_TRAILERS:
        words.pop()
    while len(words) > 1 and words[0] in _LABEL_QUALIFIERS and tuple(words) not in labels:
        words.pop(0)
    return bool(words) and tuple(words) in labels
