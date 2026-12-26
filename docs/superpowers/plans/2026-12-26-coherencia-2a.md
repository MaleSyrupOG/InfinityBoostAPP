# Coherencia funcional 2A Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Corregir las siete incoherencias funcionales sin impacto en dinero que más se notan (1, 2, 3, 6, 7, 9 y 12 del [diseño](../specs/2026-12-25-coherencia-funcional-design.md)).

**Architecture:** Cada corrección empieza con una prueba que reproduce el fallo. Las de la web usan la batería simulada de Playwright. La del contador de boosters se resuelve en un único punto del backend, la máquina de estados, más una migración que rellena el histórico.

**Tech Stack:** React 19, react-router 7, TanStack Query, Playwright 1.59; FastAPI, SQLAlchemy asíncrono, Alembic, pytest.

## Global Constraints

- Rama `codex/entorno-local-aislado`, solo en local. Sin push ni PR.
- Un commit por tarea, en inglés.
- No se cambian importes, tarifas ni reglas de pago: eso es el plan 2C.
- Web: `npx tsc --noEmit -p .` y `npx playwright test --config playwright.mock.config.ts` desde `frontend/`.
- Backend: `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test [ruta]` desde la raíz. Usa una base desechable y no toca la demo.
- Líneas base del 2026-12-26: 220 pruebas simuladas y 883 de backend.

---

### Task 1: El inicio de sesión del pedido personalizado y la página 404

**Files:**
- Create: `frontend/src/utils/discordLogin.ts`, `frontend/src/pages/NotFound.tsx`
- Modify: `frontend/src/components/Layout.tsx:15-70`, `frontend/src/pages/CustomOrderForm.tsx:129`, `frontend/src/App.tsx` (ruta `*` dentro de `<Route path="/" element={<Layout />}>`)
- Test: `frontend/tests/not-found.spec.ts`

**Interfaces:**
- Produces: `loginWithDiscord(): Promise<void>`, con el cuerpo actual de `handleLogin` de `Layout`. No usa estado de React, así que es una función y no un hook

- [x] **Step 1:** Prueba que falla. Sin sesión, `/no-such-page` muestra el encabezado «Page not found» y un enlace «Back to home» hacia `/`. En `/services`, tras abrir el pedido personalizado, «Login to Continue» no deja la aplicación en `/login`.
- [x] **Step 2:** Ejecutarla y comprobar que falla porque no existe el encabezado.
- [x] **Step 3:** Mover `DISCORD_CLIENT_ID`, `localDemo`, `isLoginConfigured` y `handleLogin` a `utils/discordLogin.ts`, junto con el aviso de configuración. `Layout` y `CustomOrderForm` llaman a `loginWithDiscord`.
- [x] **Step 4:** `NotFound`: `h1` «Page not found», una frase y enlaces a `/` y `/services`, con `<SEO noIndex />`. Añadir `<Route path="*" element={<NotFound />} />` como última ruta pública.
- [x] **Step 5:** Tipos, batería completa y commit `fix: send guests to the real login and show a not-found page`.

### Task 2: Reclamos inventados en el catálogo

**Files:**
- Modify: `frontend/src/components/ServiceCard.tsx:41-46,67,100-103,116-119`
- Test: `frontend/tests/service-filters.spec.ts`

- [x] **Step 1:** Prueba que falla: con el catálogo simulado cargado, la página no contiene `/Trending|spots left|Best Seller/`. El identificador de al menos un servicio simulado debe empezar por un carácter que hoy genera etiqueta.
- [x] **Step 2:** Comprobar que falla.
- [x] **Step 3:** Borrar `getScarcityBadge` y sus dos usos.
- [x] **Step 4:** Tipos, batería y commit `fix: remove invented scarcity labels from service cards`.

### Task 3: Textos que contradicen las reglas

**Files:**
- Modify: `frontend/src/utils/boostSteps.ts:7`, `frontend/src/pages/admin/tabs/AdvertiserPaysTab.tsx:793-794`
- Test: `frontend/tests/copy.spec.ts`

- [x] **Step 1:** Prueba que falla: la descripción de `waiting_completion` en `BOOST_STEPS` es «Ready to be marked complete».
- [x] **Step 2:** Cambiar la descripción. En `AdvertiserPaysTab`, sustituir los pasos 2 y 3 por uno: «Ask them to confirm it in their Advertiser Dashboard, under Payments, with code `{generatedPaymentCode}`». El bot no tiene `/confirm-payment`.
- [x] **Step 3:** `grep -rn "confirm-payment" frontend/src` solo debe devolver rutas de API. Tipos, batería y commit `fix: align step and payout instructions with what the app allows`.

### Task 4: «My Orders» del anunciante distingue vacío, filtro y error

**Files:**
- Create: `frontend/src/components/ui/QueryError.tsx` (adelantado desde la tarea 5: el error de esta página es el mismo bloque)
- Modify: `frontend/src/pages/advertiser/MyOrdersPage.tsx:24-58`
- Test: `frontend/tests/advertiser-orders.spec.ts`

- [x] **Step 1:** Pruebas que fallan, con `GET **/advertiser/orders*` simulado: (a) lista vacía con filtro `completed` muestra «No orders match this filter» y un botón «Clear filter»; (b) respuesta 500 muestra «We couldn't load your orders» y «Try again»; (c) lista vacía sin filtro conserva el texto actual.
- [x] **Step 2:** Comprobar que (a) y (b) fallan.
- [x] **Step 3:** Leer `isError` y `refetch` de `useQuery` y ramificar en ese orden: cargando, error, vacío con filtro, vacío sin filtro, tabla.
- [x] **Step 4:** Tipos, batería y commit `fix: tell advertisers apart an empty list, an empty filter and an error`.

