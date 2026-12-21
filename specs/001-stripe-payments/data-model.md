# Modelo de datos: Pagos y suscripciones con Stripe

- **Feature**: `001-stripe-payments`
- **Especificación**: [spec.md](./spec.md)
- **Decisiones**: [decisions.md](./decisions.md)
- **Plan**: [plan.md](./plan.md)

> El repositorio usa SQL explícito con SQLAlchemy async, no modelos ORM. Este documento describe el esquema lógico y las restricciones que debe implementar la migración Alembic.

## 1. Convenciones

- Timestamps con zona: `TIMESTAMP WITH TIME ZONE`.
- Identificadores existentes: `users.id` es `VARCHAR(255)`; recibos y tablas nuevas usan `BIGSERIAL`.
- Enums persistidos como `VARCHAR` con `CHECK`, siguiendo el estilo actual del repositorio.
- `rfc_hash` es un fingerprint HMAC-SHA256 de 64 caracteres; nunca se guarda el RFC en claro en las tablas de cuota/claims.
- Las fechas de negocio se calculan en `America/Mexico_City` y se persisten en UTC.

## 2. Tablas nuevas

### 2.1 `user_subscriptions`

Una fila por usuario. Representa el estado actual de su suscripción, no el historial completo de pagos.

| Campo | Tipo | Nulo | Default | Restricciones / notas |
| --- | --- | --- | --- | --- |
| `id` | `BIGSERIAL` | No | auto | PK. |
| `user_id` | `VARCHAR(255)` | No | — | FK `users(id)` `ON DELETE CASCADE`; `UNIQUE`. |
| `plan_code` | `VARCHAR(32)` | No | `'free'` | `CHECK IN ('free','emprendedor','standard','pro','plus')`. |
| `status` | `VARCHAR(20)` | No | `'ACTIVE'` | `CHECK IN ('ACTIVE','EXPIRED')`. |
| `current_period_start` | `TIMESTAMPTZ` | Sí | `NULL` | `NULL` para FREE; no nulo para pagado activo. |
| `current_period_end` | `TIMESTAMPTZ` | Sí | `NULL` | `NULL` para FREE; no nulo para pagado activo. |
| `first_paid_at` | `TIMESTAMPTZ` | Sí | `NULL` | Se fija una sola vez en la primera activación pagada. |
| `contracted_invoices_limit` | `INTEGER` | Sí | `NULL` | `NULL` para FREE; `> 0` para pagado. Snapshot del límite contratado del periodo. |
| `created_at` | `TIMESTAMPTZ` | No | `CURRENT_TIMESTAMP` | — |
| `updated_at` | `TIMESTAMPTZ` | No | `CURRENT_TIMESTAMP` | Actualizar en cada transición. |

**Constraints lógicos**

- `UNIQUE(user_id)`.
- `plan_code = 'free'` implica `current_period_start IS NULL`, `current_period_end IS NULL`, `first_paid_at IS NULL` e `contracted_invoices_limit IS NULL`.
- `plan_code <> 'free'` implica `contracted_invoices_limit IS NOT NULL AND contracted_invoices_limit > 0`.
- `status = 'ACTIVE' AND plan_code <> 'free'` implica `current_period_start IS NOT NULL` y `current_period_end IS NOT NULL`.
- `status = 'EXPIRED'` conserva el último `plan_code`, `contracted_invoices_limit` y las últimas fechas para auditoría/UI.
- `current_period_end > current_period_start` cuando ambos no son nulos.
- `first_paid_at` no se borra ni se cambia una vez establecido.

**Índices**

- `UNIQUE(user_id)`.
- Índice `(status, current_period_end)` para detectar expiraciones.

### 2.2 `payments`

Registro de intentos de pago. El historial de pagos es la fuente de auditoría financiera.

