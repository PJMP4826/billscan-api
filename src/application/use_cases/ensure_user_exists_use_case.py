from src.domain.entities.authenticated_user import AuthenticatedUser
from src.domain.ports.repositories.user_repository_port import UserRepositoryPort
from src.domain.ports.repositories.user_subscription_repository_port import (
    UserSubscriptionRepositoryPort,
)


class EnsureUserExistsUseCase:
    """Garantiza que el usuario autenticado exista en la tabla `users`.

    La fuente de verdad de los usuarios es Clerk; esta tabla es un espejo
    local que se puebla de forma perezosa en la primera petición autenticada.
    También crea de forma idempotente su suscripción FREE inicial.
    """

    def __init__(
        self,
        users_repository: UserRepositoryPort,
        user_subscription_repository: UserSubscriptionRepositoryPort,
    ) -> None:
        self._users_repository = users_repository
        self._user_subscription_repository = user_subscription_repository

    async def execute(self, user: AuthenticatedUser) -> None:
        # `insert_if_new` es idempotente: evita el check-then-insert (TOCTOU)
        # cuando llegan peticiones concurrentes del mismo usuario nuevo.
        await self._users_repository.insert_if_new(user)
        await self._user_subscription_repository.insert_free_if_not_exists(
            user.user_id.value
        )
