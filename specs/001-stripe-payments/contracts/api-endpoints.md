# Contratos de API: Pagos y suscripciones

- **Feature**: `001-stripe-payments`
- **Especificación**: [spec.md](../spec.md)
- **Decisiones**: [decisions.md](../decisions.md)
- **Modelo de datos**: [data-model.md](../data-model.md)
- **Webhooks**: [stripe-webhooks.md](./stripe-webhooks.md)

## Convenciones generales

- Base path: `/api` para endpoints de negocio; `/webhooks` para receptores de proveedores.
- Autenticación: `Authorization: Bearer <clerk_token>` en todos los endpoints de negocio, excepto `GET /api/plans`, que es público para la landing de precios.
- Formato de éxito:

```json
{
  "status": 200,
  "data": {}
}
```

- Formato de error existente:

```json
{
  "title": "Forbidden",
  "status": 403,
  "error_code": "SUBSCRIPTION_EXPIRED",
  "message": "Tu suscripción venció. Suscríbete para continuar.",
  "details": {
    "requires_subscription": true
  }
}
```

- Las fechas se serializan en ISO 8601 con zona horaria.
- El catálogo de planes incluye `description` y `features` para presentación comercial.
- La respuesta de suscripción no incluye `rfcs` ni `features`.
- Los secretos de Stripe y `checkout_token` no se registran en logs.

## 1. `GET /api/plans`

Devuelve el catálogo de planes disponibles para la UI y la landing de precios.

| Atributo | Valor |
| --- | --- |
| Método | `GET` |
| Ruta | `/api/plans` |
| Auth | Público; sin Bearer. |
| Idempotencia | No aplica; operación de lectura. |
| Historias | US2, US6 |
| Requisitos | FR-005, FR-030, BR-001, BR-002, BR-003, BR-004, BR-005, BR-006, BR-007 |

### Respuesta exitosa `200`

```json
{
  "status": 200,
  "data": {
    "plans": [
      {
        "code": "free",
        "name": "Prueba gratis",
        "description": "Para probar la facturación de tus primeros tickets.",
        "periodicity": "LIFETIME",
        "price": null,
        "invoices_limit": 3,
        "is_purchasable": false,
        "features": [
          "1 RFC para facturar",
          "3 facturas gratis",
          "Disponible en web y app móvil",
          "Escaneo inteligente de tickets",
          "Facturación automática de tickets elegibles",
          "Respuesta de facturación en minutos",
          "Descarga de facturas en XML y PDF",
          "Control y seguimiento de gastos",
          "Historial de tickets y facturas",
          "Configuración de datos fiscales",
          "Notificaciones sobre el estado de tus facturas"
        ]
      },
      {
        "code": "emprendedor",
        "name": "Emprendedor",
        "description": "Ideal para empezar a automatizar tu facturación.",
        "periodicity": "MONTHLY",
        "price": {
          "amount_centavos": 9900,
          "currency": "mxn",
          "amount": "99.00"
        },
        "invoices_limit": 10,
        "is_purchasable": true,
        "features": [
          "RFCs ilimitados (uno activo a la vez)",
          "Soporte prioritario",
          "Disponible en web y app móvil",
          "Escaneo inteligente de tickets",
          "Facturación automática de tickets elegibles",
          "Respuesta de facturación en minutos",
          "Descarga de facturas en XML y PDF",
          "Control y seguimiento de gastos",
          "Historial de tickets y facturas",
          "Configuración de datos fiscales",
          "Notificaciones sobre el estado de tus facturas"
        ]
      }
    ]
  }
}
```

**Reglas del contrato**

- El orden es el definido por el catálogo: FREE, Emprendedor, Standard, Pro, Plus.
- FREE tiene `price: null` y `is_purchasable: false`.
- Los pagados tienen precio y `is_purchasable: true`.
- `description` contiene una recomendación breve de para quién es el plan.
- `features` contiene las descripciones comerciales visibles para ese plan.

