# Tareas: Pagos y suscripciones con Stripe

- **Feature**: `001-stripe-payments`
- **Especificación**: [spec.md](./spec.md)
- **Decisiones**: [decisions.md](./decisions.md)
- **Plan**: [plan.md](./plan.md)
- **Modelo de datos**: [data-model.md](./data-model.md)
- **Contratos**: [API](./contracts/api-endpoints.md) · [Webhooks](./contracts/stripe-webhooks.md)

## Mapa de trazabilidad por historia

| Historia | Fases | Requisitos FR / BR | Decisiones DEC |
| --- | --- | --- | --- |
| US1 — Trial gratuito y límite vitalicio | Fase 0, Fase 2, Fase 3 | FR-001, FR-002, FR-003, FR-004, FR-013, FR-017, FR-018, FR-021, FR-022; BR-002, BR-010, BR-011, BR-012, BR-013, BR-014, BR-028, BR-030 | DEC-001, DEC-007, DEC-008, DEC-009, DEC-017, DEC-024, DEC-032 |
| US2 — Compra de plan pagado | Fase 1, Fase 4 | FR-005, FR-006, FR-007, FR-008, FR-009, FR-010, FR-011, FR-012, FR-015, FR-016, FR-049; BR-001 a BR-007, BR-015, BR-018, BR-031 | DEC-002, DEC-003, DEC-005, DEC-010, DEC-018, DEC-022, DEC-026, DEC-034 |
| US3 — Ciclo de vida y expiración | Fase 1, Fase 2, Fase 3, Fase 4 | FR-004, FR-011, FR-012, FR-014, FR-015, FR-016, FR-022, FR-049; BR-013, BR-014, BR-015, BR-016, BR-017, BR-031 | DEC-006, DEC-008, DEC-009, DEC-010, DEC-023, DEC-027, DEC-034 |
| US4 — Cuota atómica y correcta | Fase 0, Fase 2 | FR-017, FR-018, FR-019, FR-020, FR-021, FR-022, FR-049; BR-010, BR-011, BR-031 | DEC-007, DEC-017, DEC-029, DEC-034 |
| US5 — Anti-abuso de RFC gratuito | Fase 0, Fase 2 | FR-023, FR-024, FR-025, FR-026, FR-027, FR-028, FR-029; BR-008, BR-009, BR-021 a BR-025, BR-030 | DEC-011 a DEC-016, DEC-024, DEC-029 |
| US6 — Visibilidad de planes y suscripción | Fase 3 | FR-030, FR-031, FR-032, FR-033, FR-034, FR-035, FR-049; BR-007, BR-010, BR-011, BR-013, BR-029, BR-031 | DEC-023, DEC-025, DEC-027, DEC-034 |
| US7 — Confirmación segura de pagos | Fase 0, Fase 4, Fase 5 | FR-036 a FR-049; BR-012, BR-013, BR-018, BR-019, BR-020, BR-031 | DEC-019, DEC-020, DEC-021, DEC-028, DEC-030, DEC-031, DEC-033, DEC-034 |

## Fase 0 — Reset y esquema

- [x] T001 [US1] Crear `alembic/versions/8a1f3c7d9e20_stripe_payments_and_subscriptions.py` con `user_subscriptions`, `payments`, `payment_events`, `free_rfc_claims`, la nueva `invoice_quota_usages`, `fiscal_info.rfc_hash` y los snapshots `payments.contracted_invoices_limit` y `user_subscriptions.contracted_invoices_limit`; incluir índices, constraints y borrado controlado de datos previos. — _Refs: BR-028, BR-031, FR-017, FR-023, FR-026, FR-049, NFR-012, DEC-001, DEC-007, DEC-008, DEC-012, DEC-013, DEC-019, DEC-029, DEC-032, DEC-034_
- [x] T002 [P] [US2] Agregar `stripe==17.2.0` a `requirements.txt`. — _Refs: NFR-007, DEC-018_
- [x] T003 [P] [US7] Agregar a `src/config/settings.py` las variables `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_LIVEMODE`, `STRIPE_API_VERSION`, `BILLING_TIMEZONE` y `PAYMENT_CHECKOUT_TTL_SECONDS`; retirar o deprecar `billing_max_invoices_per_rfc`. — _Refs: NFR-006, NFR-008, DEC-018, DEC-020, DEC-030_
- [x] T004 [P] [US1] Crear `scripts/reset_stripe_payments_data.py` para borrar usuarios, recibos, perfiles fiscales y datos de suscripción en el orden correcto, sin backfill. — _Refs: BR-028, NFR-012, DEC-001, DEC-032_
- [x] T005 [P] [US7] Actualizar `.env.example` con las variables de Stripe, timezone y TTL, sin secretos reales. — _Refs: NFR-006, DEC-030_
- [ ] T006 [US4] Verificar que la migración use `period_start IS NOT DISTINCT FROM` en la lógica de cuota, que los índices soporten `user_id`, `period_start` y `status`, y que los constraints de `contracted_invoices_limit` funcionen. — _Refs: BR-010, BR-011, BR-031, FR-018, FR-021, FR-049, DEC-007, DEC-029, DEC-034_

