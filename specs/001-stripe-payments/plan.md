# Plan técnico: Pagos y suscripciones con Stripe

- **Feature**: `001-stripe-payments`
- **Especificación**: [spec.md](./spec.md)
- **Decisiones**: [decisions.md](./decisions.md)
- **Modelo de datos**: [data-model.md](./data-model.md)
- **Contratos**: [API](./contracts/api-endpoints.md) · [Webhooks](./contracts/stripe-webhooks.md)
- **Tareas**: [tasks.md](./tasks.md)
- **Addendum de diseño**: [plan-contracted-invoices-limit.md](./plan-contracted-invoices-limit.md) (snapshot del límite contratado)

## 1. Contexto técnico actual

| Aspecto | Estado real del repositorio |
| --- | --- |
| Lenguaje | Python 3.13 (`python:3.13-slim` en `Dockerfile`). |
| Framework HTTP | FastAPI `0.136.1`, Uvicorn `0.47.0`, Pydantic `2.13.4`. |
| Persistencia | PostgreSQL con SQLAlchemy async (`asyncpg`), usando SQL explícito con `text()`. No hay modelos ORM ni repositorios basados en `Session`. |
| Migraciones | Alembic `1.18.4`; head actual `f5a9c2e7d1b4_add_provider_session_id_to_receipt_billing_details.py`. |
| Transacciones | `SQLDatabaseConnectionManager.engine.begin()` y transacciones por repositorio. `transaction()` envuelve cualquier excepción en `PostgresDBException`. |
| Autenticación | Clerk (`clerk-backend-api==7.1.0`) mediante `get_current_user_id` en `api/http/dependencies.py`. |
| Errores | `BaseAppException` y subclases en `src/shared/errors/base_exception.py`; handler global en `api/middlewares/exception_handlers/exception_handlers.py`. |
| Cuota actual | `invoice_quota_usages` por `rfc_hash` y `receipt_id`, con advisory lock por RFC. No distingue usuario ni periodo. |
| Perfil fiscal | `fiscal_info` con `UNIQUE(user_id)`. |
| Pruebas | `pytest`; pruebas en `test/application/use_cases`, `test/api` y `test/domain` (a crear). |
| Configuración | `pydantic-settings` en `src/config/settings.py`, cargando `.env`. |

Restricciones de arquitectura vigentes:

- Mantener el estilo de SQL explícito y transacciones controladas; no introducir ORM.
- No romper los endpoints existentes salvo los cambios explícitos de cuota y suscripción.
- El catálogo de planes se valida al arranque.
- El reset de datos está permitido porque no hay usuarios reales.

## 2. Arquitectura propuesta

### 2.1 Capas

```text
api/http
  controllers, requests, dependencies
        |
        v
src/application/use_cases
  checkout, subscription, quota, claims, webhook
        |
        v
src/domain
  entities, enums, value objects, services, ports
        ^
        |
src/infrastructure
  catalog adapter, Stripe adapter, SQL repositories, UoW
```

### 2.2 Principios

- El dominio no conoce Stripe ni SQL.
- Los eventos de pago se traducen a tipos de dominio genéricos (`PaymentEventKind`) en memoria; su tipo crudo se conserva para auditoría y no se persiste el tipo normalizado.
- El catálogo es la fuente de planes, precios, periodicidad y de la oferta de límites para nuevas compras; los planes pagados activos usan el snapshot persistido en la suscripción.
- La suscripción es la fuente de verdad de elegibilidad, estado, periodo y límite contratado.
- La cuota se reserva de forma atómica y separada por usuario/periodo; usadas y restantes se derivan por conteo, sin contadores persistidos.
- Los pagos conservan el snapshot comercial de la compra (`plan_code`, `amount_centavos`, `currency`, `contracted_invoices_limit`); no se normalizan en varias tablas en el MVP.
- Los claims gratuitos protegen el trial, no el uso pagado.
- Los webhooks se validan, persisten y procesan de forma idempotente.
- No se inician reembolsos ni se procesan eventos de reembolso/disputa en el MVP; soporte revoca el acceso manualmente fuera de la API.

### 2.3 Dependencias entre componentes