### Errores

| HTTP | `error_code` | Cuándo |
| --- | --- | --- |
| 500 | `PLAN_CATALOG_ERROR` | Catálogo inválido o no disponible en runtime. |

## 2. `GET /api/subscription`

Devuelve el plan actual, estado, fechas y consumo del usuario autenticado.

| Atributo | Valor |
| --- | --- |
| Método | `GET` |
| Ruta | `/api/subscription` |
| Auth | Bearer Clerk obligatorio. |
| Idempotencia | No aplica; operación de lectura. |
| Historias | US6 |
| Requisitos | FR-031, FR-032, FR-033, FR-034, BR-010, BR-011, BR-013, BR-029 |

### Respuesta `200` para FREE

```json
{
  "status": 200,
  "data": {
    "plan": {
      "code": "free",
      "name": "Prueba gratis",
      "periodicity": "LIFETIME"
    },
    "subscription": {
      "status": "ACTIVE",
      "plan_code": "free",
      "current_period_start": null,
      "current_period_end": null
    },
    "limits": {
      "invoices_per_period": {
        "limit": 3,
        "used": 1,
        "remaining": 2
      }
    }
  }
}
```

### Respuesta `200` para plan pagado activo

```json
{
  "status": 200,
  "data": {
    "plan": {
      "code": "standard",
      "name": "Standard",
      "periodicity": "MONTHLY"
    },
    "subscription": {
      "status": "ACTIVE",
      "plan_code": "standard",
      "current_period_start": "2026-12-17T18:30:00+00:00",
      "current_period_end": "2027-01-17T18:30:00+00:00"
    },
    "limits": {
      "invoices_per_period": {
        "limit": 30,
        "used": 4,
        "remaining": 26
      }
    }
  }
}
```

### Respuesta `200` para suscripción vencida

```json
{
  "status": 200,
  "data": {
    "plan": null,
    "subscription": {
      "status": "EXPIRED",
      "plan_code": "pro",
      "current_period_start": "2026-11-01T12:00:00+00:00",
      "current_period_end": "2026-12-01T12:00:00+00:00"
    },
    "limits": {}
  }
}
```

**Reglas del contrato**

- FREE: `current_period_start` y `current_period_end` son `null`.
- Vencido: `plan: null`, `subscription.status: "EXPIRED"`, `plan_code` del último plan y `limits: {}`.
- No se incluye `rfcs`.
- No se incluyen features en la respuesta de suscripción.
- `used` cuenta reservas y consumos del periodo correspondiente; no incluye liberados.
- `remaining` nunca es negativo.
- Para planes pagados, `limits.invoices_per_period.limit` usa el snapshot `user_subscriptions.contracted_invoices_limit`; para FREE usa el límite del catálogo.

### Errores

| HTTP | `error_code` | Cuándo |
| --- | --- | --- |
| 401 | `MISSING_AUTHORIZATION_HEADER` / `INVALID_TOKEN` | Falta token o es inválido. |
| 500 | `SUBSCRIPTION_READ_ERROR` | Error interno al resolver la suscripción. |

## 3. `POST /api/payments/checkout`

Crea o reutiliza un pago pendiente para un plan pagado.

| Atributo | Valor |
| --- | --- |
| Método | `POST` |
| Ruta | `/api/payments/checkout` |
| Auth | Bearer Clerk obligatorio. |
| Idempotencia | Reutiliza un pago pendiente compatible del usuario; no crea duplicados si existe uno reutilizable. |
| Historias | US2 |
| Requisitos | FR-006, FR-007, FR-008, FR-009, FR-010, FR-015, BR-001, BR-015, BR-018 |

### Request

```json
{
  "plan_code": "emprendedor"
}
```

| Campo | Tipo | Obligatorio | Validación |
| --- | --- | --- | --- |
| `plan_code` | string | Sí | Debe ser un plan pagado existente: `emprendedor`, `standard`, `pro` o `plus`. |

