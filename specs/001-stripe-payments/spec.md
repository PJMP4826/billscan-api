# Especificación: Pagos y suscripciones con Stripe

- **Feature**: `001-stripe-payments`
- **Estado**: Borrador para revisión
- **Documentos relacionados**: [Decisiones](./decisions.md) · [Plan técnico](./plan.md) · [Modelo de datos](./data-model.md) · [Contratos API](./contracts/api-endpoints.md) · [Webhooks Stripe](./contracts/stripe-webhooks.md) · [Tareas](./tasks.md)

## 1. Resumen ejecutivo

BillScan incorporará planes de pago con Stripe para reemplazar el límite global de facturación por RFC por un modelo de suscripción por usuario. El MVP tendrá un plan gratuito de prueba con 3 facturas durante toda la vida de la cuenta y cuatro planes pagados mensuales con límites de facturas por periodo. Los pagos se realizarán con PaymentIntents de Stripe y la activación se confirmará por webhook, no por la respuesta del navegador.

El sistema deberá aplicar cuotas separadas para uso gratuito y uso pagado, impedir el abuso del trial gratuito mediante un claim por RFC, respetar la fecha de aniversario de compra y bloquear la facturación cuando la suscripción esté vencida. No se implementarán reembolsos automáticos en el MVP; los reembolsos y casos de revisión serán gestionados manualmente por soporte.

## 2. Alcance

### 2.1 In Scope

- Catálogo fijo de planes gratuitos y pagados, con precios y límites acordados.
- Checkout de planes pagados mediante PaymentIntent de Stripe.
- Confirmación asíncrona de pagos por webhook firmado.
- Activación, renovación manual y expiración de suscripciones.
- Cuota de facturas por usuario y periodo, separada para FREE y planes pagados.
- Regla anti-abuso de un usuario gratuito por RFC.
- Consulta de planes y estado de suscripción desde la API.
- Idempotencia de checkout, webhooks y reserva de cuota.
- Registro auditable de eventos de pago.
- Pruebas unitarias, de integración y de casos borde.

### 2.2 Out of Scope

- Reembolsos automáticos iniciados por BillScan.
- Administración de métodos de pago, tarjetas o clientes de Stripe.
- Suscripciones recurrentes de Stripe, cobro automático o reintentos de cobro.
- Upgrades, downgrades, prorrateo o cambio de plan durante un periodo activo.
- Periodos de gracia, dunning o recuperación automática de pagos fallidos.
- Cupones, descuentos, impuestos, facturación fiscal de la compra o multi-moneda.
- Múltiples perfiles fiscales simultáneos por usuario.
- Facturación de recibos con un RFC distinto sin sobrescribir el perfil fiscal actual.
- Panel administrativo de soporte.
- Reembolsos o disputas iniciados desde la API de BillScan.
- Procesamiento automático de `charge.refunded` o `charge.dispute.created`.
- Flujo de soporte para registrar la resolución de `REVIEW` o la revocación manual dentro de la API.
- Migración de usuarios o recibos existentes; se hará un reset controlado.

## 3. Actores

| Actor | Descripción |
| --- | --- |
| Usuario FREE | Usuario sin pago confirmado y todavía elegible para el trial gratuito. |
| Usuario pagado | Usuario con una suscripción pagada activa. |
| Usuario vencido | Usuario que ya pagó alguna vez, pero cuyo periodo terminó y no tiene plan activo. |
| Soporte | Persona que gestiona manualmente reembolsos, casos `REVIEW` y excepciones. |
| Stripe | Proveedor de pagos que crea PaymentIntents y envía webhooks firmados. |
| Sistema | BillScan API, dominio, base de datos y procesos internos. |

## 4. Reglas de negocio