**Checkpoint de validación Fase 0**

- `alembic upgrade head` funciona en base limpia.
- `alembic downgrade -1` restaura el esquema anterior.
- Las tablas, índices y constraints existen y son coherentes con [data-model.md](./data-model.md).
- `payments.contracted_invoices_limit` y `user_subscriptions.contracted_invoices_limit` existen con sus constraints.
- El reset deja `users`, `receipts`, `fiscal_info` y `regimenes` vacíos sin errores de FK.
- `stripe` se importa con la versión fijada.

## Fase 1 — Dominio y catálogo

- [x] T007 [US2] Crear `src/domain/enums/plan_code.py` y `src/domain/enums/plan_periodicity.py` con los cinco planes y las periodicidades `LIFETIME` y `MONTHLY`. — _Refs: BR-001, BR-002, FR-005, DEC-003, DEC-005_
- [x] T008 [P] [US2] Crear `src/domain/value_objects/limit_value.py` y `src/domain/value_objects/price.py` con validaciones de límite, monto positivo y moneda MXN. — _Refs: BR-002 a BR-006, DEC-003_
- [x] T009 [US2] Crear `src/domain/value_objects/plan.py` y `src/domain/value_objects/plan_offer.py`; el plan no contiene `rfcs` ni permisos por feature, e incluye `is_paid` y `is_purchasable`. — _Refs: BR-007, FR-035, DEC-004, DEC-025_
- [x] T010 [P] [US1] Crear `src/domain/enums/subscription_status.py` y `src/domain/enums/payment_status.py` con los estados acordados; `StripePaymentEventType` como schema Pydantic en `src/infrastructure/schemas/stripe_schemas/`. — _Refs: BR-012, BR-013, BR-019, FR-045, DEC-008, DEC-028_
- [x] T011 [US3] Crear `src/domain/entities/user_subscription.py`, `src/domain/entities/payment.py`, `src/domain/entities/payment_event.py` y `src/domain/entities/free_rfc_claim.py` con validaciones de estado, fechas y snapshot `contracted_invoices_limit`; enums `PaymentProvider`, `PaymentEnvironment`, `PaymentEventKind` y `PaymentEventOutcome` para mantener el dominio agnóstico al proveedor. — _Refs: BR-012, BR-016, BR-019, BR-021, BR-031, FR-013, FR-023, FR-049, DEC-008, DEC-012, DEC-013, DEC-034_
- [x] T012 [US3] Implementar `src/domain/services/period_calculator.py` con aniversario exacto, `America/Mexico_City` y clamp de fin de mes. — _Refs: BR-016, BR-017, FR-012, NFR-008, DEC-006_
- [x] T013 [US2] Implementar `src/domain/services/catalog_invariants.py` para validar códigos únicos, planes completos, precios y default FREE. — _Refs: BR-001, BR-026, FR-006, NFR-013, DEC-002, DEC-026_
- [x] T014 [US2] Crear `src/infrastructure/catalog/plan_catalog_data.py` con los planes, precios y límites acordados. — _Refs: BR-001 a BR-006, FR-005, DEC-003, DEC-005_
- [x] T015 [US2] Crear `src/infrastructure/adapters/catalog/hardcoded_plan_catalog_adapter.py` que valide el catálogo al construirse. — _Refs: BR-026, FR-005, FR-006, NFR-013, DEC-002, DEC-026_
- [x] T016 [US2] Crear `src/domain/ports/plan_catalog_port.py`, `payment_gateway_port.py` y `payment_webhook_handler_port.py` con las operaciones de catálogo y pagos agnósticas al proveedor. — _Refs: FR-005, FR-012, FR-036, DEC-002, DEC-006_
- [x] T017 [P] [US2] Crear pruebas unitarias en `test/domain/test_plan_catalog.py`, `test/domain/test_limit_value.py` y `test/domain/test_price.py`. — _Refs: BR-001 a BR-007, FR-005, NFR-010, DEC-003, DEC-004, DEC-026_
- [x] T018 [P] [US3] Crear pruebas unitarias en `test/domain/test_period_calculator.py` para 31 de enero, 29 de febrero y meses de 30 días. — _Refs: BR-016, BR-017, FR-012, NFR-010, DEC-006_

**Checkpoint de validación Fase 1**