- `PlanCatalogPort` alimenta checkout, suscripción y cálculo de límites.
- `SubscriptionRepository` y `PaymentRepository` comparten el UoW de pagos/suscripciones.
- `InvoiceQuotaRepository` y `FreeRfcClaimRepository` comparten la transacción de reserva.
- `PaymentGatewayPort` abstrae la creación de pagos en el proveedor.
- `PaymentWebhookHandlerPort` abstrae la verificación de firma y el parseo de webhooks.
- `PaymentEventRepository` implementa idempotencia durable.

## 3. Mapa de impacto en archivos

### 3.1 Archivos existentes a modificar

| Archivo | Cambio |
| --- | --- |
| `alembic/versions/f5a9c2e7d1b4_add_provider_session_id_to_receipt_billing_details.py` | Se usa como base; no se edita. La nueva migración depende de este head. |
| `alembic/versions/7f3c2b91d4a8_create_invoice_quota_usages.py` | Referencia del esquema anterior; la nueva migración reemplaza la tabla. |
| `src/config/settings.py` | Agregar Stripe, timezone, TTL de checkout y `livemode`; retirar/deprecar `billing_max_invoices_per_rfc`. |
| `src/shared/errors/base_exception.py` | Agregar `ForbiddenError` y errores de suscripción/RFC/pago. |
| `src/application/use_cases/initiate_billing_use_case.py` | Integrar entitlement, cuota por usuario/periodo, claim y bloqueo de vencido. |
| `src/application/use_cases/submit_receipt_use_case.py` | Pre-check de suscripción/cuota/RFC antes de subir. |
| `src/application/use_cases/ensure_user_exists_use_case.py` | Crear o asegurar suscripción FREE de forma idempotente. |
| `src/application/use_cases/persist_fiscal_info_use_case.py` | Guardar `rfc_hash` y validar claim gratuito. |
| `src/application/use_cases/create_fiscal_info_use_case.py` | Propagar `rfc_hash` y validaciones. |
| `src/application/use_cases/create_fiscal_info_from_csf_use_case.py` | Propagar `rfc_hash` y validaciones. |
| `src/infrastructure/repositories/invoice_quota_repository.py` | Cambiar a cuota por usuario/periodo; soportar conexión externa y claim transaccional. |
| `src/infrastructure/repositories/fiscal_info_repository.py` | Persistir/actualizar `rfc_hash`; consultar RFC actual. |
| `src/infrastructure/repositories/user_repository.py` | Asegurar usuario y suscripción FREE. |
| `src/bootstraps/repositories/repositories_bootstrap.py` | Registrar repositorios nuevos. |
| `src/bootstraps/use_cases_bootstrap.py` | Registrar use cases nuevos y dependencias. |
| `src/bootstraps/app_lifecycle.py` | Construir/validar catálogo y cliente Stripe al arranque. |
| `src/bootstraps/services/infrastructure_bootstrap_services.py` | Registrar adaptadores de catálogo y Stripe. |
| `api/http/dependencies.py` | Dependencias de autenticación para checkout/suscripción. |
| `api/routes/http_api_routes.py` | Registrar `/api/plans` y `/api/subscription`. |
| `api/routes/webhooks_api_routes.py` | Registrar `POST /webhooks/stripe` con body crudo y validación de firma. |
| `main.py` | Asegurar inclusión de rutas y handlers. |
| `requirements.txt` | Agregar `stripe==17.2.0`. |
| `test/application/use_cases/test_initiate_billing_use_case.py` | Adaptar a cuota por usuario/periodo y suscripción. |
| `test/application/use_cases/test_ensure_user_exists_use_case.py` | Adaptar a creación de suscripción FREE. |
| `test/application/use_cases/test_create_fiscal_info_use_case.py` | Cubrir `rfc_hash` y claim. |
| `test/application/use_cases/test_create_fiscal_info_from_csf_use_case.py` | Cubrir `rfc_hash` y claim. |

### 3.2 Archivos nuevos propuestos