| Campo | Tipo | Nulo | Default | Restricciones / notas |
| --- | --- | --- | --- | --- |
| `id` | `BIGSERIAL` | No | auto | PK; se expone como `payment_id`. |
| `user_id` | `VARCHAR(255)` | Sí | — | FK `users(id)` `ON DELETE SET NULL`; se permite nulo para conservar auditoría. |
| `plan_code` | `VARCHAR(32)` | No | — | `CHECK` contra el catálogo. |
| `amount_centavos` | `INTEGER` | No | — | `CHECK (amount_centavos > 0)`. |
| `contracted_invoices_limit` | `INTEGER` | No | — | `CHECK (contracted_invoices_limit > 0)`; snapshot del límite contratado al crear el checkout. |
| `currency` | `CHAR(3)` | No | `'mxn'` | `CHECK (currency = 'mxn')` en MVP. |
| `status` | `VARCHAR(20)` | No | `'PENDING'` | `CHECK IN ('PENDING','PROCESSING','SUCCEEDED','FAILED','CANCELED','REVIEW')`. |
| `provider` | `VARCHAR(32)` | No | — | `CHECK IN ('stripe','google_play_billing')`. |
| `provider_payment_id` | `VARCHAR(255)` | Sí | `NULL` | Referencia del proveedor; `UNIQUE(provider, provider_payment_id)` cuando no es nulo. |
| `checkout_token` | `TEXT` | Sí | `NULL` | Token opaco del proveedor para completar el checkout; nunca se loguea ni se expone fuera del checkout. |
| `idempotency_key` | `VARCHAR(255)` | Sí | `NULL` | Clave interna para reintentos de checkout; única cuando no es nula. |
| `failure_code` | `VARCHAR(100)` | Sí | `NULL` | Código sanitizado del proveedor. |
| `failure_message` | `TEXT` | Sí | `NULL` | Mensaje sanitizado; sin datos sensibles. |
| `metadata` | `JSONB` | No | `'{}'` | Incluye `payment_id`, `user_id`, `plan_code` para fallback. |
| `period_start` | `TIMESTAMPTZ` | Sí | `NULL` | Se fija al confirmar el pago. |
| `period_end` | `TIMESTAMPTZ` | Sí | `NULL` | Se fija al confirmar el pago. |
| `last_event_at` | `TIMESTAMPTZ` | Sí | `NULL` | `occurred_at` del último evento aplicado; se usa para ordenar eventos. |
| `created_at` | `TIMESTAMPTZ` | No | `CURRENT_TIMESTAMP` | — |
| `updated_at` | `TIMESTAMPTZ` | No | `CURRENT_TIMESTAMP` | Actualizar en cada transición. |
| `confirmed_at` | `TIMESTAMPTZ` | Sí | `NULL` | Se fija al pasar a `SUCCEEDED`. |
| `failed_at` | `TIMESTAMPTZ` | Sí | `NULL` | Se fija al pasar a `FAILED`. |
| `canceled_at` | `TIMESTAMPTZ` | Sí | `NULL` | Se fija al pasar a `CANCELED`. |

**Constraints lógicos**

- `amount_centavos` y `currency` deben coincidir con el plan comprado al crear el pago.
- `contracted_invoices_limit` se copia del catálogo al crear el pago y no cambia después; un pago `SUCCEEDED` debe conservar el valor con el que se creó.
- `(provider, provider_payment_id)` no puede repetirse.
- Un pago `SUCCEEDED` debe tener `confirmed_at`, `period_start` y `period_end` no nulos.
- Un pago `SUCCEEDED` no puede volver a otro estado.
- Un pago `CANCELED` no puede volver a otro estado.
- Un pago `FAILED` puede pasar a `SUCCEEDED` si el mismo pago se confirma después con un evento más reciente.
- `checkout_token` solo se devuelve al usuario dueño del pago en el checkout.

**Índices**