- Las pruebas unitarias de dominio y catálogo pasan.
- Un catálogo incompleto o con precios inválidos falla al construirse.
- FREE no tiene precio; los pagados sí.
- El cálculo de periodo cubre los casos borde de fin de mes.
- `Plan` no contiene features ni `rfcs`; los textos comerciales pertenecen a `PlanOffer`.
- El dominio no referencia tipos ni campos exclusivos de Stripe; el mapeo de eventos de Stripe vive en infraestructura.

## Fase 2 — Suscripciones, cuota y RFC

- [x] T019 [US1] Crear `src/domain/ports/repositories/user_subscription_repository_port.py` y `src/infrastructure/repositories/user_subscription_repository.py` con lectura/escritura de estado, periodo, `contracted_invoices_limit` y `first_paid_at`. — _Refs: BR-012, BR-013, BR-031, FR-013, FR-049, DEC-008, DEC-017, DEC-034_
- [x] T020 [US4] Reescribir `src/infrastructure/repositories/invoice_quota_repository.py` para cuota por `user_id` y `period_start`, con lock, `period_start IS NOT DISTINCT FROM` e idempotencia por `receipt_id`. — _Refs: BR-010, BR-011, FR-017, FR-018, FR-019, FR-020, FR-021, NFR-002, NFR-003, DEC-007, DEC-029_
- [x] T021 [US5] Crear `src/domain/ports/repositories/free_rfc_claim_repository_port.py` y `src/infrastructure/repositories/free_rfc_claim_repository.py` con unicidad por `rfc_hash` y persistencia sin cascada. — _Refs: BR-021, BR-022, FR-023, FR-026, DEC-012, DEC-013, DEC-029_
- [x] T022 [US1] Crear `src/domain/ports/unit_of_work_port.py` y `src/infrastructure/database/sql/sql_unit_of_work.py` usando `manager.engine.begin()` y repositorios connection-scoped. — _Refs: FR-017, FR-025, NFR-003, DEC-017_
- [x] T023 [US1] Implementar `src/domain/services/entitlement_policy.py` para resolver FREE elegible, pagado activo y vencido no elegible. — _Refs: BR-012, BR-013, BR-014, BR-027, FR-001, FR-004, FR-014, DEC-008, DEC-009, DEC-027_
- [x] T024 [US4] Implementar `src/application/use_cases/reserve_invoice_quota_use_case.py` con límites por plan, separación FREE/pagado usando límite del catálogo para FREE y `user_subscriptions.contracted_invoices_limit` para pagados, y rechazo al exceder. — _Refs: BR-002 a BR-006, BR-010, BR-011, BR-031, FR-002, FR-003, FR-017, FR-018, FR-021, FR-022, FR-049, DEC-007, DEC-034_
- [x] T025 [US5] Implementar `src/application/use_cases/claim_free_rfc_use_case.py` para validar y crear el claim en la misma transacción de la primera factura gratuita. — _Refs: BR-021, BR-022, BR-023, BR-024, FR-023, FR-025, FR-026, FR-027, DEC-012, DEC-013, DEC-014_
- [x] T026 [US1] Actualizar `src/application/use_cases/ensure_user_exists_use_case.py` para crear la suscripción FREE de forma idempotente. — _Refs: BR-010, FR-001, DEC-007, DEC-008_
- [x] T027 [US4] Actualizar `src/application/use_cases/initiate_billing_use_case.py` para resolver entitlement, validar suscripción vencida y reservar cuota por usuario/periodo. — _Refs: BR-010, BR-011, BR-013, BR-014, FR-004, FR-017, FR-018, FR-021, FR-022, DEC-007, DEC-009, DEC-017_
- [x] T028 [US4] Actualizar `src/application/use_cases/submit_receipt_use_case.py` para aplicar el pre-check de suscripción, cuota y RFC antes de subir. — _Refs: BR-014, FR-004, FR-025, DEC-009_
- [x] T029 [US5] Actualizar `src/application/use_cases/persist_fiscal_info_use_case.py`, `src/application/use_cases/create_fiscal_info_use_case.py` y `src/application/use_cases/create_fiscal_info_from_csf_use_case.py` para guardar `rfc_hash` y validar el claim. — _Refs: BR-008, BR-009, BR-021, BR-025, FR-024, FR-028, DEC-011, DEC-015, DEC-016_
- [x] T030 [US1] Agregar `ForbiddenError` y errores de suscripción/RFC/pago en `src/shared/errors/base_exception.py` y `src/domain/errors/subscription_error.py`, `src/domain/errors/payment_error.py`, `src/domain/errors/plan_error.py`, `src/domain/errors/free_rfc_claim_error.py`. — _Refs: BR-030, FR-029, DEC-024_
- [x] T031 [P] [US1] Crear pruebas de integración en `test/application/use_cases/test_subscription_lifecycle.py` para FREE, pagado y vencido, incluyendo conservación del snapshot de límite. — _Refs: BR-010, BR-012, BR-013, BR-014, BR-031, FR-001, FR-002, FR-004, FR-013, FR-014, FR-049, NFR-010, DEC-008, DEC-009, DEC-034_
- [x] T032 [P] [US4] Crear pruebas de concurrencia en `test/infrastructure/test_invoice_quota_concurrency.py` para la última unidad y reintentos del mismo recibo. — _Refs: FR-017, FR-019, FR-020, FR-022, NFR-002, NFR-003, DEC-029_
- [x] T033 [P] [US5] Crear pruebas de claims en `test/application/use_cases/test_free_rfc_claims.py` para RFC duplicado, persistencia y cambio antes/después de la primera factura. — _Refs: BR-021 a BR-025, FR-023, FR-024, FR-025, FR-026, FR-027, FR-028, FR-029, NFR-010, DEC-012, DEC-013, DEC-014, DEC-015_
- [x] T034 [P] [US3] Crear pruebas de expiración y renovación en `test/application/use_cases/test_subscription_expiry.py`, incluyendo el bloqueo de facturación y la apertura de un nuevo periodo. — _Refs: BR-013, BR-016, BR-027, FR-004, FR-014, NFR-010, DEC-006, DEC-009, DEC-027_