### Respuesta exitosa `201`

```json
{
  "status": 201,
  "data": {
    "payment_id": 42,
    "plan_code": "emprendedor",
    "amount_centavos": 9900,
    "currency": "mxn",
    "status": "PENDING",
    "provider_payment_id": "pi_...",
    "checkout_token": "pi_..._secret_..."
  }
}
```

**Reglas del contrato**

- `checkout_token` es un token opaco del proveedor y solo se devuelve al usuario dueño del pago.
- No se registra `checkout_token` en logs.
- Si existe un pago PENDING/PROCESSING compatible con `provider_payment_id`, se consulta su estado real en Stripe antes de reutilizarlo.
- Si el pago en Stripe ya está `succeeded`, se reconcilia y activa la suscripción, se responde `409 ACTIVE_SUBSCRIPTION_EXISTS` y nunca se devuelve `checkout_token`.
- Si el pago en Stripe está `canceled`, se marca localmente como `CANCELED` y se crea un pago nuevo con otra `idempotency_key`.
- Si Stripe devuelve otro estado no terminal, se reutiliza el `checkout_token` existente. Si la consulta falla o devuelve un estado inconsistente, se responde `500 PAYMENT_PROVIDER_ERROR` sin devolver `checkout_token`.
- Al crear el pago se guarda `contracted_invoices_limit` como snapshot del límite vigente del catálogo; la respuesta del checkout no cambia.
- Si el pago existente ya no es reutilizable, se crea uno nuevo.
- No se permite checkout con plan FREE.
- No se permite checkout si el usuario tiene suscripción pagada activa.
- Si el usuario tiene un pago en `REVIEW`, el checkout se rechaza con `409 PAYMENT_REVIEW_IN_PROGRESS`.

### Errores

| HTTP | `error_code` | Cuándo |
| --- | --- | --- |
| 400 | `VALIDATION_ERROR` | Body inválido o falta `plan_code`. |
| 401 | `MISSING_AUTHORIZATION_HEADER` / `INVALID_TOKEN` | Falta token o es inválido. |
| 403 | `SUBSCRIPTION_EXPIRED` | Usuario vencido que intenta una operación no permitida. No aplica a checkout de renovación. |
| 409 | `ACTIVE_SUBSCRIPTION_EXISTS` | Ya existe un plan pagado activo, incluido un pago reutilizado que Stripe confirma como `succeeded`. |
| 409 | `PAYMENT_REVIEW_IN_PROGRESS` | Existe un pago en `REVIEW`; el checkout está bloqueado. |
| 422 | `INVALID_PLAN_CODE` | El código no es un plan pagado válido. |
| 500 | `PLAN_NOT_FOUND_IN_CATALOG` | El plan pagado falta en el catálogo interno. |
| 500 | `PAYMENT_PROVIDER_ERROR` | Stripe falla de forma no recuperable. |
| 500 | `PAYMENT_PERSISTENCE_ERROR` | No se pudo persistir el pago. |

### Idempotencia

- Se bloquea por usuario para evitar dos checkouts concurrentes.
- Se busca un pago PENDING/PROCESSING compatible por usuario y plan.
- Antes de reutilizar un pago con `provider_payment_id`, se consulta su estado en Stripe; un pago `succeeded` se reconcilia sin exponer su `client_secret` y un pago `canceled` se reemplaza.
- Si Stripe devuelve un error ambiguo, el pago se conserva PENDING para reintento/conciliación.
- Si Stripe devuelve un error definitivo, el pago se marca FAILED.
- No se usa la respuesta del navegador como confirmación de pago.

## 4. `POST /webhooks/stripe`

Recibe eventos de Stripe. Este endpoint no usa Bearer; usa la firma de Stripe.

