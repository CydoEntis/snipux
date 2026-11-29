"""Values recognised by what they look like."""

from __future__ import annotations

import re

from .iban import ibans
from .numbers import is_ip, number_runs
from .values import with_continuations
from .words import PUNCTUATION, RecognizedWord, pattern_words

# Prefixes of credentials issued by services whose keys end up in
# screenshots: OpenAI/Anthropic (`sk-`), Stripe (`sk_`, `rk_`, `pk_live_`,
# `whsec_`), GitHub (`ghp_` and family, `github_pat_`), GitLab (`glpat-`),
# Slack (`xox?-`, `xapp-`), AWS (`AKIA`, `ASIA`), Google (`AIza`, `ya29.`,
# `GOCSPX-`), SendGrid (`SG.`), Mailgun (`key-`), npm, PyPI, Hugging Face,
# Shopify, DigitalOcean, Square, Supabase, Linear, Notion (`secret_`),
# Atlassian (`ATATT`), Replicate, Groq, xAI, Grafana, and JWTs (`eyJ`, the
# base64 of `{"`). Case-insensitive, because OCR is not reliable about case.
_KEY_PREFIX = re.compile(
    r"^(sk-|sk_|rk_|pk_live_|whsec_|ghp_|gho_|ghu_|ghs_|ghr_|github_pat_|glpat-|gldt-|"
    r"xox[abposr]-|xapp-|akia|asia|aiza|ya29\.|gocspx-|sg\.|key-|npm_|pypi-|hf_|"
    r"shpat_|shpss_|shpca_|shppa_|dop_v1_|doo_v1_|sq0atp-|sq0csp-|sbp_|lin_api_|"
    r"secret_|atatt|r8_|gsk_|xai-|glc_|eyj)",
    re.IGNORECASE,
)

_KEY_MIN_LENGTH = 12

_TELEGRAM_BOT_TOKEN = re.compile(r"^\d{8,10}:[A-Za-z0-9_-]{35}$")

_DISCORD_BOT_TOKEN = re.compile(r"^[MNO][A-Za-z\d_-]{23,27}\.[A-Za-z\d_-]{6,7}\.[A-Za-z\d_-]{27,40}$")

_TWILIO_SID = re.compile(r"^(AC|SK)[0-9a-fA-F]{32}$")

# URLs that are credentials in themselves.
_SECRET_URL = re.compile(
    r"(hooks\.slack\.com/|discord(app)?\.com/api/webhooks/|webhook\.office\.com/|"
    r"[?&][\w.-]*(token|key|secret|password|passwd|pwd|sig|signature|auth|session|sessionid|code)=)",
    re.IGNORECASE,
)

_ETHEREUM = re.compile(r"^0x([0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")

_BITCOIN_BECH32 = re.compile(r"^(bc1|tb1)[02-9ac-hj-np-z]{25,87}$")

_MAC = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")

_EMAIL = re.compile(r"\w@\w")

_US_SSN = re.compile(r"(?<![\w-])(?!000|666|9\d\d)\d{3}[- ](?!00)\d{2}[- ](?!0000)\d{4}(?![\w-])")

_UK_NI = re.compile(r"(?<!\w)(?!BG|GB|NK|KN|TN|NT|ZZ)[A-CEGHJ-PR-TW-Z][A-CEGHJ-NPR-TW-Z] ?\d{2} ?\d{2} ?\d{2} ?[A-D](?!\w)")

_SECRET_MIN_LENGTH = 20


def shapes_in_line(words: list[RecognizedWord], taken: set[int], labels=None):
    texts = [word.text for word in words]
    local = set(taken)

    def free(indexes) -> bool:
        return not any(i in local for i in indexes)

    # Several-word shapes first, matched across the whole line, so a
    # national insurance number's groups are not first read as numbers.
    for pattern, kind in ((_US_SSN, "national_id"), (_UK_NI, "national_id")):
        for indexes in pattern_words(texts, pattern):
            if free(indexes):
                local.update(indexes)
                yield kind, indexes
    for indexes in ibans(texts, local):
        local.update(indexes)
        yield "iban", indexes

    for index, text in enumerate(texts):
        if index in local:
            continue
        kind = _single_word_kind(text)
        if kind is None:
            continue
        indexes = [index]
        if kind == "key":
            indexes = with_continuations(texts, indexes, local)
        local.update(indexes)
        yield kind, indexes

    for kind, indexes in number_runs(texts, local):
        local.update(indexes)
        yield kind, indexes


def _single_word_kind(text: str) -> str | None:
    bare = text.strip(PUNCTUATION)
    if _SECRET_URL.search(text):
        return "secret"
    if _EMAIL.search(text):
        return "email"
    if _KEY_PREFIX.match(bare) and len(bare) >= _KEY_MIN_LENGTH and _has_randomness(bare):
        return "key"
    if _TELEGRAM_BOT_TOKEN.match(bare) or _DISCORD_BOT_TOKEN.match(bare) or _TWILIO_SID.match(bare):
        return "key"
    if _ETHEREUM.match(bare) or _BITCOIN_BECH32.match(bare):
        return "crypto"
    if _MAC.match(bare):
        return "mac"
    if _is_ipv6(bare):
        return "ip"
    if _looks_like_secret(bare):
        return "secret"
    if is_ip(text):
        return "ip"
    return None


def _is_ipv6(bare: str) -> bool:
    address = bare.strip("[]").split("%")[0].split("/")[0]
    if not re.fullmatch(r"[0-9a-fA-F:]+", address) or address.count(":") < 2:
        return False
    if "::" not in address and address.count(":") != 7:
        return False
    groups = [group for group in address.split(":") if group]
    return (
        len(groups) >= 2
        and all(len(group) <= 4 for group in groups)
        and any(len(group) >= 3 for group in groups)
    )


def _has_randomness(bare: str) -> bool:
    """Real issued keys carry digits or mixed case; `key-bindings` does not."""
    return any(char.isdigit() for char in bare) or bool(re.search(r"[a-z][A-Z]|[A-Z][a-z].*[A-Z]", bare))


def _looks_like_secret(bare: str) -> bool:
    """A long token with no known prefix that reads as random: upper case,
    lower case and digits all present.

    Words containing `/`, `.`, `\\`, `:` or `@` are paths, URLs, file names
    and addresses, which clear the same bar without being secrets. Mixed
    case is required so that lowercase hex -- commit hashes, UUIDs -- is
    left alone.
    """
    if len(bare) < _SECRET_MIN_LENGTH:
        return False
    if any(char in bare for char in "/.\\:@"):
        return False
    return (
        any(char.isupper() for char in bare)
        and any(char.islower() for char in bare)
        and any(char.isdigit() for char in bare)
    )
