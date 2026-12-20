from collections.abc import Sequence

from src.domain.enums.plan_code import PlanCode
from src.domain.value_objects.plan_offer import PlanOffer


def validate_catalog(offers: Sequence[PlanOffer]) -> None:
    """Valida la integridad del catálogo de planes.

    Falla con `ValueError` si el catálogo está vacío, tiene códigos
    duplicados, le falta algún plan acordado o si las ofertas gratuitas/pagadas
    no cumplen las reglas de precio. Se invoca al construir el catálogo para
    impedir el arranque con un catálogo inválido.
    """

    if not offers:
        raise ValueError("Plan catalog must not be empty.")

    errors: list[str] = []
    seen: set[PlanCode] = set()
    by_code: dict[PlanCode, PlanOffer] = {}

    for offer in offers:
        if not isinstance(offer, PlanOffer): # type: ignore
            errors.append(
                f"Catalog entry must be a PlanOffer, got {type(offer).__name__}."
            )
            continue
        if offer.code in seen:
            errors.append(f"Duplicate plan code: {offer.code.value!r}.")
        seen.add(offer.code)
        by_code[offer.code] = offer

    missing = [code.value for code in PlanCode if code not in seen]
    if missing:
        errors.append(f"Missing plans in catalog: {', '.join(missing)}.")

    free_offer = by_code.get(PlanCode.FREE)
    if free_offer is not None:
        if free_offer.price is not None:
            errors.append("The FREE plan must not have a price.")
        if free_offer.is_purchasable:
            errors.append("The FREE plan must not be purchasable.")

    for code in PlanCode:
        if code is PlanCode.FREE:
            continue
        paid_offer = by_code.get(code)
        if paid_offer is None:
            continue
        if paid_offer.price is None:
            errors.append(f"Paid plan {code.value!r} must have a price.")
        if not paid_offer.is_purchasable:
            errors.append(f"Paid plan {code.value!r} must be purchasable.")

    if errors:
        raise ValueError("Invalid plan catalog: " + " ".join(errors))