**Checkpoint de validación Fase 2**

- FREE consume exactamente 3 facturas y rechaza la cuarta.
- Pagado consume su límite por periodo sin tocar el trial y usando el snapshot de la suscripción.
- Vencido no factura y no vuelve a FREE.
- Un segundo FREE con el mismo RFC recibe `RFC_FREE_TRIAL_UNAVAILABLE`.
- Dos solicitudes concurrentes por la última unidad permiten solo una.
- Un pagado puede usar un RFC sin crear claim.
- El claim persiste al pasar a pagado.
- Las pruebas existentes de facturación se actualizan y pasan.

## Fase 3 — API de planes y suscripción

- [x] T035 [US6] Crear `src/application/dtos/plan_dto.py` y `src/application/dtos/subscription_dto.py`; el DTO de planes incluye textos comerciales y suscripción omite `rfcs` y features. — _Refs: BR-007, BR-029, FR-030, FR-031, FR-034, FR-035, DEC-023, DEC-025, DEC-035_
- [x] T036 [US6] Implementar `src/application/use_cases/list_plans_use_case.py` usando el catálogo y el orden de planes. — _Refs: FR-005, FR-030, DEC-002, DEC-003_
- [x] T037 [US6] Implementar `src/application/use_cases/get_subscription_use_case.py` para FREE con fechas nulas, pagado activo usando `user_subscriptions.contracted_invoices_limit`, y vencido con `plan: null`, `status: EXPIRED`, `plan_code` y `limits: {}`. — _Refs: BR-010, BR-011, BR-013, BR-027, BR-029, BR-031, FR-031, FR-032, FR-033, FR-034, FR-049, DEC-023, DEC-027, DEC-034_
- [x] T038 [US6] Crear `api/http/controllers/list_plans_controller.py` y `api/http/controllers/get_subscription_controller.py` con el envelope `status/data`. — _Refs: FR-030, FR-031, DEC-023_
- [x] T039 [US6] Registrar `GET /api/plans` como público y `GET /api/subscription` con auth Clerk en `api/routes/http_api_routes.py`. — _Refs: FR-030, FR-031, DEC-023, DEC-024_
- [x] T040 [P] [US6] Crear pruebas de contrato en `test/api/test_plans_api.py` (incluyendo acceso público) y `test/api/test_subscription_api.py` para FREE, pagado y vencido. — _Refs: FR-030, FR-031, FR-032, FR-033, FR-034, FR-035, NFR-010, DEC-023, DEC-025_
- [x] T041 [US6] Mapear errores de catálogo y suscripción a `PLAN_CATALOG_ERROR`, `SUBSCRIPTION_READ_ERROR` y `PLAN_NOT_FOUND_IN_CATALOG` en los controladores/rutas. — _Refs: BR-030, FR-006, DEC-024_

**Checkpoint de validación Fase 3**

- `GET /api/plans` devuelve los cinco planes en orden, con descripción y features comerciales.
- `GET /api/subscription` de FREE devuelve fechas nulas y límite 3.
- `GET /api/subscription` de pagado devuelve fechas y límites del periodo tomados del snapshot.
- `GET /api/subscription` de vencido devuelve la forma acordada y `limits: {}`.
- Ninguna respuesta contiene `rfcs`.
- Las pruebas de contrato pasan.

