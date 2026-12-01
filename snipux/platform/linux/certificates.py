"""Where this distribution keeps the certificate authorities it trusts."""

from __future__ import annotations

from pathlib import Path

_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",                  # Debian, Arch
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",   # Fedora, RHEL
    "/etc/pki/tls/certs/ca-bundle.crt",                    # older RHEL
    "/var/lib/ca-certificates/ca-bundle.pem",              # openSUSE
    "/etc/ssl/cert.pem",                                   # Alpine
)


def bundle() -> Path | None:
    paths = (Path(name) for name in _BUNDLES)
    return next((path for path in paths if path.is_file()), None)