### Task 5: Un error no es «sin datos» en administración

**Files:**
- Reuse: `frontend/src/components/ui/QueryError.tsx`, creado en la tarea 4
- Modify: `frontend/src/pages/admin/tabs/AuditLogTab.tsx:109,216-228`, `TransactionsTab.tsx:117,172-184`, `StatsTab.tsx:7-25`
- Test: `frontend/tests/admin-errors.spec.ts`

**Interfaces:**
- Consumes: `<QueryError error onRetry what retrying? />`. Con estado HTTP 403 muestra «You don't have permission to view {what}.» sin botón. En otro caso, «We couldn't load {what}.» y «Try again».

- [x] **Step 1:** Pruebas que fallan: con 403 en la consulta principal de cada pestaña aparece el mensaje de permiso y no «No audit logs found»; con 500 aparece «Try again» y, al pulsarlo con la respuesta ya correcta, se ve la tabla.
- [x] **Step 2:** Comprobar que fallan.
- [x] **Step 4:** En cada pestaña, leer `isError`, `error` y `refetch` y pintar `QueryError` en lugar de la tabla o las tarjetas.
- [x] **Step 5:** Tipos, batería y commit `fix: show admin load failures instead of an empty table`.

### Task 6: El contador de pedidos completados del booster

**Files:**
- Create: `backend/app/services/booster_stats.py`, `backend/alembic/versions/051_backfill_total_completed.py`, `backend/tests/test_total_completed.py`
- Modify: `backend/app/services/state_machine.py` (final de `execute_status_transition`), `backend/app/services/assembly_service.py:149-152`

**Interfaces:**
- Produces: `async def refresh_completed_counts(db: AsyncSession, order: Order) -> None`. Recalcula `User.total_completed` de cada booster del pedido como el número de pedidos `COMPLETED` en los que participa (fila `OrderBooster` en estado `ACCEPTED`, `ACTIVE` o `COMPLETED`, o `Order.booster_id`). Se excluye también `INVITED`: el recuento se hace justo antes de que la liquidación pase esas plazas a `DECLINED`.

- [x] **Step 1:** Pruebas que fallan: (a) al completar un pedido individual, `total_completed` del booster pasa de 0 a 1; (b) al completar un pedido de cuatro, sube para los cuatro; (c) un booster reasignado antes de completar no suma; (d) una anulación de administrador que fuerza `COMPLETED` también suma (la versión inicial pedía descontar al salir de `COMPLETED`, pero ese estado es terminal incluso para administradores, así que no hay salida que probar); (e) `GET /orders/booster/performance` devuelve el total real.
- [x] **Step 2:** Comprobar que fallan con `engine.sh test tests/test_total_completed.py`.
- [x] **Step 3:** Escribir `refresh_completed_counts`: `await db.flush()`, reunir los boosters del pedido y un `UPDATE users SET total_completed = (subconsulta de recuento)` para ellos. Es idempotente.
- [x] **Step 4:** Llamarlo al final de `execute_status_transition` cuando el estado nuevo es `COMPLETED`, y en `assembly_service` cuando el equipo completa. `assembly_service` devuelve el pedido sin confirmar: comprobar en su llamador que la llamada queda dentro de la misma transacción.
- [x] **Step 5:** Migración 051 con el mismo recuento para todos los usuarios y `downgrade` vacío con comentario: el dato anterior era siempre 0.
- [x] **Step 6:** `engine.sh test` completo. Commit `fix: keep the booster's completed-order count in step with real orders`.
- [x] **Step 7:** Aplicar a la demo con `engine.sh up` y comprobar que Performance del booster de `WOW-0019` deja de decir «No Performance Data Yet» y que la demo conserva 20 pedidos.

### Task 7: Verificación

- [ ] **Step 1:** Tipos de pruebas como en `ci.yml`, compilación, auditoría y batería simulada completa.
- [ ] **Step 2:** Pruebas con API real en el proyecto desechable `ib-verify`, tres tandas, con la demo parada y encendida de nuevo al terminar.
- [ ] **Step 3:** Informe al usuario con cada cambio visible.

## Resultado de la verificación (2026-12-26)

Tareas 1 a 6 hechas, un commit por tarea: `e0d2067`, `085a240`, `e0efa08`, `69913a8`, `a5393fa`, `910b47c`.

- Tipos de la app y de las pruebas (como CI): 0 errores.
- `npm run build`: correcto. `npm audit --omit=dev --audit-level=high`: 0 vulnerabilidades.
- Batería simulada: 236 pasan (223 antes del plan).
- Backend: 890 pasan (883 antes del plan).
- Demo local: migración `051_backfill_total_completed` aplicada, 20 pedidos y 8 usuarios conservados, los cuatro boosters de prueba pasan a 2, 2, 1 y 1 pedidos completados y Performance deja de mostrar «No Performance Data Yet».
- Las tres tandas con API real no se repitieron en local para no parar la demo otra vez: las ejecuta el CI de GitHub en cada push de la rama. En `085a240` pasaron los 11 trabajos; el resultado de `910b47c` debe leerse en GitHub Actions.

Cambios respecto al plan: `QueryError` se creó en la tarea 4, la tarea 5 corrigió además la barra superior de administración (mostraba ceros cuando su consulta fallaba) y la tarea 6 cuenta plazas `ACCEPTED`, `ACTIVE` y `COMPLETED` y solo recuenta al entrar en `COMPLETED`, que es un estado terminal.

Pendientes anotados en `docs/superpowers/specs/2026-12-26-coherencia-bot-design.md` (W1 a W3) y siguiente bloque: coherencia y sincronización con el bot de Discord.
