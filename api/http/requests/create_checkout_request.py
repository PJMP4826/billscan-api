from pydantic import BaseModel, ConfigDict, Field


class CreateCheckoutRequest(BaseModel):
    """Checkout de un plan pagado.

    Solo se acepta `plan_code`: el precio, el límite y el usuario los
    resuelve el servidor desde el catálogo y el token. Cualquier campo
    extra (amount, price_id, user_id...) se rechaza.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    plan_code: str = Field(
        ...,
        min_length=1,
        max_length=32,
        description="Código del plan pagado: emprendedor, standard, pro o plus",
    )
