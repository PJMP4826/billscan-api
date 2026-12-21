import asyncio
import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from phase2_fakes import FakeUnitOfWork, Phase2Stack, make_hash
from src.application.use_cases.create_fiscal_info_use_case import (
    CreateFiscalInfoUseCase,
)
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.plan_code import PlanCode
from src.domain.errors.free_rfc_claim_error import (
    RfcChangeRequiresSubscriptionError,
    RfcFreeTrialUnavailableError,
)
from src.domain.value_objects.user_id import UserId

_USER_1 = "free_user_1"
_USER_2 = "free_user_2"
_PAID_USER = "paid_user"
_RFC_A = "ACM010101AAA"
_RFC_B = "BBM010101BBB"
_T0 = datetime(2026, 2, 1, tzinfo=timezone.utc)


class _FakeEncryptor:
    def encrypt(self, value: str) -> str:
        return f"enc({value})"


class _FakeRfcFingerprint:
    def fingerprint(self, rfc: str) -> str:
        return hashlib.sha256(rfc.encode()).hexdigest()


def _build_fiscal_use_case(stack: Phase2Stack) -> CreateFiscalInfoUseCase:
    return CreateFiscalInfoUseCase(
        unit_of_work_factory=lambda: FakeUnitOfWork(stack.state),  # type: ignore[arg-type]
        encryptor=_FakeEncryptor(),  # type: ignore[arg-type]
        rfc_fingerprint=_FakeRfcFingerprint(),  # type: ignore[arg-type]
        claim_free_rfc_use_case=stack.claim_use_case,
    )


def _save_fiscal(
    stack: Phase2Stack, user_id: str, rfc: str
) -> bool:
    return asyncio.run(
        _build_fiscal_use_case(stack).execute(
            user_id=UserId(user_id),
            rfc=rfc,
            razon_social="ACME SA DE CV",
            email="facturas@acme.mx",
            cp="06600",
            address="CALLE REFORMA 222",
            regimens=[],
            use_cfdi_code_default="G03",
        )
    )


def _set_paid(stack: Phase2Stack, user_id: str, limit: int = 5) -> None:
    subscription = UserSubscription(user_id=user_id)
    subscription.activate_paid(
        plan_code=PlanCode.PRO,
        period_start=_T0,
        period_end=_T0 + timedelta(days=30),
        confirmed_at=_T0,
        contracted_invoices_limit=limit,
    )
    stack.state.subscriptions[user_id] = subscription


def test_second_free_user_cannot_save_rfc_claimed_by_another_free_user_on_reservation():
    stack = Phase2Stack()
    rfc_hash = make_hash("a")

    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_1,
            rfc_hash=rfc_hash,
            receipt_id=1,
            now=_T0,
        )
    )

    with pytest.raises(RfcFreeTrialUnavailableError) as exc_info:
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_2,
                rfc_hash=rfc_hash,
                receipt_id=2,
                now=_T0,
            )
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.error_code == "RFC_FREE_TRIAL_UNAVAILABLE"
    assert exc_info.value.details["requires_subscription"] is True
    assert 2 not in stack.state.usages
    assert stack.state.claims[rfc_hash].user_id == _USER_1
    assert stack.state.claims[rfc_hash].first_receipt_id == 1


def test_second_free_user_cannot_save_rfc_claimed_after_first_invoice():
    stack = Phase2Stack()

    assert _save_fiscal(stack, _USER_1, _RFC_A) is True
    rfc_a_hash = _FakeRfcFingerprint().fingerprint(_RFC_A)
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_1,
            rfc_hash=rfc_a_hash,
            receipt_id=1,
            now=_T0,
        )
    )

    with pytest.raises(RfcFreeTrialUnavailableError):
        _save_fiscal(stack, _USER_2, _RFC_A)

    assert _USER_2 not in stack.state.fiscal_rows
    assert stack.state.claims[rfc_a_hash].user_id == _USER_1


def test_free_user_can_change_rfc_before_first_free_invoice():
    stack = Phase2Stack()

    _save_fiscal(stack, _USER_1, _RFC_A)
    _save_fiscal(stack, _USER_1, _RFC_B)

    expected_hash = _FakeRfcFingerprint().fingerprint(_RFC_B)
    assert stack.state.fiscal_rows[_USER_1]["rfc_hash"] == expected_hash
    assert stack.state.claims == {}