| ID | Regla |
| --- | --- |
| BR-001 | El catálogo tendrá cinco planes: `free`, `emprendedor`, `standard`, `pro` y `plus`. |
| BR-002 | `free` permite 3 facturas durante toda la vida de la cuenta; no tiene periodo mensual ni precio. |
| BR-003 | `emprendedor` permite 10 facturas por periodo y cuesta 9,900 centavos MXN. |
| BR-004 | `standard` permite 30 facturas por periodo y cuesta 24,900 centavos MXN. |
| BR-005 | `pro` permite 80 facturas por periodo y cuesta 65,900 centavos MXN. |
| BR-006 | `plus` permite 200 facturas por periodo y cuesta 164,900 centavos MXN. |
| BR-007 | Todos los planes tienen las mismas capacidades funcionales; solo cambian el límite de facturas y la regla de RFC. |
| BR-008 | El plan `free` permite un solo RFC; los planes pagados permiten RFCs ilimitados, de uno en uno mediante sobrescritura del perfil fiscal. |
| BR-009 | No se podrán mantener varios perfiles fiscales simultáneos por usuario en el MVP. |
| BR-010 | El uso gratuito se cuenta con periodo nulo y es acumulativo durante toda la vida de la cuenta. |
| BR-011 | El uso pagado se cuenta por periodo de suscripción; nunca se mezcla con el uso gratuito ni con otro periodo pagado. |
| BR-012 | El primer pago pagado confirmado establece `first_paid_at` de forma irreversible. |
| BR-013 | Un usuario que ya pagó alguna vez no vuelve al plan gratuito, aunque su suscripción expire. |
| BR-014 | Un usuario vencido no puede subir recibos ni facturarlos; puede consultar y realizar las demás operaciones permitidas. |
| BR-015 | Un usuario con plan pagado activo no puede comprar otro plan ni cambiar de plan; solo puede renovar después de que expire su periodo. |
| BR-016 | El periodo pagado inicia en el instante exacto de confirmación del pago y dura un mes calendario en `America/Mexico_City`. |
| BR-017 | Si el periodo inicia en un día que no existe en el mes siguiente, el fin se ajusta al último día de ese mes. |
| BR-018 | Un pago solo se considera confirmado cuando Stripe lo reporta como exitoso mediante un evento válido. |
| BR-019 | Un pago en `REVIEW` no activa la suscripción, no establece `first_paid_at` y bloquea un nuevo checkout mientras permanezca en ese estado. |
| BR-020 | No se inician reembolsos automáticos ni se procesan eventos de reembolso/disputa; soporte revoca el acceso manualmente fuera de la API. |
| BR-021 | Un RFC solo puede estar reclamado por un usuario gratuito; la reclamación se crea al reservar la primera factura gratuita. |
| BR-022 | La reclamación de RFC persiste aunque el usuario pase a un plan pagado. |
| BR-023 | El uso de un plan pagado no crea ni modifica reclamaciones gratuitas. |
| BR-024 | Dos usuarios pagados pueden usar el mismo RFC. Un usuario FREE puede usar un RFC ya usado por pagados si no existe una reclamación gratuita para ese RFC. |
| BR-025 | Un usuario gratuito puede corregir su RFC antes de emitir su primera factura gratuita; después de emitirla, cambiarlo requiere un plan pagado. |
| BR-026 | El catálogo se valida al arrancar; un catálogo inválido impide iniciar el servicio. |
| BR-027 | No se aplica periodo de gracia en el MVP: al terminar el periodo pagado, la suscripción se considera vencida. |
| BR-028 | El reset inicial borra usuarios y recibos; no se migran datos existentes. |
| BR-029 | La respuesta de suscripción no incluye un objeto `rfcs`; el límite de RFC se deriva de si el plan es gratuito o pagado. |
| BR-030 | Los errores de suscripción vencida y de RFC gratuito no disponible son distintos y no deben confundirse. |
| BR-031 | El límite pagado de facturas vigente para cuota y consulta es el snapshot contratado al crear el pago y copiado a la suscripción; los cambios posteriores del catálogo no alteran periodos pagados existentes. |

## 5. Flujos

### 5.1 Compra de un plan pagado

```mermaid
sequenceDiagram
    actor U as Usuario
    participant A as API BillScan
    participant D as Dominio
    participant S as Stripe
    participant W as Webhook

    U->>A: POST /api/payments/checkout (plan_code)
    A->>D: Validar usuario, plan y elegibilidad
    alt Usuario con plan activo o plan inválido
        D-->>A: Error de negocio
        A-->>U: 4xx con error_code
    else Checkout permitido
        D->>S: Crear o reutilizar pago en el proveedor
        S-->>D: Referencia y checkout_token
        D->>A: Persistir pago PENDING
        A-->>U: 201 con checkout_token y payment_id
    end
    U->>S: Confirma el pago en el cliente
    S->>W: payment_intent.succeeded
    W->>D: Validar firma, persistir evento y activar suscripción
    D->>A: Suscripción ACTIVE y snapshot del límite del periodo
```