## Fase 4 — Pagos, Stripe y webhooks

- [ ] T042 [US2] Crear `src/domain/ports/repositories/payment_repository_port.py` y `src/infrastructure/repositories/payment_repository.py` con estados, `contracted_invoices_limit`, búsqueda por PaymentIntent, metadata y bloqueo por usuario. — _Refs: BR-018, BR-031, FR-007, FR-009, FR-010, FR-049, DEC-018, DEC-022, DEC-034_
- [ ] T043 [US7] Crear `src/domain/ports/repositories/payment_event_repository_port.py` y `src/infrastructure/repositories/payment_event_repository.py` con `provider_event_id` único y persistencia antes de efectos. — _Refs: FR-037, FR-038, FR-047, NFR-002, DEC-019, DEC-029_
- [ ] T044 [US2] Implementar `src/infrastructure/adapters/stripe/stripe_gateway.py` y `stripe_webhook_handler.py` contra `PaymentGatewayPort` y `PaymentWebhookHandlerPort` usando `StripeWebhookMapper`, `PaymentIntent.create_async` y validación de firma. — _Refs: BR-018, FR-007, FR-036, NFR-001, NFR-007, DEC-018, DEC-030_
- [ ] T045 [US2] Implementar `src/application/use_cases/create_checkout_use_case.py` con reutilización de PENDING, errores definitivos/ambiguos, fallback por metadata, bloqueo por suscripción activa y captura de `offer.invoices_limit` al crear el pago. — _Refs: BR-015, BR-031, FR-006, FR-007, FR-008, FR-009, FR-010, FR-015, FR-016, FR-049, DEC-010, DEC-022, DEC-034_
- [ ] T046 [US2] Crear `api/http/requests/create_checkout_request.py` y `api/http/controllers/create_checkout_controller.py` para validar `plan_code` y devolver `payment_id`, `provider_payment_id` y `checkout_token`. — _Refs: FR-006, FR-008, DEC-022, DEC-024_
- [ ] T047 [US2] Registrar `POST /api/payments/checkout` en `api/routes/http_api_routes.py` con auth Clerk. — _Refs: FR-007, FR-008, DEC-022_
- [ ] T048 [US7] Integrar los DTOs `src/application/dtos/payment_webhook_event_dto.py`, `src/application/dtos/provider_payment_request_dto.py`, `src/application/dtos/provider_payment_session_dto.py`, `src/application/dtos/payment_checkout_dto.py` y los mappers `PaymentWebhookMapper`, `PaymentCheckoutMapper` y `StripeWebhookMapper` con el adaptador Stripe para eventos manejados y desconocidos. — _Refs: FR-036, FR-039, FR-040, FR-041, FR-043, DEC-028_
- [ ] T049 [US7] Implementar `src/application/use_cases/handle_stripe_webhook_use_case.py` con persistencia del evento, activación, fallo, cancelación, desconocidos y validación del entorno normalizado. — _Refs: BR-013, BR-018, BR-019, FR-036 a FR-045, NFR-001, NFR-002, NFR-014, DEC-019, DEC-020, DEC-028_
- [ ] T050 [US7] Crear `api/http/controllers/stripe_webhook_controller.py` y registrar `POST /webhooks/stripe` en `api/routes/webhooks_api_routes.py` leyendo el body crudo. — _Refs: FR-036, FR-037, DEC-019, DEC-030_
- [ ] T051 [US7] Implementar la activación transaccional en `src/application/use_cases/handle_stripe_webhook_use_case.py` y `src/infrastructure/database/sql/sql_unit_of_work.py`: pago `SUCCEEDED`, `first_paid_at`, fechas de periodo y copia de `payment.contracted_invoices_limit` a la suscripción. — _Refs: BR-012, BR-018, BR-031, FR-011, FR-012, FR-013, FR-039, FR-049, NFR-003, DEC-008, DEC-017, DEC-019, DEC-034_
- [ ] T052 [US7] Implementar la validación del entorno del evento contra la configuración (`PaymentEnvironment`; en Stripe, `livemode` del evento y `STRIPE_LIVEMODE` convertidos a `LIVE`/`TEST`) en el caso de uso del webhook, respondiendo 200 y registrando el incidente. — _Refs: BR-013, FR-042, NFR-006, DEC-020, DEC-030_
- [ ] T053 [US7] Implementar idempotencia, eventos duplicados y protección contra eventos fuera de orden usando `(provider, provider_event_id)`, `occurred_at` y `last_event_at`. — _Refs: FR-037, FR-038, FR-044, NFR-002, NFR-014, DEC-019, DEC-028, DEC-029_
- [ ] T054 [P] [US2] Crear pruebas de checkout en `test/api/test_checkout_api.py` y `test/application/use_cases/test_create_checkout_use_case.py` con mocks de Stripe. — _Refs: FR-006, FR-007, FR-008, FR-009, FR-010, FR-015, NFR-010, DEC-022_
- [ ] T055 [P] [US7] Crear pruebas de webhook en `test/api/test_stripe_webhook_api.py` con fixtures firmados para éxito, fallo, cancelación, duplicado, fuera de orden, `livemode`, firma inválida y `charge.refunded`/`charge.dispute.created` ignorados. — _Refs: FR-036 a FR-044, FR-046, NFR-001, NFR-002, NFR-014, DEC-019, DEC-020, DEC-028, DEC-033_
- [ ] T056 [P] [US7] Documentar y preparar la prueba local con Stripe CLI en `specs/001-stripe-payments/contracts/stripe-webhooks.md` y un fixture reutilizable en `test/fixtures/stripe_events/`. — _Refs: NFR-010, DEC-031_
- [ ] T057 [US7] Implementar el flujo `REVIEW`: sin activación, sin `first_paid_at`, con bloqueo de nuevo checkout por `PAYMENT_REVIEW_IN_PROGRESS`; registrar `charge.refunded`/`charge.dispute.created` como ignorados y dejar la revocación manual de soporte fuera de la API. — _Refs: BR-019, BR-020, FR-045, FR-046, FR-048, DEC-021, DEC-024, DEC-033_

