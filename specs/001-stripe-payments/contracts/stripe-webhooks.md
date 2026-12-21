# Contrato de webhooks de Stripe

- **Feature**: `001-stripe-payments`
- **Especificación**: [spec.md](../spec.md)
- **Decisiones**: [decisions.md](../decisions.md)
- **Modelo de datos**: [data-model.md](../data-model.md)
- **API**: [api-endpoints.md](./api-endpoints.md)

## 1. Endpoint

| Atributo | Valor |
| --- | --- |
| Método | `POST` |
| Ruta | `/webhooks/stripe` |
| Auth | Firma `Stripe-Signature` sobre el body crudo. No usa Bearer. |
| Content-Type | `application/json` |
| Idempotencia | `(provider, provider_event_id)` único en `payment_events`. |
| Historias | US7 |
| Requisitos | FR-036 a FR-047, NFR-001, NFR-002, NFR-014 |

## 2. Validación de firma

- Leer el body **crudo** antes de cualquier parseo o reformateo.
- Validar con `Stripe-Signature` y el secreto `STRIPE_WEBHOOK_SECRET`.
- Usar la verificación del SDK de Stripe (`Webhook.construct_event`), que es síncrona.
- Respetar la tolerancia de timestamp del SDK; un evento demasiado viejo se rechaza como firma inválida.
- Si la firma falta, es inválida o el body fue alterado:
  - Responder `400` con `PAYMENT_WEBHOOK_SIGNATURE_INVALID`.
  - No persistir el evento.
  - No aplicar efectos.
- Si el payload es parseable pero no tiene la forma esperada:
  - Responder `400` con `PAYMENT_WEBHOOK_PAYLOAD_INVALID`.
- La validación de firma no reemplaza la validación de `livemode`.

## 3. Flujo general

```mermaid
flowchart TD
    A[POST /webhooks/stripe] --> B[Leer body crudo]
    B --> C{Firma válida}
    C -- No --> D[400 PAYMENT_WEBHOOK_SIGNATURE_INVALID]
    C -- Sí --> E{livemode coincide}
    E -- No --> F[200 + log/auditoría]
    E -- Sí --> G{provider_event_id existe}
    G -- Sí --> H[200 idempotente]
    G -- No --> I[Iniciar transacción]
    I --> J[Persistir payment_event]
    J --> K{Tipo de evento}
    K -- succeeded --> L[Activar suscripción + cuota]
    K -- payment_failed --> M[Marcar pago FAILED]
    K -- canceled --> N[Marcar pago CANCELED]
    K -- desconocido --> O[outcome IGNORED]
    L --> P[Commit]
    M --> P
    N --> P
    O --> P
    P --> Q[200]
    I -. error .-> R[Rollback]
    R --> S[500 para reintento]
```

## 4. Idempotencia y reintentos

- Stripe entrega eventos al menos una vez y puede reintentar.
- La clave de idempotencia es `(provider, provider_event_id)`.
- El evento y sus efectos se persisten en la misma transacción:
  - Si el commit es exitoso, el evento queda registrado y no se repite.
  - Si falla, se hace rollback y se responde `500` para que Stripe reintente.
- Un evento duplicado responde `200` sin volver a aplicar efectos.
- No se responde `200` antes de confirmar los efectos de negocio.
- Un evento desconocido se persiste con `outcome = 'IGNORED'` y responde `200`.
- Un evento con `livemode` incorrecto se registra/audita y responde `200`; no se reintenta indefinidamente.
- Si el pago no existe o no pertenece a BillScan, se registra y se responde `200` sin efecto; no se debe crear un pago a partir de un evento.

## 5. Eventos manejados

### 5.1 `payment_intent.succeeded`

| Atributo | Valor |
| --- | --- |
| Cuándo ocurre | Stripe confirma que el pago se completó. |
| Efecto | Activa la suscripción y crea la cuota del periodo. |
| Estado del pago | `SUCCEEDED`. |
| `first_paid_at` | Se establece si es el primer pago pagado confirmado. |
| Periodo | Se calcula desde el instante de confirmación; se persiste en pago y suscripción. |
| Respuesta | `200` si se aplica o ya estaba aplicado. |
| Duplicado | `200` sin doble activación ni doble cuota. |

**Validaciones**

- El `payment_intent_id` debe corresponder a un pago existente.
- El monto y la moneda deben coincidir con el plan comprado.
- Si el pago ya está `SUCCEEDED`, no se repite la activación.
- Si el pago está `CANCELED`, no se reactiva.
- Si el pago está `REVIEW`, no se activa automáticamente; el checkout permanece bloqueado y soporte revoca manualmente fuera de la API.
- Si el pago está `FAILED` y el evento es más reciente, puede activarse.
- Si no existe el pago, se registra el evento como `IGNORED` y se responde `200`.

### 5.2 `payment_intent.payment_failed`

| Atributo | Valor |
| --- | --- |
| Cuándo ocurre | Stripe reporta un intento de pago fallido. |
| Efecto | Marca el pago como `FAILED`; no activa suscripción. |
| Estado del pago | `FAILED`. |
| `first_paid_at` | No se modifica. |
| Respuesta | `200` si se aplica o ya estaba aplicado. |
| Duplicado | `200` sin efectos. |