def test_free_user_cannot_change_rfc_after_first_free_invoice():
    stack = Phase2Stack()
    _save_fiscal(stack, _USER_1, _RFC_A)
    rfc_a_hash = _FakeRfcFingerprint().fingerprint(_RFC_A)

    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_1,
            rfc_hash=rfc_a_hash,
            receipt_id=1,
            now=_T0,
        )
    )

    with pytest.raises(RfcChangeRequiresSubscriptionError) as exc_info:
        _save_fiscal(stack, _USER_1, _RFC_B)

    assert exc_info.value.status_code == 403
    assert exc_info.value.error_code == "RFC_CHANGE_REQUIRES_SUBSCRIPTION"
    assert exc_info.value.details["requires_subscription"] is True
    assert stack.state.fiscal_rows[_USER_1]["rfc_hash"] == rfc_a_hash

    # Guardar el mismo RFC sigue permitido.
    _save_fiscal(stack, _USER_1, _RFC_A)
    assert stack.state.fiscal_rows[_USER_1]["rfc_hash"] == rfc_a_hash


def test_paid_user_can_use_claimed_rfc_without_creating_or_modifying_claims():
    stack = Phase2Stack()
    rfc_hash = make_hash("b")
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_1,
            rfc_hash=rfc_hash,
            receipt_id=1,
            now=_T0,
        )
    )
    claim_before = stack.state.claims[rfc_hash]

    _set_paid(stack, _PAID_USER, limit=2)
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_PAID_USER,
            rfc_hash=rfc_hash,
            receipt_id=2,
            now=_T0,
        )
    )

    assert stack.state.claims == {rfc_hash: claim_before}
    assert stack.state.claims[rfc_hash].user_id == _USER_1
    assert stack.state.claims[rfc_hash].first_receipt_id == 1
    assert stack.state.usages[2]["user_id"] == _PAID_USER


def test_two_paid_users_can_share_rfc_and_claim_persists_after_upgrade():
    stack = Phase2Stack()
    rfc_hash = make_hash("c")
    _save_fiscal(stack, _USER_1, _RFC_A)
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_1,
            rfc_hash=rfc_hash,
            receipt_id=1,
            now=_T0,
        )
    )

    subscription = stack.state.subscriptions[_USER_1]
    subscription.activate_paid(
        plan_code=PlanCode.STANDARD,
        period_start=_T0,
        period_end=_T0 + timedelta(days=30),
        confirmed_at=_T0,
        contracted_invoices_limit=2,
    )
    # El claim gratuito persiste tras pasar a pagado.
    assert stack.state.claims[rfc_hash].user_id == _USER_1

    # El pagado puede facturar con otro RFC y no crea claim por ello.
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_1,
            rfc_hash=make_hash("d"),
            receipt_id=2,
            now=_T0,
        )
    )
    assert len(stack.state.claims) == 1

    # Otro pagado puede usar el mismo RFC reclamado por el usuario gratuito.
    _set_paid(stack, _PAID_USER, limit=2)
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_PAID_USER,
            rfc_hash=rfc_hash,
            receipt_id=3,
            now=_T0,
        )
    )
    assert len(stack.state.claims) == 1
    assert stack.state.claims[rfc_hash].user_id == _USER_1


def test_same_free_user_retry_reuses_claim_and_quota():
    stack = Phase2Stack()
    rfc_hash = make_hash("e")

    for _ in range(2):
        asyncio.run(
            stack.reserve_use_case.execute(
                user_id=_USER_1,
                rfc_hash=rfc_hash,
                receipt_id=1,
                now=_T0,
            )
        )

    assert stack.state.claims[rfc_hash].first_receipt_id == 1
    assert len(stack.state.usages) == 1


def test_free_user_can_save_same_claimed_rfc_if_profile_did_not_exist_yet():
    stack = Phase2Stack()
    rfc_hash = _FakeRfcFingerprint().fingerprint(_RFC_A)
    asyncio.run(
        stack.reserve_use_case.execute(
            user_id=_USER_1,
            rfc_hash=rfc_hash,
            receipt_id=1,
            now=_T0,
        )
    )

    _save_fiscal(stack, _USER_1, _RFC_A)

    assert stack.state.fiscal_rows[_USER_1]["rfc_hash"] == (
        _FakeRfcFingerprint().fingerprint(_RFC_A)
    )
    assert stack.state.claims[rfc_hash].user_id == _USER_1
