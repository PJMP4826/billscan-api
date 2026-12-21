from __future__ import annotations

from pathlib import Path

import pytest

DOMAIN_ROOT = Path(__file__).resolve().parents[2] / "src" / "domain"

PROVIDER_SPECIFIC_TERMS = (
    "PaymentIntent",
    "livemode",
    "client_secret",
    "provider_payment_intent_id",
    "provider_created_at",
    "last_provider_event_at",
    "StripePaymentEventType",
    "Stripe",
    "stripe_schemas",
)


@pytest.mark.parametrize(
    "path", sorted(DOMAIN_ROOT.rglob("*.py")), ids=lambda p: str(p.relative_to(DOMAIN_ROOT))
)
def test_domain_does_not_reference_provider_specific_terms(path: Path):
    content = path.read_text(encoding="utf-8")

    for term in PROVIDER_SPECIFIC_TERMS:
        assert term not in content, f"{term!r} found in {path}"