| Área | Archivos |
| --- | --- |
| Migración | `alembic/versions/8a1f3c7d9e20_stripe_payments_and_subscriptions.py` |
| Enums | `src/domain/enums/plan_code.py`, `plan_periodicity.py`, `subscription_status.py`, `payment_status.py`, `payment_provider.py`, `payment_environment.py`, `payment_event_kind.py`, `payment_event_outcome.py` |
| Schemas | `src/infrastructure/schemas/stripe_schemas/stripe_payment_event_type.py`, `stripe_webhook_event.py` |
| Value objects | `src/domain/value_objects/limit_value.py`, `price.py`, `plan.py`, `plan_offer.py` |
| Entidades | `src/domain/entities/user_subscription.py`, `payment.py`, `payment_event.py`, `free_rfc_claim.py` |
| Servicios de dominio | `src/domain/services/period_calculator.py`, `catalog_invariants.py`, `entitlement_policy.py` |
| Puertos | `src/domain/ports/plan_catalog_port.py`, `payment_gateway_port.py`, `payment_webhook_handler_port.py`, `repositories/user_subscription_repository_port.py`, `payment_repository_port.py`, `payment_event_repository_port.py`, `free_rfc_claim_repository_port.py`, `unit_of_work_port.py` |
| Mappers | `src/application/mappers/payment_webhook_mapper.py`, `payment_checkout_mapper.py`, `src/infrastructure/mappers/stripe_webhook_mapper.py` |
| Catálogo | `src/infrastructure/catalog/plan_catalog_data.py`, `src/infrastructure/adapters/catalog/hardcoded_plan_catalog_adapter.py` |
| Repositorios | `src/infrastructure/repositories/user_subscription_repository.py`, `payment_repository.py`, `payment_event_repository.py`, `free_rfc_claim_repository.py` |
| UoW | `src/infrastructure/database/sql/sql_unit_of_work.py` |
| Stripe | `src/infrastructure/adapters/stripe/stripe_gateway.py`, `stripe_webhook_handler.py` |
| Casos de uso | `src/application/use_cases/list_plans_use_case.py`, `get_subscription_use_case.py`, `create_checkout_use_case.py`, `handle_stripe_webhook_use_case.py`, `resolve_entitlements_use_case.py`, `reserve_invoice_quota_use_case.py`, `claim_free_rfc_use_case.py` |
| API | `api/http/controllers/list_plans_controller.py`, `get_subscription_controller.py`, `create_checkout_controller.py`, `stripe_webhook_controller.py` |
| Requests/DTOs | `api/http/requests/create_checkout_request.py`, `src/application/dtos/plan_dto.py`, `subscription_dto.py`, `payment_checkout_dto.py`, `provider_payment_request_dto.py`, `provider_payment_session_dto.py`, `payment_webhook_event_dto.py` |
| Errores | `src/domain/errors/subscription_error.py`, `payment_error.py`, `plan_error.py`, `free_rfc_claim_error.py` |
| Pruebas | `test/domain/`, `test/infrastructure/`, `test/api/test_plans_api.py`, `test/api/test_subscription_api.py`, `test/api/test_checkout_api.py`, `test/api/test_stripe_webhook_api.py` |

## 4. Fases de implementación

> Se conservan exactamente los nombres, orden y numeración acordados. Cada fase termina con un checkpoint verificable antes de avanzar.

### Fase 0 — Reset y esquema

**Objetivo**

Dejar una base de datos limpia y un esquema nuevo capaz de soportar suscripciones, pagos, eventos, claims y cuota por usuario/periodo.

**Precondiciones**

- Confirmar que no hay usuarios reales que deban conservarse.
- Respaldo del entorno de desarrollo si se necesita evidencia.
- Alembic en el head `f5a9c2e7d1b4`.

**Entregables**

- Migración Alembic nueva que:
  - Elimina o reemplaza `invoice_quota_usages`.
  - Crea `user_subscriptions`, `payments`, `payment_events` y `free_rfc_claims`.
  - Agrega `contracted_invoices_limit` a `payments` y `user_subscriptions` como snapshot del límite contratado.
  - Agrega `rfc_hash` a `fiscal_info`.
  - Crea índices, llaves únicas y constraints de idempotencia.