### 5.2 Confirmación por webhook

```mermaid
flowchart TD
    A[Webhook recibido] --> B{Firma válida}
    B -- No --> C[400 y no se procesa]
    B -- Sí --> D{Evento ya registrado}
    D -- Sí --> E[200 idempotente]
    D -- No --> F{livemode coincide}
    F -- No --> G[200, log y no se procesa]
    F -- Sí --> H[Persistir evento]
    H --> I{Tipo de evento}
    I -- succeeded --> J[Activar suscripción y fijar first_paid_at]
    I -- payment_failed --> K[Marcar pago FAILED]
    I -- canceled --> L[Marcar pago CANCELED]
    I -- REVIEW --> M[Pago REVIEW y gestión manual]
    I -- Otro --> N[200 sin efecto de negocio]
    J --> O[200]
    K --> O
    L --> O
    M --> O
    N --> O
```

### 5.3 Reserva de cuota de facturación

```mermaid
flowchart TD
    A[Solicitud de facturación] --> B{Usuario y suscripción}
    B -- Vencida --> C[SUBSCRIPTION_EXPIRED]
    B -- FREE elegible --> D{¿Tiene RFC?}
    B -- Pagada activa --> E[Resolver plan y periodo actual]
    D -- No --> F[Error de perfil fiscal requerido]
    D -- Sí --> G{¿RFC reclamado por otro FREE?}
    G -- Sí --> H[RFC_FREE_TRIAL_UNAVAILABLE]
    G -- No --> I[Reservar cuota FREE con periodo nulo]
    E --> J[Resolver RFC del perfil fiscal]
    J --> K[Reservar cuota pagada del periodo actual]
    I --> L[Crear o reutilizar claim si corresponde]
    K --> M[Confirmar reserva]
    L --> M
```

### 5.4 Ciclo de vida de suscripción

```mermaid
flowchart LR
    A[Sin suscripción] -->|Pago confirmado| B[ACTIVE]
    B -->|Fin del periodo| C[EXPIRED]
    B -->|Pago en REVIEW| B
    C -->|Pago en REVIEW| C
    C -->|Nuevo pago confirmado| B
    C -->|Intento de facturar| E[SUBSCRIPTION_EXPIRED]
    B -->|Intento de comprar otro plan| F[Rechazo por plan activo]
```

> `REVIEW` es un estado del pago, no de la suscripción. Un pago en revisión no cambia el plan ni las fechas; el usuario conserva su estado anterior.

## 6. Historias de usuario y criterios de aceptación

### US1 — Trial gratuito con límite vitalicio (Prioridad: P1)

Como usuario nuevo, quiero facturar hasta 3 recibos gratis para probar BillScan antes de pagar.

**Criterios EARS**

- **Ubiquitous**
  - `AC-US1-01` THE sistema SHALL permitir exactamente 3 facturas gratuitas por usuario durante toda la vida de la cuenta. _(FR-002, BR-002, BR-010)_
  - `AC-US1-02` THE sistema SHALL contar el uso gratuito con un periodo nulo, separado de cualquier periodo pagado. _(FR-018, BR-010, BR-011)_
- **Event-driven**
  - `AC-US1-03` WHEN un usuario FREE reserva una factura válida, THE sistema SHALL consumir una unidad de su cuota gratuita vitalicia. _(FR-017, BR-010)_
  - `AC-US1-04` WHEN un usuario FREE intenta reservar una cuarta factura, THE sistema SHALL rechazar la reserva sin crear consumo adicional. _(FR-003, BR-002)_
- **State-driven**
  - `AC-US1-05` WHILE un usuario FREE tenga menos de 3 facturas consumidas, THE sistema SHALL permitir nuevas reservas dentro de su límite. _(FR-002, BR-002)_
  - `AC-US1-06` WHILE un usuario tenga `first_paid_at` establecido, THE sistema SHALL considerarlo no elegible para el trial gratuito. _(FR-001, BR-012, BR-013)_
