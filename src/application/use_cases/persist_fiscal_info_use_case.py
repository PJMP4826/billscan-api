from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import date
from typing import Any

from src.application.dtos.billing_customer_regime_dto import BillingCustomerRegimeDto
from src.application.use_cases.claim_free_rfc_use_case import ClaimFreeRfcUseCase
from src.config.logger import logger
from src.domain.ports.data_encryptor import DataEncryptor
from src.domain.ports.rfc_fingerprint_port import RfcFingerprintPort
from src.domain.ports.unit_of_work_port import UnitOfWorkPort
from src.shared.errors.infrastructure_exceptions import PostgresDBException


class PersistFiscalInfoUseCase(ABC):
    """Caso de uso base para registrar la información fiscal de un usuario.

    Concentra el paso que **siempre** es igual sin importar de dónde vengan los
    datos: encriptar los campos sensibles, calcular el hash del RFC, validar
    claim gratuito, hacer upsert de ``fiscal_info`` y reemplazar los regímenes.

    Las subclases solo se encargan de *obtener* los datos (desde la request o
    desde una Constancia de Situación Fiscal) y de delegar aquí.
    """

    def __init__(
        self,
        unit_of_work_factory: Callable[[], UnitOfWorkPort],
        encryptor: DataEncryptor,
        rfc_fingerprint: RfcFingerprintPort,
        claim_free_rfc_use_case: ClaimFreeRfcUseCase,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._encryptor = encryptor
        self._rfc_fingerprint = rfc_fingerprint
        self._claim_free_rfc_use_case = claim_free_rfc_use_case

    @abstractmethod
    async def execute(self, *args: Any, **kwargs: Any) -> bool:
        """Obtiene los datos fiscales y los persiste.

        Devuelve ``True`` si la información fiscal fue creada o ``False`` si se
        actualizó la existente. Cada subclase define la firma concreta, porque
        el origen de los datos cambia (request del usuario vs. archivo de la
        constancia).
        """

    async def _persist_fiscal_info(
        self,
        *,
        user_id: str,
        rfc: str,
        razon_social: str,
        email: str,
        cp: str,
        address: str | None,
        regimens: list[BillingCustomerRegimeDto],
        use_cfdi_code_default: str,
    ) -> bool:
        """Encripta los datos sensibles, valida claim y persiste atómicamente."""
        rfc_hash = self._rfc_fingerprint.fingerprint(rfc)
        encrypted_rfc = self._encryptor.encrypt(rfc)
        encrypted_email = self._encryptor.encrypt(email)
        encrypted_razon_social = self._encryptor.encrypt(razon_social)
        encrypted_address = self._encryptor.encrypt(address) if address else None
        encrypted_cp = self._encryptor.encrypt(cp)

        try:
            async with self._unit_of_work_factory() as uow:
                await uow.user_subscriptions.insert_free_if_not_exists(user_id)
                subscription = await uow.user_subscriptions.get_by_user_id(
                    user_id, for_update=True
                )
                if subscription is None:
                    raise RuntimeError(
                        "No se pudo cargar la suscripción del usuario."
                    )

                previous_rfc_hash = (
                    await uow.fiscal_info.get_rfc_hash_by_user_id(user_id)
                )
                await self._claim_free_rfc_use_case.validate_for_fiscal_save(
                    user_id=user_id,
                    rfc_hash=rfc_hash,
                    previous_rfc_hash=previous_rfc_hash,
                    subscription=subscription,
                    claims=uow.free_rfc_claims,
                )

                fiscal_info_id, created = (
                    await uow.fiscal_info.upsert_fiscal_info(
                        user_id=user_id,
                        rfc=encrypted_rfc,
                        rfc_hash=rfc_hash,
                        razon_social=encrypted_razon_social,
                        email=encrypted_email,
                        cp=encrypted_cp,
                        address=encrypted_address,
                        use_cfdi_code_default=use_cfdi_code_default,
                    )
                )

                await uow.fiscal_info.replace_regimens(
                    fiscal_info_id=fiscal_info_id,
                    regimens=[
                        (
                            regimen.code.value,
                            regimen.code.description,
                            regimen.fecha_alta_sat or date.today(),
                        )
                        for regimen in regimens
                    ],
                )
        except PostgresDBException as e:
            logger.debug(f"Error al registrar información fiscal: {e}")
            raise

        return created
