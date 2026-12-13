from src.domain.enums.billing_failure_reason import BillingFailureReason
from src.domain.enums.billing_status import BillingStatus
from src.domain.errors.receipt_error import ReceiptNotFoundError
from src.domain.value_objects.billing_failure import BillingFailure
from src.shared.errors.base_exception import BaseAppException


def test_builds_failure_from_domain_exception():
    failure = BillingFailure.from_exception(ReceiptNotFoundError())

    assert failure.code == "RECEIPT_NOT_FOUND"
    assert failure.message == "Ticket no encontrado"


def test_builds_failure_from_generic_exception_using_default_code():
    failure = BillingFailure.from_exception(RuntimeError("boom"))

    assert failure.code == BaseAppException.default_error_code
    assert failure.message == "boom"


def test_reason_from_code_resolves_known_reasons():
    assert (
        BillingFailureReason.from_code("RECEIPT_EXPIRED")
        is BillingFailureReason.RECEIPT_EXPIRED
    )
    assert (
        BillingFailureReason.from_code("receipt_expired")
        is BillingFailureReason.RECEIPT_EXPIRED
    )
    assert BillingFailureReason.from_code("BROWSER_RUN_FAILED") is None
    assert BillingFailureReason.from_code(None) is None


def test_domain_reasons_are_disjoint_from_infrastructure_codes():
    infrastructure_codes = {
        "BROWSER_RUN_FAILED",
        "BROWSER_RUN_CANCELLED",
        "BROWSER_RUN_TIMEOUT",
        "BROWSER_INVALID_OUTPUT",
        "BROWSER_STATUS_ERROR",
        "BROWSER_FILES_ERROR",
        "BROWSER_USE_ERROR",
        "BILLING_PROVIDER_ERROR",
        "BILLING_AUTH_ERROR",
        "BILLING_INSUFFICIENT_BALANCE",
        "BILLING_SPEND_LIMIT_EXCEEDED",
        "BILLING_FILES_NOT_READY",
        "BILLING_SESSION_NOT_FOUND",
        "BILLING_EXTERNAL_ID_CONFLICT",
        "BILLING_UNREADABLE_TICKET",
        "BILLING_RATE_LIMIT",
    }

    assert {reason.value for reason in BillingFailureReason}.isdisjoint(
        infrastructure_codes
    )



def test_is_user_facing_true_for_business_failure():
    assert (
        BillingFailure.is_user_facing(BillingStatus.FAILED, "RECEIPT_EXPIRED")
        is True
    )
    assert BillingFailure.is_user_facing("FAILED", "receipt_expired") is True


def test_is_user_facing_false_for_infrastructure_or_other_statuses():
    assert (
        BillingFailure.is_user_facing(BillingStatus.FAILED, "BROWSER_RUN_FAILED")
        is False
    )
    assert (
        BillingFailure.is_user_facing(BillingStatus.COMPLETED, "RECEIPT_EXPIRED")
        is False
    )
    assert BillingFailure.is_user_facing("NOT_REQUESTED", None) is False