- **Unwanted behavior**
  - `AC-US1-07` IF un usuario sin plan pagado activo ya no es elegible para el trial, THEN THE sistema SHALL responder `SUBSCRIPTION_EXPIRED` al intentar facturar. _(FR-004, BR-013, BR-030)_
  - `AC-US1-08` IF un usuario vencido intenta subir recibos o facturarlos, THEN THE sistema SHALL bloquear la operación y permitir las demás operaciones no bloqueadas. _(FR-004, BR-014)_

### US2 — Compra de un plan pagado (Prioridad: P1)

Como usuario, quiero comprar un plan mensual para aumentar mi límite de facturación.

**Criterios EARS**

- **Ubiquitous**
  - `AC-US2-01` THE sistema SHALL exponer el catálogo de planes con código, nombre, periodicidad, precio y límite de facturas. _(FR-005, BR-001, BR-002, BR-003, BR-004, BR-005, BR-006)_
  - `AC-US2-02` THE sistema SHALL aceptar únicamente códigos de plan existentes y pagados para iniciar un checkout. _(FR-006, BR-001)_
- **Event-driven**
  - `AC-US2-03` WHEN un usuario elegible solicita checkout de un plan pagado, THE sistema SHALL crear o reutilizar un pago pendiente y devolver su `checkout_token`. _(FR-007, FR-008, FR-009)_
  - `AC-US2-04` WHEN Stripe confirma el pago, THE sistema SHALL activar el plan comprado y registrar el inicio exacto del periodo. _(FR-011, FR-012, BR-016)_
- **State-driven**
  - `AC-US2-05` WHILE un usuario tenga un plan pagado activo, THE sistema SHALL rechazar una nueva compra o cambio de plan. _(FR-015, FR-016, BR-015)_
  - `AC-US2-06` WHILE exista un pago pendiente reutilizable, THE sistema SHALL reutilizarlo en lugar de crear un duplicado. _(FR-009, BR-019)_
  - `AC-US2-10` WHILE el usuario tenga un pago en `REVIEW`, THE sistema SHALL rechazar un nuevo checkout con `PAYMENT_REVIEW_IN_PROGRESS`. _(FR-045, BR-019)_
- **Unwanted behavior**
  - `AC-US2-07` IF el plan solicitado no existe en el catálogo, THEN THE sistema SHALL responder 500 cuando falte en el catálogo interno y 422 cuando la solicitud sea inválida. _(FR-006, BR-026)_
  - `AC-US2-08` IF Stripe rechaza definitivamente la creación del pago, THEN THE sistema SHALL marcar el pago como fallido y no activar la suscripción. _(FR-010, BR-018)_
  - `AC-US2-09` IF la creación del pago falla de forma ambigua, THEN THE sistema SHALL conservar el pago en estado pendiente para reintento o conciliación. _(FR-010, BR-018)_

### US3 — Ciclo de vida y expiración (Prioridad: P1)

Como usuario pagado, quiero que mi plan dure un mes desde mi compra y que mi acceso se actualice correctamente.

**Criterios EARS**

- **Ubiquitous**
  - `AC-US3-01` THE sistema SHALL calcular el fin del periodo usando el instante exacto de confirmación del pago y la zona `America/Mexico_City`. _(FR-012, BR-016)_
  - `AC-US3-02` THE sistema SHALL ajustar el fin de periodo al último día del mes cuando el día de aniversario no exista. _(FR-012, BR-017)_
- **Event-driven**
  - `AC-US3-03` WHEN el periodo pagado termina, THE sistema SHALL marcar la suscripción como `EXPIRED` y revocar la facturación. _(FR-014, BR-013, BR-014)_
  - `AC-US3-04` WHEN un usuario vencido compra y confirma un nuevo plan, THE sistema SHALL abrir un nuevo periodo desde el nuevo pago. _(FR-011, FR-012, BR-015)_
- **State-driven**
  - `AC-US3-05` WHILE la suscripción esté `ACTIVE`, THE sistema SHALL permitir facturar hasta el límite del plan. _(FR-022, BR-003, BR-004, BR-005, BR-006)_
  - `AC-US3-06` WHILE la suscripción esté `EXPIRED`, THE sistema SHALL impedir subir recibos y facturarlos. _(FR-004, BR-014)_