- Script/runbook de reset controlado de usuarios y recibos.
- Actualización de `requirements.txt` con `stripe==17.2.0`.
- Configuración base de Stripe/timezone/TTL en `settings.py`.

**Riesgos**

- Orden de borrado por FKs existentes.
- Tipos enum de PostgreSQL y su rollback.
- Pérdida de datos de desarrollo.
- Índices únicos mal definidos que impidan reintentos legítimos.

**Definition of Done / Checkpoint**

- `alembic upgrade head` funciona sobre una base limpia.
- `alembic downgrade -1` funciona y restaura el esquema anterior de cuota.
- Las tablas nuevas existen con sus constraints e índices.
- `fiscal_info` puede almacenar `rfc_hash`.
- No hay datos de usuarios/recibos previos.

### Fase 1 — Dominio y catálogo

**Objetivo**

Modelar planes, límites, precios, periodicidad, estados y cálculo de periodos antes de tocar endpoints.

**Precondiciones**

- Fase 0 completada.
- `stripe==17.2.0` instalado en el entorno de desarrollo.

**Entregables**

- Enums `PlanCode`, `PlanPeriodicity`, `SubscriptionStatus`, `PaymentStatus`, `PaymentProvider`, `PaymentEnvironment`, `PaymentEventKind`, `PaymentEventOutcome`.
- Schemas Pydantic `StripePaymentEventType` y `StripeWebhookEvent` en `src/infrastructure/schemas/stripe_schemas/`.
- Value objects `LimitValue`, `Price`, `Plan`, `PlanOffer`.
- Entidades `UserSubscription`, `Payment`, `PaymentEvent`, `FreeRfcClaim` agnósticas al proveedor.
- `Payment.contracted_invoices_limit` obligatorio y `UserSubscription.contracted_invoices_limit` nulo en FREE y positivo en pagado.
- DTOs de aplicación `ProviderPaymentRequestDto`, `ProviderPaymentSessionDto`, `PaymentWebhookEventDto`, `PaymentCheckoutDto`.
- Mappers `PaymentWebhookMapper`, `PaymentCheckoutMapper` y `StripeWebhookMapper`.
- `PeriodCalculator` con aniversario exacto, timezone y clamp de fin de mes.
- `catalog_invariants` y `HardcodedPlanCatalogAdapter`.
- `PlanCatalogPort`, `PaymentGatewayPort`, `PaymentWebhookHandlerPort` y puertos de repositorios.
- Validación de catálogo al construir el adaptador.
- Pruebas unitarias de dominio y catálogo.

**Riesgos**

- Diferencias entre fecha local y UTC.
- Cálculo incorrecto de fin de mes.
- Catálogo incompleto que pase inadvertido.
- Duplicar la regla de RFC en el plan y en la respuesta.

**Definition of Done / Checkpoint**

- Pruebas unitarias de límites, precios, periodos y catálogo pasan.
- Un catálogo inválido falla al construirse.
- FREE no tiene precio; todos los pagados tienen precio.
- El cálculo de periodo cubre 31 de enero, 29 de febrero y meses de 30 días.
- No hay features ni `rfcs` en `Plan`; las ofertas del catálogo sí exponen textos comerciales.
- El dominio no referencia tipos ni campos exclusivos de Stripe; los mapeos de proveedor viven en infraestructura y los DTOs/mappers genéricos en aplicación.

### Fase 2 — Suscripciones, cuota y RFC

**Objetivo**

Implementar la lógica autoritativa de suscripción, cuota y claims, e integrarla en los casos de uso existentes de facturación y perfil fiscal.

**Precondiciones**

- Fase 1 completada.
- Esquema de Fase 0 aplicado.

**Entregables**

- Repositorios de suscripción, pagos, eventos y claims.
- UoW para pagos/suscripciones con `engine.begin()`.
- Servicio de entitlements: FREE elegible, ACTIVE, EXPIRED y pagos en REVIEW sin cambio de suscripción; resuelve límite FREE desde catálogo y pagado desde `user_subscriptions.contracted_invoices_limit`.
- Reserva de cuota por usuario/periodo con lock y transacción usando el límite snapshot para pagados.
- Claim gratuito validado al guardar fiscal info y al reservar primera factura.
- Integración en `InitiateBillingUseCase`, `SubmitReceiptUseCase`, `EnsureUserExistsUseCase` y casos de uso fiscales.
- Pruebas de integración de cuota, expiración, claims y concurrencia.