- `UNIQUE(provider, provider_payment_id)` parcial `WHERE provider_payment_id IS NOT NULL`.
- `UNIQUE(idempotency_key)` parcial `WHERE idempotency_key IS NOT NULL`.
- Índice `(user_id, status, created_at DESC)`.
- Índice `(status, created_at)` para conciliación.

### 2.3 `payment_events`

Registro durable de eventos de pago para idempotencia y auditoría.

| Campo | Tipo | Nulo | Default | Restricciones / notas |
| --- | --- | --- | --- | --- |
| `id` | `BIGSERIAL` | No | auto | PK. |
| `provider` | `VARCHAR(32)` | No | — | `CHECK IN ('stripe','google_play_billing')`. |
| `provider_event_id` | `VARCHAR(255)` | No | — | Identificador del evento en el proveedor; `UNIQUE(provider, provider_event_id)`. |
| `event_type` | `VARCHAR(100)` | No | — | Nombre crudo del evento reportado por el proveedor. |
| `environment` | `VARCHAR(10)` | No | — | `CHECK IN ('LIVE','TEST')`; debe coincidir con la configuración. |
| `payment_id` | `BIGINT` | Sí | `NULL` | FK `payments(id)` `ON DELETE SET NULL`. |
| `payload` | `JSONB` | No | — | Evento completo o mínimo necesario para auditoría. |
| `outcome` | `VARCHAR(20)` | No | `'RECEIVED'` | `CHECK IN ('RECEIVED','PROCESSED','IGNORED','FAILED')`. |
| `occurred_at` | `TIMESTAMPTZ` | No | — | Instante del evento reportado por el proveedor. |
| `received_at` | `TIMESTAMPTZ` | No | `CURRENT_TIMESTAMP` | — |
| `processed_at` | `TIMESTAMPTZ` | Sí | `NULL` | Se fija al aplicar o ignorar. |

**Constraints lógicos**

- `UNIQUE(provider, provider_event_id)`.
- El significado de negocio del evento (`PaymentEventKind`) se deriva en memoria a partir de `event_type`; no se persiste en el MVP.
- La persistencia del evento y los efectos de negocio ocurren en la misma transacción. Si falla, el evento no queda como procesado y el proveedor puede reintentar.
- Un evento con `outcome = 'IGNORED'` no aplica efectos.
- Un evento con `outcome = 'FAILED'` debe registrarse en una transacción separada solo si se decide conservar el fallo; no debe impedir el reintento.

**Índices**

- `UNIQUE(provider, provider_event_id)`.
- Índice `(event_type, occurred_at)`.
- Índice `(payment_id)`.

### 2.4 `free_rfc_claims`

Reclamación anti-abuso del trial gratuito por RFC.

| Campo | Tipo | Nulo | Default | Restricciones / notas |
| --- | --- | --- | --- | --- |
| `id` | `BIGSERIAL` | No | auto | PK. |
| `rfc_hash` | `VARCHAR(64)` | No | — | `UNIQUE`; fingerprint del RFC. |
| `user_id` | `VARCHAR(255)` | Sí | `NULL` | FK `users(id)` `ON DELETE SET NULL`; nullable para preservar el claim. |
| `first_receipt_id` | `BIGINT` | Sí | `NULL` | FK `receipts(id)` `ON DELETE SET NULL`; recibo que originó el claim. |
| `created_at` | `TIMESTAMPTZ` | No | `CURRENT_TIMESTAMP` | — |

**Constraints lógicos**

- `UNIQUE(rfc_hash)`.
- Solo se crea para usuarios FREE al reservar su primera factura gratuita.
- No se crea para usuarios pagados.
- No se borra en cascada al eliminar el usuario.
- El claim persiste si el usuario pasa a pagado.

**Índices**

- `UNIQUE(rfc_hash)`.
- Índice `(user_id)`.

### 2.5 `invoice_quota_usages` (nueva versión)

Reemplaza la tabla actual basada solo en RFC.