- **Unwanted behavior**
  - `AC-US3-07` IF un usuario con pago previo intenta volver al plan FREE, THEN THE sistema SHALL impedirlo y mantenerlo como vencido. _(FR-004, BR-013)_
  - `AC-US3-08` IF un usuario con plan activo intenta comprar otro plan, THEN THE sistema SHALL rechazar la operación sin modificar su plan. _(FR-015, FR-016, BR-015)_

### US4 — Cuota de facturas correcta y atómica (Prioridad: P1)

Como negocio, quiero que cada factura consuma exactamente una unidad del periodo correcto, incluso con solicitudes concurrentes.

**Criterios EARS**

- **Ubiquitous**
  - `AC-US4-01` THE sistema SHALL reservar la cuota de forma atómica y transaccional antes de encolar una factura. _(FR-017, BR-010, BR-011)_
  - `AC-US4-02` THE sistema SHALL identificar el consumo por usuario, periodo y recibo. _(FR-017, BR-010, BR-011)_
- **Event-driven**
  - `AC-US4-03` WHEN se reintenta la misma factura, THE sistema SHALL reutilizar la reserva existente sin consumir otra unidad. _(FR-019, BR-010)_
  - `AC-US4-04` WHEN una factura falla y se libera su reserva, THE sistema SHALL permitir reutilizar esa unidad. _(FR-020, BR-010)_
- **State-driven**
  - `AC-US4-05` WHILE el usuario esté en FREE, THE sistema SHALL contar solo reservas y consumos con periodo nulo. _(FR-018, FR-021, BR-010, BR-011)_
  - `AC-US4-06` WHILE el usuario esté en un plan pagado, THE sistema SHALL contar solo reservas y consumos del periodo actual. _(FR-018, FR-021, BR-011)_
- **Unwanted behavior**
  - `AC-US4-07` IF dos solicitudes concurrentes compiten por la última unidad, THEN THE sistema SHALL permitir solo una reserva y rechazar la otra. _(FR-017, FR-022)_
  - `AC-US4-08` IF el límite del plan se alcanza, THEN THE sistema SHALL rechazar la reserva sin afectar el recibo ni crear consumo. _(FR-022, BR-003, BR-004, BR-005, BR-006)_

### US5 — Anti-abuso de RFC gratuito (Prioridad: P1)

Como negocio, quiero impedir que varias cuentas gratuitas consuman el trial usando el mismo RFC.

**Criterios EARS**

- **Ubiquitous**
  - `AC-US5-01` THE sistema SHALL mantener como máximo una reclamación gratuita por RFC. _(FR-023, BR-021)_
  - `AC-US5-02` THE sistema SHALL validar la reclamación al guardar datos fiscales y al reservar la primera factura gratuita. _(FR-024, FR-025, BR-021)_
- **Event-driven**
  - `AC-US5-03` WHEN un usuario FREE reserva su primera factura, THE sistema SHALL crear la reclamación de su RFC dentro de la misma transacción de cuota. _(FR-023, FR-025, BR-021)_
  - `AC-US5-04` WHEN un usuario FREE cambia de RFC antes de su primera factura, THE sistema SHALL permitir la corrección. _(FR-028, BR-025)_
- **State-driven**
  - `AC-US5-05` WHILE una reclamación gratuita exista para un RFC, THE sistema SHALL impedir que otro usuario FREE use ese RFC. _(FR-023, FR-024, FR-025, BR-021)_
  - `AC-US5-06` WHILE un usuario pase a un plan pagado, THE sistema SHALL conservar su reclamación gratuita. _(FR-026, BR-022)_
- **Unwanted behavior**
  - `AC-US5-07` IF un usuario FREE intenta facturar con un RFC reclamado por otro usuario FREE, THEN THE sistema SHALL responder `RFC_FREE_TRIAL_UNAVAILABLE` con 409 y `requires_subscription: true`. _(FR-029, BR-021, BR-030)_
  - `AC-US5-08` IF un usuario FREE intenta cambiar su RFC después de su primera factura gratuita, THEN THE sistema SHALL exigir un plan pagado. _(FR-028, BR-025)_
- **Optional**
  - `WHERE` el usuario tenga un plan pagado, THE sistema SHALL permitir usar cualquier RFC sin crear reclamaciones gratuitas. _(FR-027, BR-008, BR-023)_
  - `WHERE` dos usuarios tengan planes pagados, THE sistema SHALL permitir que compartan el mismo RFC. _(FR-027, BR-024)_
  - `WHERE` un usuario FREE use un RFC ya usado por usuarios pagados y no exista reclamación gratuita, THE sistema SHALL permitir el uso gratuito. _(FR-027, BR-024)_