**Riesgos**

- Deadlocks por orden de locks.
- Mezclar cuota FREE y pagada.
- Crear claims para usuarios pagados.
- Bloquear operaciones que no debían bloquearse.
- Romper el flujo actual de facturación.

**Definition of Done / Checkpoint**

- FREE consume 3 facturas y rechaza la cuarta.
- Pagado consume su límite por periodo y no toca el trial.
- Vencido no factura y no vuelve a FREE.
- Un segundo FREE con el mismo RFC recibe `RFC_FREE_TRIAL_UNAVAILABLE`.
- Dos solicitudes concurrentes por la última unidad permiten solo una.
- Un usuario pagado puede usar un RFC sin crear claim.
- El claim persiste si el usuario pasa a pagado.
- Las pruebas existentes de facturación se actualizan y pasan.

### Fase 3 — API de planes y suscripción

**Objetivo**

Exponer el catálogo y el estado de suscripción con contratos estables para la UI.

**Precondiciones**

- Fases 0 a 2 completadas.

**Entregables**

- `GET /api/plans` público, sin Bearer, para la UI y la landing de precios.
- `GET /api/subscription`.
- DTOs, controllers, requests y rutas.
- Respuesta FREE con fechas nulas.
- Respuesta de pagado con `limits.invoices_per_period.limit` tomado de `user_subscriptions.contracted_invoices_limit`.
- Respuesta de expirado con `plan: null`, `status: EXPIRED`, `plan_code` y `limits: {}`.
- Errores de autenticación y suscripción.
- Pruebas de contrato.

**Riesgos**

- Diferencias entre la forma de respuesta y lo que espera la UI.
- Exponer `rfcs` o features por accidente en `GET /api/subscription`.
- Devolver 404 en lugar de una respuesta de expirado.
- Inconsistencia entre `GET /api/plans` y checkout.

**Definition of Done / Checkpoint**

- `GET /api/plans` devuelve los cinco planes en orden y con precios correctos.
- `GET /api/subscription` de FREE devuelve `current_period_start: null` y `current_period_end: null`.
- `GET /api/subscription` de pagado devuelve fechas y límites del periodo.
- `GET /api/subscription` de vencido devuelve la forma acordada.
- Ninguna respuesta contiene `rfcs`; solo el catálogo de planes contiene features comerciales.
- Las pruebas de contrato pasan.

### Fase 4 — Pagos, Stripe y webhooks

**Objetivo**

Implementar checkout, confirmación de pagos, activación de suscripción e idempotencia de webhooks.

**Precondiciones**

- Fases 0 a 3 completadas.
- Llaves de Stripe de test y secreto de webhook configurados.
- Stripe CLI disponible para pruebas locales.

**Entregables**

- `POST /api/payments/checkout`.
- Adaptador Stripe con `PaymentIntent.create_async`.
- Persistencia de pagos PENDING, FAILED, SUCCEEDED, CANCELED y REVIEW.
- Endpoint de webhook con validación de firma.
- Persistencia de `payment_events` antes de efectos.
- Activación de suscripción, snapshot del límite contratado y periodo.
- `first_paid_at` en la primera activación pagada.
- Manejo de `livemode`, eventos desconocidos y eventos fuera de orden.
- Bloqueo de nuevo checkout mientras exista un pago en `REVIEW`.
- `charge.refunded` y `charge.dispute.created` se registran como ignorados con 200, sin revocación automática.
- Pruebas con mocks y Stripe CLI/fixtures firmados.

**Riesgos**

- Doble activación por reintentos.
- Webhooks fuera de orden.
- Eventos de test afectando producción.
- `checkout_token` expuesto en logs.
- Fuga de referencias del proveedor entre pagos o usuarios.
- Pagos duplicados en el proveedor.
- Pago confirmado sin snapshot del límite copiado a la suscripción.

**Definition of Done / Checkpoint**