**Validaciones**

- No retroceder un pago `SUCCEEDED` o `CANCELED`.
- Si el evento es más antiguo que el último aplicado, ignorar.
- Guardar `failure_code` y `failure_message` sanitizados.
- No exponer el mensaje crudo de Stripe al cliente.

### 5.3 `payment_intent.canceled`

| Atributo | Valor |
| --- | --- |
| Cuándo ocurre | Stripe cancela el PaymentIntent. |
| Efecto | Marca el pago como `CANCELED`; no activa suscripción. |
| Estado del pago | `CANCELED`. |
| `first_paid_at` | No se modifica. |
| Respuesta | `200` si se aplica o ya estaba aplicado. |
| Duplicado | `200` sin efectos. |

**Validaciones**

- No retroceder un pago `SUCCEEDED`.
- Si el evento es más antiguo que el último aplicado, ignorar.
- Un pago cancelado puede reemplazarse por un nuevo checkout.

## 6. Eventos no manejados en el MVP

| Evento | Tratamiento | Motivo |
| --- | --- | --- |
| `payment_intent.created` | `200` + `IGNORED`. | No aporta estado de negocio. |
| `payment_intent.processing` | `200` + `IGNORED`. | El MVP no activa hasta `succeeded`. |
| `payment_intent.requires_action` | `200` + `IGNORED`. | La confirmación la maneja el cliente/Stripe. |
| `charge.refunded` | `200` + `IGNORED`. | No se inician reembolsos ni se revoca automáticamente; soporte revoca manualmente. |
| `charge.dispute.created` | `200` + `IGNORED`. | No se implementan disputas ni revocación automática; soporte revoca manualmente. |
| Cualquier otro | `200` + `IGNORED`. | No afecta el MVP. |

> No hay revocación automática por reembolso o disputa en el MVP. La revocación es manual por soporte fuera de la API.

## 7. Manejo de eventos fuera de orden

- Persistir `occurred_at` de cada evento.
- Persistir `last_event_at` en el pago.
- El DTO normalizado traduce `livemode` a `environment` (`LIVE`/`TEST`).
- El DTO normalizado traduce el tipo de evento a `PaymentEventKind` en memoria; no se persiste.
- Aplicar un evento solo si es más reciente o si el pago no tiene eventos aplicados.
- No retroceder desde `SUCCEEDED` ni `CANCELED`.
- Un `FAILED` puede pasar a `SUCCEEDED` si el evento `succeeded` es más reciente y corresponde al mismo pago.
- Un evento viejo que intenta cambiar un estado terminal se registra como `IGNORED`.
- Si hay empate de timestamps, usar el orden de llegada y el estado actual para evitar retrocesos.

## 8. `livemode`

- El adaptador Stripe traduce `livemode` a `PaymentEnvironment` (`true` → `LIVE`, `false` → `TEST`) en el DTO normalizado.
- La aplicación compara ese entorno con el configurado (`STRIPE_LIVEMODE` convertido a `LIVE`/`TEST`).
- El evento debe tener el mismo entorno que la configuración.
- Si no coincide:
  - Responder `200`.
  - Registrar `provider_event_id`, `event_type`, `livemode` y entorno configurado.
  - No aplicar efectos.
  - No crear ni modificar pagos o suscripciones.
- Esto evita que eventos de test afecten producción y viceversa.

## 9. Respuestas

| Situación | HTTP | Body |
| --- | --- | --- |
| Evento aplicado | `200` | `{"received": true}` |
| Evento duplicado | `200` | `{"received": true}` |
| Evento desconocido | `200` | `{"received": true}` |
| `livemode` incorrecto | `200` | `{"received": true}` |
| Firma inválida | `400` | Error `PAYMENT_WEBHOOK_SIGNATURE_INVALID` |
| Payload inválido | `400` | Error `PAYMENT_WEBHOOK_PAYLOAD_INVALID` |
| Error transitorio | `500` | Error `PAYMENT_WEBHOOK_PROCESSING_FAILED` |

## 10. Seguridad y observabilidad

- No loguear el body completo si contiene datos sensibles.
- Loguear `provider_event_id`, `event_type`, `payment_id`, `livemode`, resultado y `error_code`.
- No loguear `checkout_token` (ni su equivalente crudo `client_secret`), llaves ni datos de tarjeta.
- Guardar el payload en `payment_events.payload` para auditoría, con acceso restringido.
- Alertar si hay firma inválida repetida, `livemode` incorrecto o fallos de procesamiento.
- Mantener el secreto de webhook por entorno; no reutilizar el de producción en test.

## 11. Pruebas

- Firma válida con fixture firmado.
- Firma inválida, ausente o body alterado.
- Evento duplicado.
- Evento fuera de orden.
- `livemode` correcto e incorrecto.
- Pago inexistente.
- Pago `SUCCEEDED` repetido.
- Pago `FAILED` seguido de `SUCCEEDED` más reciente.
- Pago `SUCCEEDED` seguido de `FAILED` viejo.
- `REVIEW` sin activación y con checkout bloqueado.
- Error de base de datos que fuerza rollback y `500`.
- Stripe CLI para flujo local.