| Atributo | Valor |
| --- | --- |
| Método | `POST` |
| Ruta | `/webhooks/stripe` |
| Auth | Firma `Stripe-Signature` sobre el body crudo. |
| Idempotencia | `provider_event_id` único; duplicados responden 200 sin efectos. |
| Historias | US7 |
| Requisitos | FR-036 a FR-047, BR-013, BR-018, BR-019 |

### Request

- Body crudo sin reformatear.
- Header `Stripe-Signature`.
- Content-Type: `application/json`.

### Respuesta exitosa `200`

```json
{
  "received": true
}
```

### Errores

| HTTP | `error_code` | Cuándo |
| --- | --- | --- |
| 400 | `PAYMENT_WEBHOOK_SIGNATURE_INVALID` | Firma inválida, ausente o body alterado. |
| 400 | `PAYMENT_WEBHOOK_PAYLOAD_INVALID` | Payload no parseable o incompleto. |
| 500 | `PAYMENT_WEBHOOK_PROCESSING_FAILED` | Error transitorio; Stripe debe reintentar. |

**Reglas del contrato**

- Un evento con `livemode` distinto al entorno configurado responde 200 y solo registra log/auditoría.
- Un evento desconocido responde 200 sin efectos.
- Un duplicado responde 200 sin efectos.
- La persistencia del evento y los efectos de negocio son atómicos.
- Si falla la transacción, se responde 500 para que Stripe reintente.
- El detalle de eventos está en [stripe-webhooks.md](./stripe-webhooks.md).

## 5. Endpoints fuera de alcance

No se exponen endpoints para reembolsos, disputas, resolución de `REVIEW` ni revocación manual. Soporte revoca el acceso manualmente fuera de la API en el MVP.

## 6. Resumen de códigos de error

| `error_code` | HTTP | Significado |
| --- | --- | --- |
| `MISSING_AUTHORIZATION_HEADER` | 401 | No se envió token. |
| `INVALID_TOKEN` | 401 | Token inválido o expirado. |
| `VALIDATION_ERROR` | 400 | Request inválido. |
| `INVALID_PLAN_CODE` | 422 | Código de plan no válido para la operación. |
| `SUBSCRIPTION_EXPIRED` | 403 | Usuario vencido sin trial elegible. |
| `RFC_FREE_TRIAL_UNAVAILABLE` | 409 | RFC reclamado por otro usuario FREE. |
| `ACTIVE_SUBSCRIPTION_EXISTS` | 409 | Ya hay un plan pagado activo. |
| `PAYMENT_REVIEW_IN_PROGRESS` | 409 | Pago en revisión manual; checkout bloqueado. |
| `PLAN_NOT_FOUND_IN_CATALOG` | 500 | Catálogo interno incompleto. |
| `PAYMENT_PROVIDER_ERROR` | 500 | Error no recuperable de Stripe. |
| `PAYMENT_PERSISTENCE_ERROR` | 500 | Error al persistir el pago. |
| `SUBSCRIPTION_READ_ERROR` | 500 | Error al leer la suscripción. |
| `PLAN_CATALOG_ERROR` | 500 | Catálogo inválido en runtime. |
| `PAYMENT_WEBHOOK_SIGNATURE_INVALID` | 400 | Firma de webhook inválida. |
| `PAYMENT_WEBHOOK_PAYLOAD_INVALID` | 400 | Payload de webhook inválido. |
| `PAYMENT_WEBHOOK_PROCESSING_FAILED` | 500 | Fallo transitorio de procesamiento. |

## 7. Reglas de autenticación y autorización

- Todos los endpoints de negocio requieren un token válido de Clerk, excepto `GET /api/plans`, que es público para la landing de precios.
- El usuario solo puede consultar y operar sobre su propia suscripción y sus propios pagos.
- El endpoint de webhook no acepta tokens de usuario; solo firma de Stripe.
- No se confía en `user_id` enviado por el cliente; se toma de la identidad autenticada.
- El `payment_id` no se usa para autorizar; se valida la pertenencia al usuario autenticado.