**Checkpoint de validación Fase 4**

- Checkout crea o reutiliza un pago en el proveedor y devuelve `checkout_token` sin loguearlo.
- Un usuario con plan activo recibe `ACTIVE_SUBSCRIPTION_EXISTS`.
- Un webhook con firma inválida responde 400 y no persiste.
- Un webhook duplicado responde 200 sin doble activación.
- `payment_intent.succeeded` activa el plan, fija `first_paid_at` y copia `payments.contracted_invoices_limit` a la suscripción.
- `payment_intent.payment_failed` y `payment_intent.canceled` no activan.
- `livemode` incorrecto responde 200 con log.
- Un evento fuera de orden no retrocede un estado terminal.
- Un pago REVIEW no activa, no fija `first_paid_at` y bloquea nuevo checkout.
- Las pruebas de checkout y webhook pasan.

## Fase 5 — Limpieza y hardening

- [ ] T058 [US1] Retirar `billing_max_invoices_per_rfc` de `src/config/settings.py`, `.env.example` y cualquier uso restante en `src/`. — _Refs: BR-010, BR-011, NFR-012, DEC-007_
- [ ] T059 [US1] Eliminar código obsoleto de cuota por RFC en `src/infrastructure/repositories/invoice_quota_repository.py`, `src/application/use_cases/initiate_billing_use_case.py` y `src/application/use_cases/submit_receipt_use_case.py`. — _Refs: BR-010, BR-011, FR-018, FR-021, DEC-007_
- [ ] T060 [US7] Revisar logs y observabilidad en `src/application/use_cases/handle_stripe_webhook_use_case.py`, `src/application/use_cases/create_checkout_use_case.py` y `src/infrastructure/adapters/stripe/` para incluir IDs y resultados sin secretos. — _Refs: NFR-006, NFR-009, FR-047, DEC-030_
- [ ] T061 [US7] Revisar seguridad de `src/config/settings.py`, `src/infrastructure/adapters/stripe/` y `api/routes/webhooks_api_routes.py`: firma, secretos, validación de entorno, body crudo y ausencia de `checkout_token` en logs. — _Refs: NFR-001, NFR-006, DEC-020, DEC-030_
- [ ] T062 [P] [US1] Ejecutar y corregir la suite completa de pruebas: `test/domain/`, `test/application/use_cases/`, `test/infrastructure/` y `test/api/`. — _Refs: NFR-010, NFR-011, NFR-014, DEC-031_
- [ ] T063 [P] [US1] Validar `alembic upgrade head` y `alembic downgrade -1` en una base limpia y documentar el procedimiento en `specs/001-stripe-payments/plan.md`. — _Refs: BR-028, NFR-012, DEC-032_
- [ ] T064 [P] [US7] Crear el runbook de soporte para `REVIEW`, bloqueo de checkout y revocación manual fuera de la API; no modelar resolución de soporte ni reembolsos en el sistema. — _Refs: BR-019, BR-020, FR-045, FR-046, FR-048, DEC-021, DEC-033_
- [ ] T065 [P] [US1] Actualizar la documentación de configuración y despliegue en `specs/001-stripe-payments/plan.md` y `specs/001-stripe-payments/contracts/api-endpoints.md`. — _Refs: NFR-006, NFR-012, DEC-030, DEC-032_