| Campo | Tipo | Nulo | Default | Restricciones / notas |
| --- | --- | --- | --- | --- |
| `id` | `BIGSERIAL` | No | auto | PK. |
| `user_id` | `VARCHAR(255)` | No | — | FK `users(id)` `ON DELETE CASCADE`. |
| `period_start` | `TIMESTAMPTZ` | Sí | `NULL` | `NULL` para FREE; inicio del periodo para pagados. |
| `rfc_hash` | `VARCHAR(64)` | No | — | Fingerprint del RFC usado. |
| `receipt_id` | `BIGINT` | No | — | FK `receipts(id)` `ON DELETE CASCADE`; `UNIQUE`. |
| `status` | `VARCHAR(20)` | No | `'RESERVED'` | `CHECK IN ('RESERVED','CONSUMED','RELEASED')`. |
| `created_at` | `TIMESTAMPTZ` | No | `CURRENT_TIMESTAMP` | — |

**Constraints lógicos**

- `UNIQUE(receipt_id)` para idempotencia por recibo.
- Para FREE: `period_start IS NULL`.
- Para pagados: `period_start IS NOT NULL` y debe coincidir con el periodo de la suscripción.
- No se puede mezclar un consumo FREE con uno pagado.
- El conteo usa `period_start IS NOT DISTINCT FROM :period_start`.
- El límite contra el que se compara el conteo es el snapshot de `user_subscriptions.contracted_invoices_limit` para pagados y el límite del catálogo para FREE.

**Índices**

- `UNIQUE(receipt_id)`.
- Índice `(user_id, period_start, status)`.
- Índice `(rfc_hash)`.
- Índice `(status)`.

### 2.6 `fiscal_info.rfc_hash`

| Campo | Tipo | Nulo | Default | Restricciones / notas |
| --- | --- | --- | --- | --- |
| `rfc_hash` | `VARCHAR(64)` | No | — | Fingerprint HMAC-SHA256 del RFC; índice. |

- Se agrega a la tabla existente `fiscal_info`.
- Se calcula al crear o actualizar el perfil fiscal.
- Se usa para validar claims y para la cuota.
- El RFC en claro sigue en `fiscal_info.rfc`; no se elimina en el MVP.

## 3. Reglas de validación derivadas de la especificación

| ID | Regla | Tabla(s) |
| --- | --- | --- |
| BR-001 a BR-006 | Códigos, precios y límites del catálogo. | Catálogo, `payments.plan_code` |
| BR-010 | FREE usa `period_start = NULL`. | `invoice_quota_usages` |
| BR-011 | Pagado usa el `current_period_start` de la suscripción. | `invoice_quota_usages`, `user_subscriptions` |
| BR-012 | `first_paid_at` se fija una vez. | `user_subscriptions` |
| BR-013 | Vencido conserva `plan_code` y no vuelve a FREE. | `user_subscriptions` |
| BR-015 | No hay cambio de plan activo. | `user_subscriptions`, `payments` |
| BR-016 / BR-017 | Periodo por aniversario y clamp de fin de mes. | `user_subscriptions`, `payments` |
| BR-019 | REVIEW no activa, no fija `first_paid_at` y bloquea nuevo checkout. | `payments`, `user_subscriptions` |
| BR-021 | Un claim por RFC. | `free_rfc_claims` |
| BR-022 | Claim persistente. | `free_rfc_claims` |
| BR-023 | Pagados no crean claims. | `free_rfc_claims`, `user_subscriptions` |
| BR-024 | Pagados pueden compartir RFC; un FREE puede usar RFC de pagados si no hay claim gratuito. | `free_rfc_claims` |
| BR-025 | Cambio de RFC FREE solo antes de primera factura. | `free_rfc_claims`, `invoice_quota_usages` |
| BR-026 | Catálogo validado al arranque. | Catálogo |
| BR-029 | Sin `rfcs` en la respuesta. | Contrato API |
| BR-031 | El límite pagado vigente es el snapshot de pago/suscripción. | `payments`, `user_subscriptions` |

