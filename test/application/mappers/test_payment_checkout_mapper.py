import pytest

from src.application.dtos.provider_payment_session_dto import ProviderPaymentSessionDto
from src.application.mappers.payment_checkout_mapper import PaymentCheckoutMapper
from src.domain.entities.payment import Payment
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode


def _payment(provider: PaymentProvider = PaymentProvider.STRIPE) -> Payment:
    return Payment(
        plan_code=PlanCode.EMPRENDEDOR,
        amount_centavos=9_900,
        contracted_invoices_limit=10,
        provider=provider,
        user_id="user_1",
        id=42,
    )


def test_builds_provider_payment_request_from_persisted_payment():
    payment = _payment()

    request = PaymentCheckoutMapper.to_provider_request(
        payment, idempotency_key=" idem_1 "
    )

    assert request.payment_id == 42
    assert request.user_id == "user_1"
    assert request.plan_code is PlanCode.EMPRENDEDOR
    assert request.amount_centavos == 9_900
    assert request.currency == "mxn"
    assert request.idempotency_key == "idem_1"
    assert request.metadata == {
        "payment_id": "42",
        "user_id": "user_1",
        "plan_code": "emprendedor",
    }


def test_provider_request_requires_persisted_payment_and_user():
    with pytest.raises(ValueError, match="persisted"):
        PaymentCheckoutMapper.to_provider_request(
            Payment(
                plan_code=PlanCode.PRO,
                amount_centavos=65_900,
                contracted_invoices_limit=80,
                provider=PaymentProvider.STRIPE,
                user_id="user_1",
            ),
            idempotency_key="idem_1",
        )

    with pytest.raises(ValueError, match="user_id"):
        PaymentCheckoutMapper.to_provider_request(
            Payment(
                plan_code=PlanCode.PRO,
                amount_centavos=65_900,
                contracted_invoices_limit=80,
                provider=PaymentProvider.STRIPE,
                id=7,
            ),
            idempotency_key="idem_1",
        )


def test_applies_provider_session_and_builds_checkout_dto():
    payment = _payment(PaymentProvider.GOOGLE_PLAY_BILLING)
    session = ProviderPaymentSessionDto(
        provider=PaymentProvider.GOOGLE_PLAY_BILLING,
        provider_payment_id="gpb_123",
        checkout_token="opaque_token",
    )

    PaymentCheckoutMapper.apply_provider_session(payment, session)
    dto = PaymentCheckoutMapper.to_checkout_dto(payment)

    assert payment.provider_payment_id == "gpb_123"
    assert payment.checkout_token == "opaque_token"
    assert dto.payment_id == 42
    assert dto.plan_code is PlanCode.EMPRENDEDOR
    assert dto.amount_centavos == 9_900
    assert dto.currency == "mxn"
    assert dto.status is PaymentStatus.PENDING
    assert dto.provider_payment_id == "gpb_123"
    assert dto.checkout_token == "opaque_token"


def test_rejects_provider_mismatch():
    payment = _payment(PaymentProvider.STRIPE)
    session = ProviderPaymentSessionDto(
        provider=PaymentProvider.GOOGLE_PLAY_BILLING,
        provider_payment_id="gpb_123",
    )

    with pytest.raises(ValueError, match="does not match"):
        PaymentCheckoutMapper.apply_provider_session(payment, session)


def test_checkout_dto_requires_persisted_payment():
    with pytest.raises(ValueError, match="persisted"):
        PaymentCheckoutMapper.to_checkout_dto(
            Payment(
                plan_code=PlanCode.PRO,
                amount_centavos=65_900,
                contracted_invoices_limit=80,
                provider=PaymentProvider.STRIPE,
            )
        )