- Checkout crea o reutiliza un pago en el proveedor y devuelve `checkout_token` sin loguearlo.
- Un usuario con plan activo recibe rechazo.
- Un usuario con pago en `REVIEW` recibe rechazo de checkout con `PAYMENT_REVIEW_IN_PROGRESS`.
- Un webhook con firma inválida responde 400 y no persiste.
- Un webhook duplicado responde 200 sin doble activación.
- `payment_intent.succeeded` activa el plan, fija `first_paid_at` y copia `payments.contracted_invoices_limit` a la suscripción.
- `payment_intent.payment_failed` y `payment_intent.canceled` no activan.
- `livemode` distinto responde 200 con log.
- Un evento fuera de orden no retrocede un estado terminal.
- Un pago REVIEW no activa, no fija `first_paid_at` y bloquea nuevo checkout.
- `charge.refunded` y `charge.dispute.created` responden 200 como ignorados y no revocan acceso.
- Las pruebas de checkout y webhook pasan.

### Fase 5 — Limpieza y hardening

**Objetivo**

Cerrar deuda técnica, eliminar configuración obsoleta, reforzar observabilidad y dejar el despliegue/rollback listo.

**Precondiciones**

- Fases 0 a 4 completadas.
- Flujo funcional validado en entorno de test.

**Entregables**

- Retiro/deprecación de `billing_max_invoices_per_rfc`.
- Eliminación de código y campos obsoletos de cuota por RFC.
- Revisión de logs, errores y secretos.
- Pruebas end-to-end y de regresión.
- Runbook de despliegue, configuración de webhook y rollback.
- Documentación de operación para soporte (REVIEW y revocación manual fuera de la API).
- Validación final de contratos y migraciones.

**Riesgos**

- Dejar código muerto que confunda la operación.
- Configuración de producción incorrecta.
- Webhook mal registrado o sin secreto.
- Rollback incompleto.
- Casos de soporte no documentados.

**Definition of Done / Checkpoint**

- Suite completa de pruebas pasa.
- `alembic upgrade head` y `alembic downgrade` se validan en base limpia.
- No quedan referencias a `billing_max_invoices_per_rfc` ni a la cuota por RFC.
- No se loguean secretos ni `checkout_token`.
- El webhook de Stripe está documentado y probado con Stripe CLI.
- `REVIEW` bloquea checkout y `charge.refunded`/`charge.dispute.created` se ignoran sin revocación automática.
- El runbook de despliegue, rollback y revocación manual de soporte está aprobado.
- El flujo FREE → pago → ACTIVE → EXPIRED → renovación se prueba de extremo a extremo.

## 5. Estrategia de pruebas

### 5.1 Unitarias

- Límites de plan y `LimitValue`.
- Precios y moneda.
- Periodicidad y cálculo de fin de mes.
- Transiciones válidas e inválidas de suscripción y pago.
- Validación de catálogo.
- Reglas de elegibilidad y claims.
- Parseo y normalización de eventos Stripe.

### 5.2 Integración

- Migración Alembic up/down.
- Repositorios de suscripción, pagos, eventos y claims.
- UoW de pagos/suscripciones.
- Reserva de cuota FREE y pagada.
- Concurrencia con advisory locks/unique constraints.
- Activación de pago y copia del snapshot del límite en una transacción.
- Expiración y bloqueo de facturación.
- Integración con casos de uso existentes.

### 5.3 Stripe

- Mocks del gateway para checkout y errores.
- Fixtures de webhooks firmados.
- Stripe CLI para pruebas locales de extremo a extremo.
- Casos: éxito, fallo, cancelación, REVIEW, duplicado, fuera de orden, `livemode` incorrecto, firma inválida, reembolso/disputa ignorados.
- Verificar que no se llama a Stripe en tests unitarios.

### 5.4 Casos borde