## 4. Estados

### 4.1 Suscripción

`REVIEW` es un estado de pago, no de suscripción. Un pago en REVIEW no cambia la suscripción; el usuario conserva su estado anterior (FREE o EXPIRED) y no puede iniciar un nuevo checkout.

```mermaid
stateDiagram-v2
    [*] --> ACTIVE_FREE: alta de usuario
    ACTIVE_FREE --> ACTIVE_PAID: pago confirmado
    ACTIVE_PAID --> EXPIRED: fin del periodo
    EXPIRED --> ACTIVE_PAID: nuevo pago confirmado
    ACTIVE_PAID --> ACTIVE_PAID: pago duplicado ignorado
    ACTIVE_FREE --> ACTIVE_FREE: pago REVIEW (sin efecto)
    EXPIRED --> EXPIRED: pago REVIEW (sin efecto)
```

| Estado | `plan_code` | `current_period_start` | `current_period_end` | `first_paid_at` | `contracted_invoices_limit` |
| --- | --- | --- | --- | --- | --- |
| `ACTIVE` FREE | `free` | `NULL` | `NULL` | `NULL` | `NULL` |
| `ACTIVE` pagado | plan pagado | no nulo | no nulo | no nulo | positivo del snapshot |
| `EXPIRED` | último plan pagado | último inicio | último fin | no nulo | positivo retenido |

### 4.2 Pago

```mermaid
stateDiagram-v2
    [*] --> PENDING: checkout
    PENDING --> PROCESSING: proveedor reporta procesamiento
    PENDING --> SUCCEEDED: evento de pago confirmado
    PENDING --> FAILED: evento de pago fallido
    PENDING --> CANCELED: evento de pago cancelado
    PENDING --> REVIEW: revisión manual
    PROCESSING --> SUCCEEDED: evento de pago confirmado
    PROCESSING --> FAILED: evento de pago fallido
    PROCESSING --> CANCELED: evento de pago cancelado
    PROCESSING --> REVIEW: revisión manual
    FAILED --> SUCCEEDED: evento más reciente del mismo pago
    SUCCEEDED --> SUCCEEDED: duplicado ignorado
    CANCELED --> CANCELED: duplicado ignorado
```

| Origen | Destino | Válido | Condición |
| --- | --- | --- | --- |
| `PENDING` | `PROCESSING` | Sí | Stripe reporta procesamiento. |
| `PENDING` | `SUCCEEDED` | Sí | Evento `succeeded` válido. |
| `PENDING` | `FAILED` | Sí | Evento `payment_failed` válido. |
| `PENDING` | `CANCELED` | Sí | Evento `canceled` válido. |
| `PENDING` | `REVIEW` | Sí | Caso manual/ambigüedad. |
| `PROCESSING` | `SUCCEEDED` | Sí | Evento `succeeded` válido. |
| `PROCESSING` | `FAILED` | Sí | Evento `payment_failed` válido. |
| `PROCESSING` | `CANCELED` | Sí | Evento `canceled` válido. |
| `PROCESSING` | `REVIEW` | Sí | Caso manual/ambigüedad. |
| `FAILED` | `SUCCEEDED` | Sí | Evento más reciente del mismo pago. |
| `REVIEW` | `SUCCEEDED` | No | La resolución de soporte no se modela en el MVP. |
| `REVIEW` | `CANCELED` | No | La resolución de soporte no se modela en el MVP. |
| `SUCCEEDED` | `SUCCEEDED` | Sí | Evento duplicado; no repite efectos. |
| `SUCCEEDED` | cualquier otro | No | Estado terminal; no se retrocede. |
| `CANCELED` | `CANCELED` | Sí | Evento duplicado; no repite efectos. |
| `CANCELED` | cualquier otro | No | Estado terminal; no se retrocede. |
| `FAILED` | `PENDING` | No | No se reabre un pago fallido; se crea uno nuevo. |
| `REVIEW` | cualquier otro | No | Estado terminal en el MVP; soporte revoca manualmente fuera de la API. |

