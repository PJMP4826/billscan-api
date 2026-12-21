import asyncio
from datetime import datetime
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from src.application.dtos.billing_customer_regime_dto import BillingCustomerRegimeDto
from src.application.use_cases.claim_free_rfc_use_case import ClaimFreeRfcUseCase
from src.application.use_cases.create_fiscal_info_use_case import (
    CreateFiscalInfoUseCase,
)
from src.domain.entities.user_subscription import UserSubscription
from src.domain.enums.tax_regime import TaxRegime
from src.domain.value_objects.user_id import UserId

_USER_ID = "ac9890c6-194b-4b7e-9aa0-2caae7db6c17"
_FECHA_ALTA_SAT = datetime(2024, 1, 15, 10, 30)


class _FakeEncryptor:
    def encrypt(self, value: str) -> str:
        return f"enc({value})"


class _FakeRfcFingerprint:
    def fingerprint(self, rfc: str) -> str:
        return f"hash:{rfc.strip().upper()}"


class _FakeFiscalInfoRepository:
    def __init__(self) -> None:
        self.inserted: list[dict[str, Any]] = []
        self.regimens_by_fiscal_info: dict[int, list[tuple[str, str, Any]]] = {}
        self.ids_by_user: dict[str, int] = {}
        self.hashes_by_user: dict[str, str] = {}

    async def upsert_fiscal_info(self, **kwargs: Any) -> tuple[int, bool]:
        self.inserted.append(kwargs)
        user_id = kwargs["user_id"]
        self.hashes_by_user[user_id] = kwargs["rfc_hash"]
        created = user_id not in self.ids_by_user
        if created:
            self.ids_by_user[user_id] = 7
        return self.ids_by_user[user_id], created

    async def get_rfc_hash_by_user_id(self, user_id: str) -> str | None:
        return self.hashes_by_user.get(user_id)

    async def replace_regimens(
        self, fiscal_info_id: int, regimens: list[tuple[str, str, Any]]
    ) -> None:
        self.regimens_by_fiscal_info[fiscal_info_id] = list(regimens)


class _FakeUserSubscriptionRepository:
    def __init__(self) -> None:
        self.subscriptions: dict[str, UserSubscription] = {}

    async def insert_free_if_not_exists(self, user_id: str) -> UserSubscription:
        if user_id not in self.subscriptions:
            self.subscriptions[user_id] = UserSubscription(user_id=user_id)
        return self.subscriptions[user_id]

    async def get_by_user_id(
        self, user_id: str, *, for_update: bool = False
    ) -> UserSubscription | None:
        return self.subscriptions.get(user_id)

    async def save(self, subscription: UserSubscription) -> None:
        self.subscriptions[subscription.user_id] = subscription


class _FakeFreeRfcClaimRepository:
    def __init__(self) -> None:
        self.claims: dict[str, Any] = {}

    async def find_by_rfc_hash(self, rfc_hash: str, *, for_update: bool = False):
        return self.claims.get(rfc_hash)

    async def find_by_user_id(self, user_id: str):
        return next(
            (claim for claim in self.claims.values() if claim.user_id == user_id),
            None,
        )

    async def claim_or_get(self, *, rfc_hash: str, user_id: str, first_receipt_id: int):
        raise AssertionError("El guardado fiscal no debe crear claims")


class _FakeUnitOfWork:
    def __init__(self, fiscal_repository: _FakeFiscalInfoRepository) -> None:
        self.fiscal_info = fiscal_repository
        self.user_subscriptions = _FakeUserSubscriptionRepository()
        self.free_rfc_claims = _FakeFreeRfcClaimRepository()

    async def __aenter__(self) -> "_FakeUnitOfWork":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None


def _build_use_case() -> tuple[CreateFiscalInfoUseCase, _FakeFiscalInfoRepository]:
    repository = _FakeFiscalInfoRepository()
    claim_repository = _FakeFreeRfcClaimRepository()
    use_case = CreateFiscalInfoUseCase(
        unit_of_work_factory=lambda: _FakeUnitOfWork(repository),  # type: ignore[arg-type]
        encryptor=_FakeEncryptor(),  # type: ignore[arg-type]
        rfc_fingerprint=_FakeRfcFingerprint(),  # type: ignore[arg-type]
        claim_free_rfc_use_case=ClaimFreeRfcUseCase(  # type: ignore[arg-type]
            claim_repository=claim_repository
        ),
    )
    return use_case, repository


def test_execute_persists_encrypted_info_and_regimen():
    use_case, repository = _build_use_case()

    asyncio.run(
        use_case.execute(
            user_id=UserId(_USER_ID),
            rfc="ACM010101AAA",
            razon_social="ACME SA DE CV",
            email="facturas@acme.mx",
            cp="06600",
            address="CALLE REFORMA 222",
            regimens=[
                BillingCustomerRegimeDto(
                    code=TaxRegime.R601, fecha_alta_sat=_FECHA_ALTA_SAT
                )
            ],
            use_cfdi_code_default="G03",
        )
    )

    assert len(repository.inserted) == 1
    inserted = repository.inserted[0]
    assert inserted["rfc"] == "enc(ACM010101AAA)"
    assert inserted["rfc_hash"] == "hash:ACM010101AAA"
    assert inserted["razon_social"] == "enc(ACME SA DE CV)"
    assert inserted["email"] == "enc(facturas@acme.mx)"
    assert inserted["cp"] == "enc(06600)"
    assert inserted["address"] == "enc(CALLE REFORMA 222)"
    assert inserted["use_cfdi_code_default"] == "G03"

    assert repository.regimens_by_fiscal_info[7] == [
        ("601", TaxRegime.R601.description, _FECHA_ALTA_SAT)
    ]


def test_execute_is_idempotent_and_replaces_regimens_for_same_user():
    use_case, repository = _build_use_case()

    first_created = asyncio.run(
        use_case.execute(
            user_id=UserId(_USER_ID),
            rfc="ACM010101AAA",
            razon_social="ACME SA DE CV",
            email="facturas@acme.mx",
            cp="06600",
            address="CALLE REFORMA 222",
            regimens=[
                BillingCustomerRegimeDto(
                    code=TaxRegime.R601, fecha_alta_sat=_FECHA_ALTA_SAT
                )
            ],
            use_cfdi_code_default="G03",
        )
    )
    second_created = asyncio.run(
        use_case.execute(
            user_id=UserId(_USER_ID),
            rfc="ACM010101AAA",
            razon_social="ACME SA DE CV",
            email="facturas@acme.mx",
            cp="06700",
            address="CALLE REFORMA 333",
            regimens=[
                BillingCustomerRegimeDto(
                    code=TaxRegime.R612, fecha_alta_sat=_FECHA_ALTA_SAT
                )
            ],
            use_cfdi_code_default="G03",
        )
    )

    assert first_created is True
    assert second_created is False
    assert len(repository.inserted) == 2
    assert repository.ids_by_user[_USER_ID] == 7
    assert repository.regimens_by_fiscal_info[7] == [
        ("612", TaxRegime.R612.description, _FECHA_ALTA_SAT)
    ]


def test_invalid_regimen_is_rejected_before_persisting():
    """El régimen llega tipado: un código fuera del enum no se puede construir.

    La validación ocurre en el borde (request/`BillingCustomerRegimeDto`), así
    que el caso de uso nunca ve un código inválido ni toca la base de datos.
    """
    adapter = TypeAdapter(BillingCustomerRegimeDto)

    with pytest.raises(ValidationError):
        adapter.validate_python({"code": "999"})

    with pytest.raises(ValueError):
        TaxRegime("999")