- Usuario FREE en su tercera factura.
- Usuario FREE intentando cuarta factura.
- Usuario vencido intentando facturar.
- Usuario pagado intentando comprar otro plan.
- Dos FREE con el mismo RFC.
- FREE que cambia RFC antes/después de su primera factura.
- Pago confirmado dos veces.
- Pago succeeded después de canceled.
- Pago REVIEW sin activación y con checkout bloqueado.
- Webhook con `livemode` distinto.
- Fecha de compra 31 de enero, 29 de febrero, 31 de marzo.
- Reintento del mismo recibo.
- Fallo de Stripe ambiguo.

## 6. Configuración y variables de entorno

Agregar a `src/config/settings.py` y `.env.example`:

| Variable | Uso |
| --- | --- |
| `STRIPE_SECRET_KEY` | Llave secreta de Stripe. |
| `STRIPE_WEBHOOK_SECRET` | Secreto de firma del webhook. |
| `STRIPE_LIVEMODE` | `true`/`false` para validar el entorno del evento. |
| `STRIPE_API_VERSION` | Versión de API de Stripe si se fija explícitamente. |
| `BILLING_TIMEZONE` | `America/Mexico_City`. |
| `PAYMENT_CHECKOUT_TTL_SECONDS` | TTL para reutilizar pagos pendientes. |

Retirar o deprecar:

- `billing_max_invoices_per_rfc`.

No incluir secretos en logs, repositorio ni respuestas.

## 7. Migración, despliegue y rollback

### 7.1 Migración

1. Confirmar reset y respaldo del entorno.
2. Ejecutar la migración nueva sobre `f5a9c2e7d1b4`.
3. Verificar tablas, índices y constraints.
4. Ejecutar pruebas de integración de esquema.

### 7.2 Despliegue

1. Configurar variables de entorno de Stripe y timezone.
2. Desplegar la API con el catálogo validado al arranque.
3. Registrar el endpoint de webhook en Stripe.
4. Verificar firma con un evento de prueba.
5. Ejecutar smoke test de checkout y activación.
6. Habilitar checkout para usuarios.

### 7.3 Rollback

1. Deshabilitar checkout y webhook si hay incidente.
2. Revertir la migración con Alembic si es necesario.
3. Redeploy de la versión anterior.
4. Restaurar respaldo solo si se perdió información necesaria.
5. Documentar el incidente y los pagos afectados.

> El rollback de la migración elimina suscripciones, pagos, eventos y claims creados después del despliegue. Es aceptable en desarrollo por el reset acordado, pero en producción requeriría una estrategia de preservación.

## 8. Trazabilidad de decisiones y requisitos

| Decisión | Requisitos | Dónde se aplica |
| --- | --- | --- |
| DEC-001 | BR-028, NFR-012 | Fase 0, migración |
| DEC-002 | BR-001, BR-026, FR-005, FR-006, NFR-013 | Fase 1, catálogo |
| DEC-003 | BR-001 a BR-006, FR-005 | Fase 1, catálogo |
| DEC-004 | BR-007, FR-035 | Fases 1 y 3 |
| DEC-005 | BR-002, BR-010, FR-005, FR-012 | Fases 1 y 3 |
| DEC-006 | BR-016, BR-017, FR-012, NFR-008 | Fase 1, period calculator |
| DEC-007 | BR-010, BR-011, FR-018, FR-021, NFR-002 | Fases 0 y 2 |
| DEC-008 | BR-012, BR-013, FR-001, FR-013 | Fases 0 y 4 |
| DEC-009 | BR-013, BR-014, FR-004, FR-014 | Fases 2 y 3 |
| DEC-010 | BR-015, FR-015, FR-016 | Fases 2 y 4 |
| DEC-011 | BR-008, BR-009, FR-027 | Fases 1 y 2 |
| DEC-012 | BR-021, FR-023, FR-024, FR-025 | Fases 0 y 2 |
| DEC-013 | BR-021, BR-022, FR-023, FR-026 | Fases 0 y 2 |
| DEC-014 | BR-023, BR-024, FR-027 | Fase 2 |
| DEC-015 | BR-025, FR-028 | Fase 2 |
| DEC-016 | BR-009, FR-027, FR-028 | Fase 2 |
| DEC-017 | FR-017, FR-025, NFR-003 | Fases 2 y 4 |
| DEC-018 | BR-018, FR-007, FR-012, NFR-007 | Fases 0 y 4 |
| DEC-019 | FR-037, FR-038, FR-047, NFR-002 | Fases 0 y 4 |
| DEC-020 | BR-013, FR-042, NFR-006 | Fase 4 |
| DEC-021 | BR-019, BR-020, FR-045, FR-046, FR-048 | Fases 4 y 5 |
| DEC-022 | FR-007, FR-008, FR-009, FR-010 | Fase 4 |
| DEC-023 | BR-013, BR-029, FR-031, FR-032, FR-033, FR-034 | Fase 3 |
| DEC-024 | BR-030, FR-006, FR-029, FR-004 | Fases 2 y 3 |
| DEC-025 | BR-007, FR-035 | Fases 1 y 3 |
| DEC-026 | BR-026, FR-006, NFR-013 | Fase 1 |
| DEC-027 | BR-027, FR-014 | Fases 2 y 3 |
| DEC-028 | FR-039 a FR-044 | Fase 4 |
| DEC-029 | FR-017, FR-019, FR-023, FR-037, NFR-002, NFR-003 | Fases 0, 2 y 4 |
| DEC-030 | NFR-001, NFR-006, NFR-009 | Fases 4 y 5 |
| DEC-031 | NFR-010, NFR-014 | Todas las fases |
| DEC-032 | BR-028, NFR-012 | Fases 0 y 5 |
| DEC-033 | BR-020, FR-046, FR-048 | Fases 4 y 5 |
| DEC-034 | BR-031, FR-049 | Fases 0, 1, 2, 3 y 4 |