## 5. Relaciones

```mermaid
erDiagram
    users ||--o| user_subscriptions : tiene
    users ||--o{ payments : realiza
    users ||--o{ invoice_quota_usages : consume
    users ||--o{ free_rfc_claims : reclama
    receipts ||--o| invoice_quota_usages : reserva
    receipts ||--o| free_rfc_claims : origina
    payments ||--o{ payment_events : recibe
```

## 6. Idempotencia y concurrencia

| Escenario | Garantía |
| --- | --- |
| Webhook duplicado | `payment_events (provider, provider_event_id) UNIQUE`; si existe, responder 200 sin efectos. |
| Reintento del mismo recibo | `invoice_quota_usages.receipt_id UNIQUE`; reutilizar reserva. |
| Claim duplicado | `free_rfc_claims.rfc_hash UNIQUE`; crear una sola vez. |
| Última unidad de cuota | Advisory lock por `user_id` + periodo y conteo dentro de la misma transacción. |
| Activación doble | UoW de pagos/suscripciones; pago `SUCCEEDED` no se reactiva. |
| Checkout concurrente | Lock por usuario y reutilización de pago pendiente compatible. |
| Evento fuera de orden | Comparar `occurred_at` y no retroceder estados terminales. |

## 7. Reglas de borrado

| Tabla | Al borrar usuario | Al borrar recibo |
| --- | --- | --- |
| `user_subscriptions` | `CASCADE`. | No aplica. |
| `payments` | `SET NULL` para conservar auditoría. | No aplica. |
| `payment_events` | No depende del usuario; `payment_id` puede quedar nulo. | No aplica. |
| `free_rfc_claims` | `SET NULL`; el claim persiste. | `first_receipt_id` puede quedar nulo. |
| `invoice_quota_usages` | `CASCADE`. | `CASCADE`. |
| `fiscal_info` | `RESTRICT` actual; el reset debe borrar `regimenes` y `fiscal_info` antes que `users`. | No aplica. |

## 8. Trazabilidad de decisiones

| Decisión | Dónde se refleja en el modelo |
| --- | --- |
| DEC-001 | Reset de `users`, `receipts`, `fiscal_info`, `regimenes`; sin backfill. |
| DEC-002 | Catálogo fuera de la base de datos; no hay tabla `plans`. |
| DEC-003 | Valores del catálogo usados en `payments.plan_code`, `amount_centavos` y límites. |
| DEC-004 | No hay tabla de features ni entitlements persistidos; las descripciones comerciales viven en `PlanOffer`. |
| DEC-005 | `user_subscriptions.current_period_*` nulos para FREE y no nulos para pagados. |
| DEC-006 | `current_period_start/end` y `payments.period_start/end` con timestamps. |
| DEC-007 | `invoice_quota_usages.user_id` y `period_start`. |
| DEC-008 | `user_subscriptions.first_paid_at`. |
| DEC-009 | `user_subscriptions.status = EXPIRED` y conservación de `plan_code`. |
| DEC-010 | No hay tabla de upgrades; `payments` solo registra compras. |
| DEC-011 | `free_rfc_claims` y `fiscal_info.rfc_hash`. |
| DEC-012 | `free_rfc_claims.rfc_hash UNIQUE`. |
| DEC-013 | `free_rfc_claims.user_id` nullable con `ON DELETE SET NULL`. |
| DEC-014 | Claims solo para FREE; no hay claim por pagos. |
| DEC-015 | `first_receipt_id` y consulta de primera factura gratuita. |
| DEC-016 | `fiscal_info` conserva `UNIQUE(user_id)`. |
| DEC-017 | UoW de pagos/suscripciones y transacción de cuota/claim. |
| DEC-018 | `payments.provider` usa el enum de proveedores; sin tablas de suscripción recurrente. |
| DEC-019 | `payment_events` con `(provider, provider_event_id) UNIQUE`. |
| DEC-020 | `payment_events.environment` (`LIVE`/`TEST`). |
| DEC-021 | `payments.status = REVIEW`; bloquea checkout; sin campo de reembolso automático. |
| DEC-022 | `payments.checkout_token`, `metadata`, `idempotency_key` y estado PENDING. |
| DEC-023 | Contrato de `GET /api/subscription`; sin `rfcs`. |
| DEC-024 | Errores de dominio y contratos; no cambia tablas salvo estados. |
| DEC-025 | Decisión histórica de no exponer features, reemplazada para `GET /api/plans` por DEC-035; no hay persistencia en tablas. |
| DEC-026 | Catálogo validado al construir; no hay tabla de catálogo. |
| DEC-027 | `status = EXPIRED` sin estado de gracia. |
| DEC-028 | Enums de pago y evento; sin reembolsos en el MVP. |
| DEC-029 | Índices únicos, advisory locks y `last_event_at`. |
| DEC-030 | Secretos fuera de la base de datos; `checkout_token` protegido. |
| DEC-031 | Datos de prueba y fixtures; no cambia el esquema. |
| DEC-032 | Migración Alembic y rollback. |
| DEC-033 | `REVIEW` terminal en MVP; sin transición automática por reembolso/disputa; revocación manual fuera de la API. |
| DEC-034 | Snapshot de límite en `payments.contracted_invoices_limit` y `user_subscriptions.contracted_invoices_limit`. |

