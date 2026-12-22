from dataclasses import dataclass, field
from datetime import datetime, timezone

from src.application.dtos.payment_webhook_event_dto import PaymentWebhookEventDto
from src.application.dtos.provider_payment_request_dto import (
    ProviderPaymentRequestDto,
)
from src.application.dtos.provider_payment_session_dto import (
    ProviderPaymentSessionDto,
)
from src.application.dtos.provider_payment_status_dto import (
    ProviderPaymentStatusDto,
)
from src.domain.entities.payment import Payment
from src.domain.entities.payment_event import PaymentEvent
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.payment_provider import PaymentProvider
from src.domain.enums.payment_status import PaymentStatus
from src.domain.enums.plan_code import PlanCode
from src.domain.enums.provider_payment_state import ProviderPaymentState


@dataclass
class Phase4State:
    subscriptions: dict[str, UserSubscription] = field(default_factory=dict)
    payments: dict[int, Payment] = field(default_factory=dict)
    payment_created_at: dict[int, datetime] = field(default_factory=dict)
    events: dict[tuple[str, str], PaymentEvent] = field(default_factory=dict)
    next_payment_id: int = 1
    next_event_id: int = 1

    def add_payment(self, payment: Payment, *, created_at: datetime) -> Payment:
        if payment.id is None:
            payment.id = self.next_payment_id
            self.next_payment_id += 1
        self.payments[payment.id] = payment
        self.payment_created_at[payment.id] = created_at
        return payment


class FakeUserSubscriptionRepository:
    def __init__(self, state: Phase4State) -> None:
        self._state = state

    async def insert_free_if_not_exists(self, user_id: str) -> UserSubscription:
        if user_id not in self._state.subscriptions:
            self._state.subscriptions[user_id] = UserSubscription(user_id=user_id)
        return self._state.subscriptions[user_id]

    async def get_by_user_id(
        self, user_id: str, *, for_update: bool = False
    ) -> UserSubscription | None:
        return self._state.subscriptions.get(user_id)

    async def save(self, subscription: UserSubscription) -> None:
        self._state.subscriptions[subscription.user_id] = subscription


class FakePaymentRepository:
    def __init__(self, state: Phase4State) -> None:
        self._state = state

    async def create(self, payment: Payment) -> Payment:
        created = self._state.add_payment(
            payment, created_at=datetime.now(timezone.utc)
        )
        created.metadata = {
            **created.metadata,
            "payment_id": str(created.id),
            "user_id": created.user_id,
            "plan_code": created.plan_code.value,
        }
        return created

    async def save(self, payment: Payment) -> None:
        assert payment.id is not None
        self._state.payments[payment.id] = payment

    async def get_by_id(
        self, payment_id: int, *, for_update: bool = False
    ) -> Payment | None:
        return self._state.payments.get(payment_id)

    async def find_by_provider_payment_id(
        self,
        provider: PaymentProvider,
        provider_payment_id: str,
        *,
        for_update: bool = False,
    ) -> Payment | None:
        return next(
            (
                payment
                for payment in self._state.payments.values()
                if payment.provider is provider
                and payment.provider_payment_id == provider_payment_id
            ),
            None,
        )

    async def find_reusable_pending(
        self,
        *,
        user_id: str,
        plan_code: PlanCode,
        provider: PaymentProvider,
        created_after: datetime,
    ) -> Payment | None:
        candidates = [
            payment
            for payment in self._state.payments.values()
            if payment.user_id == user_id
            and payment.plan_code is plan_code
            and payment.provider is provider
            and payment.status
            in (PaymentStatus.PENDING, PaymentStatus.PROCESSING)
            and (
                self._state.payment_created_at[payment.id] >= created_after
                or payment.provider_payment_id is None
            )
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda payment: payment.id or 0)

    async def exists_review_for_user(self, user_id: str) -> bool:
        return any(
            payment.user_id == user_id
            and payment.status is PaymentStatus.REVIEW
            for payment in self._state.payments.values()
        )

    async def acquire_user_checkout_lock(self, user_id: str) -> None:
        return None


class FakePaymentEventRepository:
    def __init__(self, state: Phase4State) -> None:
        self._state = state

    async def insert_if_not_exists(
        self, event: PaymentEvent
    ) -> tuple[PaymentEvent, bool]:
        key = (event.provider.value, event.provider_event_id)
        existing = self._state.events.get(key)
        if existing is not None:
            return existing, False
        event.id = self._state.next_event_id
        self._state.next_event_id += 1
        self._state.events[key] = event
        return event, True

    async def find_by_provider_event_id(
        self, provider: PaymentProvider, provider_event_id: str
    ) -> PaymentEvent | None:
        return self._state.events.get((provider.value, provider_event_id))

    async def save(self, event: PaymentEvent) -> None:
        self._state.events[(event.provider.value, event.provider_event_id)] = event


class FakeUnitOfWork:
    def __init__(self, state: Phase4State) -> None:
        self.user_subscriptions = FakeUserSubscriptionRepository(state)
        self.payments = FakePaymentRepository(state)
        self.payment_events = FakePaymentEventRepository(state)

    async def __aenter__(self) -> "FakeUnitOfWork":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


class FakePaymentGateway:
    """Gateway configurable: resultados o excepciones en orden."""

    def __init__(
        self,
        outcomes: list[object] | None = None,
        retrieve_outcomes: list[object] | None = None,
    ) -> None:
        self.outcomes = list(outcomes or [])
        self.retrieve_outcomes = list(retrieve_outcomes or [])
        self.requests: list[ProviderPaymentRequestDto] = []
        self.status_requests: list[str] = []

    async def create_payment(
        self, request: ProviderPaymentRequestDto
    ) -> ProviderPaymentSessionDto:
        self.requests.append(request)
        outcome = (
            self.outcomes.pop(0)
            if self.outcomes
            else ProviderPaymentSessionDto(
                provider=PaymentProvider.STRIPE,
                provider_payment_id=(
                    "pi_test_123"
                    if len(self.requests) == 1
                    else f"pi_test_{len(self.requests)}"
                ),
                checkout_token=(
                    "pi_test_123_secret_abc"
                    if len(self.requests) == 1
                    else f"pi_test_{len(self.requests)}_secret_abc"
                ),
            )
        )
        if isinstance(outcome, Exception):
            raise outcome
        assert isinstance(outcome, ProviderPaymentSessionDto)
        return outcome

    async def retrieve_payment(
        self, provider_payment_id: str
    ) -> ProviderPaymentStatusDto:
        self.status_requests.append(provider_payment_id)
        outcome = (
            self.retrieve_outcomes.pop(0)
            if self.retrieve_outcomes
            else ProviderPaymentStatusDto(
                provider=PaymentProvider.STRIPE,
                provider_payment_id=provider_payment_id,
                state=ProviderPaymentState.IN_PROGRESS,
                amount_centavos=9_900,
                currency="mxn",
            )
        )
        if isinstance(outcome, Exception):
            raise outcome
        assert isinstance(outcome, ProviderPaymentStatusDto)
        return outcome


class FakeWebhookHandler:
    def __init__(
        self, dto: PaymentWebhookEventDto, *, valid: bool = True
    ) -> None:
        self.dto = dto
        self.valid = valid

    async def verify_signature(self, headers: object, raw_body: bytes) -> bool:
        return self.valid

    async def parse_event(self, raw_body: bytes) -> PaymentWebhookEventDto:
        return self.dto