### US6 — Visibilidad de planes y suscripción (Prioridad: P2)

Como usuario, quiero consultar mi plan, estado, fechas y consumo para saber cuánto me queda.

**Criterios EARS**

- **Ubiquitous**
  - `AC-US6-01` THE sistema SHALL exponer los planes disponibles con periodicidad y precio cuando aplique. _(FR-030, FR-005)_
  - `AC-US6-02` THE sistema SHALL exponer el plan actual, estado de suscripción, fechas y límites de facturación. _(FR-031, BR-029)_
- **Event-driven**
  - `AC-US6-03` WHEN el usuario consulta su suscripción en FREE, THE sistema SHALL devolver `current_period_start` y `current_period_end` nulos. _(FR-032, BR-010)_
  - `AC-US6-04` WHEN el usuario consulta su suscripción vencida, THE sistema SHALL devolver `plan: null`, estado `EXPIRED` con `plan_code` y `limits` vacío. _(FR-033, BR-013)_
- **State-driven**
  - `WHILE` el usuario tenga un plan pagado activo, THE sistema SHALL devolver el inicio y fin del periodo actual. _(FR-031, BR-011)_
- **Unwanted behavior**
  - `IF` el usuario no existe o no está autenticado, THEN THE sistema SHALL responder con el error de autenticación o recurso correspondiente. _(FR-031)_
  - `IF` la respuesta se construye para cualquier plan, THEN THE sistema SHALL omitir el objeto `rfcs`. _(FR-034, BR-029)_

### US7 — Confirmación segura de pagos (Prioridad: P1)

Como negocio, quiero que solo los eventos válidos y no duplicados de Stripe activen planes.

**Criterios EARS**

- **Ubiquitous**
  - `AC-US7-01` THE sistema SHALL validar la firma de Stripe antes de procesar cualquier evento. _(FR-036, NFR-001)_
  - `AC-US7-02` THE sistema SHALL persistir cada evento con un identificador único de proveedor. _(FR-038, BR-012)_
- **Event-driven**
  - `AC-US7-03` WHEN llega un evento duplicado, THE sistema SHALL responder 200 sin repetir efectos de negocio. _(FR-037, NFR-002)_
  - `AC-US7-04` WHEN llega `payment_intent.succeeded`, THE sistema SHALL activar la suscripción, fijar `first_paid_at` si corresponde y copiar el límite contratado del pago a la suscripción. _(FR-039, FR-049, BR-012, BR-018, BR-031)_
  - `AC-US7-05` WHEN llega `payment_intent.payment_failed`, THE sistema SHALL marcar el pago como fallido sin activar la suscripción. _(FR-040, BR-018)_
  - `AC-US7-06` WHEN llega `payment_intent.canceled`, THE sistema SHALL marcar el pago como cancelado sin activar la suscripción. _(FR-041, BR-018)_
- **State-driven**
  - `WHILE` un evento tenga un `livemode` distinto al configurado, THE sistema SHALL responder 200, registrar el incidente y no aplicar efectos. _(FR-042, BR-013)_
- **Unwanted behavior**
  - `IF` la firma es inválida o falta, THEN THE sistema SHALL responder 400 y no persistir el evento. _(FR-036, NFR-001)_
  - `IF` llega un evento desconocido, THEN THE sistema SHALL responder 200 sin efecto de negocio. _(FR-043)_
  - `IF` llega un evento fuera de orden, THEN THE sistema SHALL evitar retroceder un pago desde un estado terminal. _(FR-044, BR-012)_
  - `IF` un pago entra en `REVIEW`, THEN THE sistema SHALL no activar la suscripción, SHALL no establecer `first_paid_at` y SHALL bloquear un nuevo checkout. _(FR-045, BR-019)_
  - `IF` se solicita un reembolso automático, THEN THE sistema SHALL no iniciarlo en el MVP. _(FR-046, BR-020)_
  - `IF` llega `charge.refunded` o `charge.dispute.created`, THEN THE sistema SHALL responder 200, registrar el evento como ignorado y no revocar el acceso automáticamente. _(FR-046, BR-020)_

