from enum import Enum


class PlanCode(str, Enum):
    """Códigos de los planes del catálogo.

    El orden de declaración es el orden canónico en que se exponen los
    planes en la API.
    """

    FREE = "free"
    EMPRENDEDOR = "emprendedor"
    STANDARD = "standard"
    PRO = "pro"
    PLUS = "plus"

    @property
    def is_free(self) -> bool:
        return self is PlanCode.FREE

    @property
    def is_paid(self) -> bool:
        return self is not PlanCode.FREE