## 9. Matriz de cobertura de requisitos

| Grupo | Requisitos | Fases | Evidencia principal |
| --- | --- | --- | --- |
| Elegibilidad y trial | FR-001, FR-002, FR-003, FR-004, FR-013 | Fases 1, 2 y 3 | Entitlements, cuota FREE, `first_paid_at`, errores de vencido. |
| Catálogo y compra | FR-005, FR-006, FR-007, FR-008, FR-009, FR-010 | Fases 1 y 4 | Catálogo, checkout, reutilización y manejo de errores de Stripe. |
| Activación y ciclo de vida | FR-011, FR-012, FR-014, FR-015, FR-016, FR-049 | Fases 1, 2, 3 y 4 | PeriodCalculator, snapshot del límite, activación, expiración y bloqueo de upgrades. |
| Cuota | FR-017, FR-018, FR-019, FR-020, FR-021, FR-022, FR-049 | Fases 0 y 2 | Esquema, snapshot, repositorio, UoW y reserva atómica. |
| Claims de RFC | FR-023, FR-024, FR-025, FR-026, FR-027, FR-028, FR-029 | Fases 0 y 2 | `free_rfc_claims`, validaciones fiscales y error 409. |
| Consulta de planes y suscripción | FR-030, FR-031, FR-032, FR-033, FR-034, FR-035, FR-049 | Fase 3 | Endpoints, DTOs, snapshot y pruebas de contrato. |
| Webhooks y pagos | FR-036, FR-037, FR-038, FR-039, FR-040, FR-041, FR-042, FR-043, FR-044, FR-045, FR-046, FR-047, FR-048 | Fases 0, 4 y 5 | Firma, `payment_events`, idempotencia, activación, REVIEW y soporte. |
| Reglas de negocio | BR-001, BR-002, BR-003, BR-004, BR-005, BR-006, BR-007, BR-008, BR-009, BR-010, BR-011, BR-012, BR-013, BR-014, BR-015, BR-016, BR-017, BR-018, BR-019, BR-020, BR-021, BR-022, BR-023, BR-024, BR-025, BR-026, BR-027, BR-028, BR-029, BR-030, BR-031 | Fases 0 a 5 | Catálogo, snapshot, suscripción, cuota, claims, webhooks y reset. |
| No funcionales | NFR-001, NFR-002, NFR-003, NFR-004, NFR-005, NFR-006, NFR-007, NFR-008, NFR-009, NFR-010, NFR-011, NFR-012, NFR-013, NFR-014, NFR-015 | Fases 0 a 5 | Seguridad, idempotencia, transacciones, pruebas y migración. |