**Checkpoint de validación Fase 5**

- La suite completa de pruebas pasa.
- `alembic upgrade head` y `alembic downgrade` se validan en base limpia.
- No quedan referencias a `billing_max_invoices_per_rfc` ni a la cuota por RFC.
- No se loguean secretos ni `checkout_token`.
- El webhook de Stripe está documentado y probado con Stripe CLI.
- El runbook de soporte y el de despliegue/rollback están aprobados.
- El flujo FREE → pago → ACTIVE → EXPIRED → renovación se prueba de extremo a extremo.

## Ajuste transversal — Snapshot del límite contratado

> Detalle: [plan-contracted-invoices-limit.md](./plan-contracted-invoices-limit.md)

- [x] T066 [US2/US4] Agregar `payments.contracted_invoices_limit` y `user_subscriptions.contracted_invoices_limit` a `alembic/versions/8a1f3c7d9e20_stripe_payments_and_subscriptions.py`, con constraints y docstring actualizado. — _Refs: BR-031, FR-049, DEC-034_
- [x] T067 [US2/US4] Agregar `contracted_invoices_limit` a `Payment` y `UserSubscription`, validaciones, `activate_paid` y pruebas de dominio/mapper. — _Refs: BR-031, FR-049, NFR-010, DEC-034_
- [x] T068 [P] Actualizar `spec.md`, `decisions.md`, `data-model.md`, `plan.md`, `contracts/api-endpoints.md`, `tasks.md` y `docs/database-schema.md`; reemplazar “crear cuota del periodo” por el snapshot del límite. — _Refs: BR-031, FR-049, DEC-034_
- [ ] T069 [US2/US4] Integrar `contracted_invoices_limit` en repositorios, checkout, webhook, entitlements, reserva de cuota y `GET /api/subscription`. — _Refs: BR-031, FR-049, NFR-003, DEC-017, DEC-034_
- [ ] T070 [P] Probar que un cambio de catálogo entre checkout y webhook no altera el límite contratado y que FREE sigue usando el catálogo. — _Refs: BR-031, FR-049, NFR-010, DEC-034_

## Cobertura de requisitos por tarea

| Requisito | Tareas |
| --- | --- |
| FR-001 | T023, T026, T031 |
| FR-002 | T024, T027, T031 |
| FR-003 | T024 |
| FR-004 | T023, T027, T028, T031, T034 |
| FR-005 | T007, T014, T015, T016, T017, T036 |
| FR-006 | T013, T015, T045, T046, T054 |
| FR-007 | T042, T044, T045, T047, T054 |
| FR-008 | T045, T046, T047, T054 |
| FR-009 | T042, T045, T054 |
| FR-010 | T042, T045, T054 |
| FR-011 | T049, T051, T055 |
| FR-012 | T012, T018, T051, T055 |
| FR-013 | T011, T019, T031, T051 |
| FR-014 | T023, T031, T034, T037 |
| FR-015 | T045, T054 |
| FR-016 | T045, T054 |
| FR-017 | T001, T020, T022, T024, T032 |
| FR-018 | T006, T020, T024, T027, T032 |
| FR-019 | T020, T032 |
| FR-020 | T020, T032 |
| FR-021 | T006, T020, T024, T027 |
| FR-022 | T024, T027, T032 |
| FR-023 | T001, T021, T025, T033 |
| FR-024 | T029, T033 |
| FR-025 | T022, T025, T028, T033 |
| FR-026 | T021, T025, T033 |
| FR-027 | T025, T029, T033 |
| FR-028 | T029, T033 |
| FR-029 | T030, T033 |
| FR-030 | T035, T036, T038, T039, T040 |
| FR-031 | T035, T037, T038, T039, T040 |
| FR-032 | T037, T040 |
| FR-033 | T037, T040 |
| FR-034 | T035, T037, T040 |
| FR-035 | T009, T035, T040 |
| FR-036 | T044, T048, T049, T050, T055 |
| FR-037 | T043, T049, T050, T053, T055 |
| FR-038 | T043, T049, T053, T055 |
| FR-039 | T048, T049, T051, T055 |
| FR-040 | T048, T049, T055 |
| FR-041 | T048, T049, T055 |
| FR-042 | T052, T055 |
| FR-043 | T048, T049, T055 |
| FR-044 | T053, T055 |
| FR-045 | T049, T057 |
| FR-046 | T055, T057, T064 |
| FR-047 | T043, T049, T060 |
| FR-048 | T057, T064 |
| FR-049 | T001, T011, T019, T024, T031, T037, T042, T045, T051, T066, T067, T068, T069, T070 |

## Cobertura de decisiones por tarea

