from src.application.dtos.payment_checkout_dto import PaymentCheckoutDto
from src.application.dtos.provider_payment_request_dto import ProviderPaymentRequestDto
from src.application.dtos.provider_payment_session_dto import ProviderPaymentSessionDto
from src.domain.entities.payment import Payment
from src.domain.enums.payment_provider import PaymentProvider


class PaymentCheckoutMapper:
    """Mapea pagos entre dominio, DTOs de proveedor y respuesta de checkout."""

    @staticmethod
    def to_provider_request(
        payment: Payment,
        *,
        idempotency_key: str,
    ) -> ProviderPaymentRequestDto:
        if payment.id is None:
            raise ValueError("Payment must be persisted before checkout.")
        if not isinstance(payment.user_id, str) or not payment.user_id.strip():
            raise ValueError("Payment must have a user_id before checkout.")
        if not isinstance(idempotency_key, str) or not idempotency_key.strip(): # type: ignore
            raise ValueError("idempotency_key must not be empty.")

        metadata = {
            "payment_id": str(payment.id),
            "user_id": payment.user_id,
            "plan_code": payment.plan_code.value,
        }
        return ProviderPaymentRequestDto(
            payment_id=payment.id,
            user_id=payment.user_id,
            plan_code=payment.plan_code,
            amount_centavos=payment.amount_centavos,
            currency=payment.currency,
            idempotency_key=idempotency_key.strip(),
            metadata=metadata,
        )

    @staticmethod
    def apply_provider_session(
        payment: Payment,
        session: ProviderPaymentSessionDto,
    ) -> Payment:
        if PaymentProvider(session.provider) is not payment.provider:
            raise ValueError("Provider session does not match the payment provider.")
        payment.attach_provider_payment(
            provider_payment_id=session.provider_payment_id,
            checkout_token=session.checkout_token,
        )
        return payment

    @staticmethod
    def to_checkout_dto(payment: Payment) -> PaymentCheckoutDto:
        if payment.id is None:
            raise ValueError("Payment must be persisted before checkout.")
        return PaymentCheckoutDto(
            payment_id=payment.id,
            plan_code=payment.plan_code,
            amount_centavos=payment.amount_centavos,
            currency=payment.currency,
            status=payment.status,
            provider_payment_id=payment.provider_payment_id,
            checkout_token=payment.checkout_token,
        )