## 7. Requisitos funcionales

| ID | Requisito | Historia |
| --- | --- | --- |
| FR-001 | Determinar elegibilidad gratuita por ausencia de `first_paid_at`. | US1 |
| FR-002 | Permitir hasta 3 facturas gratuitas vitalicias por usuario. | US1 |
| FR-003 | Rechazar la cuarta factura gratuita. | US1 |
| FR-004 | Rechazar facturación y subida de recibos cuando el usuario vencido no sea elegible para FREE. | US1, US3 |
| FR-005 | Exponer catálogo con código, nombre, periodicidad, precio y límite. | US2, US6 |
| FR-006 | Validar el plan solicitado y distinguir catálogo faltante (500) de request inválido (422). | US2 |
| FR-007 | Crear o reutilizar PaymentIntent para checkout válido. | US2 |
| FR-008 | Devolver `checkout_token` y `payment_id` sin exponer secretos. | US2 |
| FR-009 | Reutilizar pagos pendientes compatibles y evitar duplicados. | US2 |
| FR-010 | Marcar fallo definitivo solo ante error definitivo; conservar pendiente ante ambigüedad. | US2 |
| FR-011 | Activar plan solo con pago confirmado. | US2, US3 |
| FR-012 | Calcular periodo mensual por aniversario exacto con clamp de fin de mes. | US2, US3 |
| FR-013 | Establecer `first_paid_at` en la primera activación pagada. | US1, US2 |
| FR-014 | Marcar suscripción `EXPIRED` al terminar el periodo. | US3 |
| FR-015 | Rechazar compra de otro plan con suscripción activa. | US2, US3 |
| FR-016 | No implementar upgrades, downgrades ni prorrateo. | US2, US3 |
| FR-017 | Reservar cuota de forma atómica y transaccional. | US1, US4 |
| FR-018 | Separar cuota FREE (periodo nulo) de cuota pagada (periodo actual). | US1, US4 |
| FR-019 | Hacer idempotente la reserva por recibo. | US4 |
| FR-020 | Liberar reservas fallidas sin consumir cuota. | US4 |
| FR-021 | Impedir mezcla de consumos entre FREE y periodos pagados. | US4 |
| FR-022 | Rechazar reservas que excedan el límite del plan. | US3, US4 |
| FR-023 | Crear y consultar reclamaciones gratuitas por RFC. | US5 |
| FR-024 | Validar claim al guardar datos fiscales. | US5 |
| FR-025 | Validar claim al reservar la primera factura gratuita y crearlo en la misma transacción. | US5 |
| FR-026 | Conservar claims al pasar a plan pagado. | US5 |
| FR-027 | No crear claims por uso pagado y permitir RFC compartido entre pagados. | US5 |
| FR-028 | Permitir cambio de RFC gratuito solo antes de la primera factura gratuita. | US5 |
| FR-029 | Responder `RFC_FREE_TRIAL_UNAVAILABLE` con 409 y `requires_subscription: true`. | US5 |
| FR-030 | Exponer `GET /api/plans`. | US6 |
| FR-031 | Exponer `GET /api/subscription` con plan, estado, fechas y límites. | US6 |
| FR-032 | Devolver fechas nulas para FREE. | US6 |
| FR-033 | Devolver respuesta de expirado con `plan: null`, `status: EXPIRED`, `plan_code` y `limits: {}`. | US6 |
| FR-034 | Omitir `rfcs` en la respuesta de suscripción. | US6 |
| FR-035 | Exponer descripción y features comerciales en `GET /api/plans`; omitir features de la respuesta de suscripción. | US6 |
| FR-036 | Validar firma de webhooks Stripe. | US7 |
| FR-037 | Hacer idempotente el procesamiento por `provider_event_id`. | US7 |
| FR-038 | Persistir eventos antes de aplicar efectos. | US7 |
| FR-039 | Procesar `payment_intent.succeeded`. | US7 |
| FR-040 | Procesar `payment_intent.payment_failed`. | US7 |
| FR-041 | Procesar `payment_intent.canceled`. | US7 |
| FR-042 | Ignorar con 200 y log los eventos con `livemode` distinto. | US7 |
| FR-043 | Ignorar con 200 los eventos desconocidos. | US7 |
| FR-044 | Evitar retrocesos de estado terminal por eventos fuera de orden. | US7 |
| FR-045 | Mantener `REVIEW` sin activación, sin `first_paid_at` y con bloqueo de nuevo checkout. | US7 |
| FR-046 | No iniciar reembolsos automáticos ni procesar eventos de reembolso/disputa en el MVP. | US7 |
| FR-047 | Registrar auditoría de eventos, pagos y activaciones. | US7 |
| FR-048 | Mantener fuera de la API la resolución de `REVIEW` y la revocación manual de soporte. | US7 |
| FR-049 | Persistir el límite de facturas contratado en el pago y en la suscripción, y usarlo para la cuota y la consulta de planes pagados. | US2, US3, US4, US6 |