| Decisión | Tareas |
| --- | --- |
| DEC-001 | T001, T004 |
| DEC-002 | T015, T016, T017, T036 |
| DEC-003 | T007, T014, T017, T036 |
| DEC-004 | T009, T017, T035 |
| DEC-005 | T007, T014 |
| DEC-006 | T012, T016, T018, T034 |
| DEC-007 | T001, T006, T020, T024, T026, T027, T058, T059 |
| DEC-008 | T001, T010, T011, T019, T023, T026, T031, T051 |
| DEC-009 | T023, T027, T028, T031, T034 |
| DEC-010 | T045, T054 |
| DEC-011 | T025, T029, T033 |
| DEC-012 | T001, T011, T021, T025, T033 |
| DEC-013 | T001, T011, T021, T025, T033 |
| DEC-014 | T025, T033 |
| DEC-015 | T029, T033 |
| DEC-016 | T029, T033 |
| DEC-017 | T019, T022, T027, T051 |
| DEC-018 | T002, T003, T042, T044, T045 |
| DEC-019 | T001, T043, T049, T050, T051, T053, T055 |
| DEC-020 | T003, T049, T052, T055, T061 |
| DEC-021 | T057, T064 |
| DEC-022 | T042, T045, T046, T047, T054 |
| DEC-023 | T035, T037, T038, T039, T040 |
| DEC-024 | T030, T039, T041, T046 |
| DEC-025 | T009, T035, T040 |
| DEC-026 | T013, T015, T017 |
| DEC-027 | T023, T034, T037, T040 |
| DEC-028 | T010, T048, T049, T053, T055 |
| DEC-029 | T001, T020, T021, T032, T043, T053 |
| DEC-030 | T003, T005, T044, T050, T060, T061, T065 |
| DEC-031 | T017, T018, T031, T032, T033, T034, T054, T055, T056, T062 |
| DEC-032 | T001, T004, T063, T065 |
| DEC-033 | T055, T057, T064 |
| DEC-034 | T001, T006, T011, T019, T024, T031, T037, T042, T045, T051, T066, T067, T068, T069, T070 |

## Cobertura de reglas de negocio por tarea

| Regla | Tareas |
| --- | --- |
| BR-001 | T007, T014, T015, T017 |
| BR-002 | T007, T014, T017, T024 |
| BR-003 | T008, T014, T017, T024 |
| BR-004 | T008, T014, T017, T024 |
| BR-005 | T008, T014, T017, T024 |
| BR-006 | T008, T014, T017, T024 |
| BR-007 | T009, T017, T035, T040 |
| BR-008 | T029, T033 |
| BR-009 | T029, T033 |
| BR-010 | T001, T006, T020, T024, T026, T027, T031, T058, T059 |
| BR-011 | T006, T020, T024, T027, T037, T058, T059 |
| BR-012 | T001, T010, T011, T019, T031, T051 |
| BR-013 | T023, T031, T034, T037, T049, T052 |
| BR-014 | T023, T027, T028, T031, T034 |
| BR-015 | T045, T054 |
| BR-016 | T012, T018, T034, T051 |
| BR-017 | T012, T018 |
| BR-018 | T042, T044, T049, T051 |
| BR-019 | T010, T011, T049, T057 |
| BR-020 | T057, T064 |
| BR-021 | T001, T021, T025, T033 |
| BR-022 | T021, T025, T033 |
| BR-023 | T025, T033 |
| BR-024 | T025, T033 |
| BR-025 | T029, T033 |
| BR-026 | T013, T015, T017 |
| BR-027 | T023, T034, T037 |
| BR-028 | T001, T004, T063 |
| BR-029 | T035, T037, T040 |
| BR-030 | T030, T033, T041 |
| BR-031 | T001, T006, T011, T019, T024, T031, T037, T042, T045, T051, T066, T067, T068, T069, T070 |

## Cobertura de requisitos no funcionales por tarea

| Requisito | Tareas |
| --- | --- |
| NFR-001 | T044, T049, T055, T061 |
| NFR-002 | T020, T032, T043, T049, T053, T055 |
| NFR-003 | T020, T022, T032, T051 |
| NFR-004 | T049, T050, T055 |
| NFR-005 | T045, T047, T054 |
| NFR-006 | T003, T005, T044, T052, T060, T061, T065 |
| NFR-007 | T002, T044 |
| NFR-008 | T003, T012, T018 |
| NFR-009 | T060 |
| NFR-010 | T017, T018, T031, T032, T033, T034, T040, T054, T055, T056, T062 |
| NFR-011 | T062 |
| NFR-012 | T001, T004, T058, T063, T065 |
| NFR-013 | T013, T015, T017 |
| NFR-014 | T049, T053, T055, T062 |
| NFR-015 | T009, T020, T022, T044 |