## 9. Trazabilidad de requisitos

| Grupo | Requisitos | Dónde se refleja |
| --- | --- | --- |
| Elegibilidad y trial | FR-001, FR-002, FR-003, FR-004, FR-013 | `user_subscriptions.first_paid_at`, `invoice_quota_usages` y estados. |
| Catálogo y compra | FR-005, FR-006, FR-007, FR-008, FR-009, FR-010 | `payments` y catálogo hardcodeado. |
| Activación y ciclo de vida | FR-011, FR-012, FR-014, FR-015, FR-016, FR-049 | `user_subscriptions`, `payments.contracted_invoices_limit` y `payments.period_start/end`. |
| Cuota | FR-017, FR-018, FR-019, FR-020, FR-021, FR-022, FR-049 | `invoice_quota_usages` y snapshot en `user_subscriptions.contracted_invoices_limit`. |
| Claims de RFC | FR-023, FR-024, FR-025, FR-026, FR-027, FR-028, FR-029 | `free_rfc_claims` y `fiscal_info.rfc_hash`. |
| Consulta de planes y suscripción | FR-030, FR-031, FR-032, FR-033, FR-034, FR-035, FR-049 | `user_subscriptions.contracted_invoices_limit` y contratos API. |
| Webhooks y pagos | FR-036, FR-037, FR-038, FR-039, FR-040, FR-041, FR-042, FR-043, FR-044, FR-045, FR-046, FR-047, FR-048 | `payment_events`, `payments` y auditoría. |
| Reglas de negocio | BR-001, BR-002, BR-003, BR-004, BR-005, BR-006, BR-007, BR-008, BR-009, BR-010, BR-011, BR-012, BR-013, BR-014, BR-015, BR-016, BR-017, BR-018, BR-019, BR-020, BR-021, BR-022, BR-023, BR-024, BR-025, BR-026, BR-027, BR-028, BR-029, BR-030, BR-031 | Restricciones y validaciones de las secciones 2 y 3. |
| No funcionales | NFR-001, NFR-002, NFR-003, NFR-004, NFR-005, NFR-006, NFR-007, NFR-008, NFR-009, NFR-010, NFR-011, NFR-012, NFR-013, NFR-014, NFR-015 | Idempotencia, transacciones, índices, seguridad y migración. |