## 8. Requisitos no funcionales

| ID | Requisito medible |
| --- | --- |
| NFR-001 | El 100% de los webhooks debe validar firma; los inválidos responden 400 y no se persisten. |
| NFR-002 | El procesamiento idempotente debe garantizar cero activaciones duplicadas y cero consumos duplicados por el mismo evento o recibo. |
| NFR-003 | La activación de pago y la copia del límite contratado a la suscripción deben ser atómicas: o se confirman ambas o ninguna. |
| NFR-004 | El endpoint de webhook debe responder 200 en p95 menor o igual a 1 segundo para eventos válidos, excluyendo demoras externas no controladas. |
| NFR-005 | El checkout debe responder en p95 menor o igual a 3 segundos en condiciones normales de Stripe. |
| NFR-006 | No se registrarán `checkout_token`, llaves de Stripe, tokens de autenticación ni datos completos de tarjeta. |
| NFR-007 | La versión del SDK de Stripe debe estar fijada en `17.2.0` para el MVP. |
| NFR-008 | Todas las fechas de negocio se calcularán en `America/Mexico_City` y se expondrán en ISO 8601 con zona. |
| NFR-009 | Los logs de pago y webhook incluirán `payment_id`, `provider_event_id`, tipo de evento, resultado y código de error, sin PII innecesaria. |
| NFR-010 | Las pruebas deben cubrir dominio, cuota, claims, checkout, webhooks, expiración, concurrencia y errores de Stripe. |
| NFR-011 | Los endpoints existentes no deben cambiar su contrato salvo los cambios explícitos de cuota y suscripción. |
| NFR-012 | La migración debe poder aplicarse y revertirse con Alembic sin pérdida de datos fuera del reset acordado. |
| NFR-013 | Un catálogo inválido o incompleto debe impedir el arranque del servicio con un error claro. |
| NFR-014 | Los eventos fuera de orden no deben dejar un pago en un estado inconsistente ni reactivar una suscripción cancelada. |
| NFR-015 | La solución debe mantener el enfoque actual de SQL explícito y transacciones controladas, sin introducir un ORM o capa innecesaria. |

## 9. Criterios de aceptación transversales

- El sistema no debe permitir facturar sin una suscripción válida o trial elegible.
- El sistema no debe permitir que un usuario vencido vuelva a FREE.
- El sistema no debe mezclar cuotas gratuitas y pagadas.
- El sistema no debe activar un plan por la sola respuesta del navegador.
- El sistema no debe activar dos veces un plan por reintentos de webhook.
- El sistema no debe permitir dos usuarios FREE con el mismo RFC.
- El sistema no debe crear claims por uso pagado.
- El sistema no debe exponer `rfcs` ni features en la respuesta de suscripción.
- El sistema no debe iniciar reembolsos automáticos ni procesar eventos de reembolso/disputa para revocar acceso.
- El sistema no debe permitir un nuevo checkout mientras exista un pago en `REVIEW`.
- El sistema debe dejar rastro auditable de eventos y transiciones.

## 10. Clarificaciones resueltas

- Soporte revoca el acceso manualmente en el MVP; no se implementa revocación automática por reembolso o disputa.
- La resolución de `REVIEW` y el reembolso manual no se implementan en la API ni se modelan en el sistema en esta fase.
- El uso pagado no crea claims y un usuario FREE puede usar un RFC ya usado por pagados si no existe un claim gratuito.
- No se aplica periodo de gracia.
- El checkout se bloquea mientras exista un pago en `REVIEW`.

No hay clarificaciones pendientes.
