# Sincronización 3A: un solo roll para la web y Discord Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que un roll se abra, se tire, se cierre y se acepte con las mismas reglas y el mismo estado se haga desde la web o desde Discord. Implementa las decisiones D1 y D2 del [diseño](../specs/2026-12-26-coherencia-bot-design.md) (hallazgos S1, S15, S16 y la parte de S17 que afecta al roll).

**Architecture:** Las reglas viven en el backend, en dos servicios (`roll_service` y `assignment_service`) que usan por igual las rutas web (`routers/orders`) y las del bot (`routers/bot.py`). El plazo del roll se guarda en el pedido (`roll_ends_at`) y lo cierra una tarea de fondo del backend. Cada cambio avisa a los dos lados: a la web con el mensaje WebSocket `rolling_update` y al bot con un webhook que lleva el estado completo del roll. El bot deja de guardar estado propio del roll: pinta el embed con una función pura a partir de ese estado. El ganador de un pedido individual queda invitado y el ticket se abre cuando acepta.

**Tech Stack:** FastAPI, SQLAlchemy asíncrono, pytest 9 y pytest-asyncio 1.3 (backend); discord.py 2.7.1, aiohttp 3.14.5 y pytest (bot); React 19 y Playwright (sin cambios de código, solo verificación).

## Global Constraints

- Se trabaja solo en la rama `codex/entorno-local-aislado`. Sin PR a `main`. Cada commit se sube a `origin/codex/entorno-local-aislado` cuando sus comprobaciones pasan.
- Un commit por tarea. Mensajes en inglés, en imperativo, explicando el porqué, y terminados con las dos líneas de atribución (`Co-Authored-By` y `Claude-Session`) de la sesión que ejecuta la tarea, no con las que aparecen escritas en los pasos de commit.
- Las etiquetas de los enum de PostgreSQL van en mayúsculas (`'COMPLETED'`, `'ACCEPTED'`, `'ACTIVE'`). La cabeza de Alembic es `051_backfill_total_completed` y este plan no añade migraciones: `roll_ends_at` ya existe y no se crea ninguna columna.
- Pruebas de backend, dentro del contenedor de comprobaciones, desde la raíz del repo en PowerShell:
  `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test [argumentos de pytest]` (por ejemplo `tests/test_roll_web.py`; sin `-q`, que `local/manage.py` ya añade: con dos no se imprime el recuento). Línea base: 899 pasan (890 más las 9 de las tareas 1 y 2).
- Pruebas del bot: `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot [argumentos de pytest]`. El comando se crea en la tarea 3.
- Comprobaciones de la web, desde `frontend/` en Git Bash: `npx tsc --noEmit -p .` y `npx playwright test --config playwright.mock.config.ts --workers=7 --reporter=line` (hoy pasan 236).
- Nunca se ejecuta `local/manage.py check` ni se define `IB_DISPOSABLE_DEMO` sobre la demo del dueño (sí en el CI y en la copia desechable `ib-verify`, con la demo parada), nunca se ejecuta `Probar-InfinityBOT.cmd` y nunca se leen archivos `.env`.
- Los textos que ve el usuario del producto siguen en inglés, como hoy.
- Lo que no forma parte de D1 y D2 no cambia: los rolls de equipo siguen entrando en montaje y las respuestas de la API solo ganan campos.
- Las tareas 3 y 4 se suben por separado. Las tareas 5 a 8 llevan un commit cada una y se suben juntas, porque entre medias un ganador que rechaza o caduca no se vería en Discord. La demo no se actualiza hasta terminar la 8.

## Correcciones tras la revisión (2026-12-26)

El plan se contrastó con el código antes de ejecutarlo: 14 lectores (uno por tarea y lado, más contratos, decisiones, concurrencia, infraestructura y Discord) y un segundo lector por cada uno. Quedaron 119 hallazgos confirmados y 1 descartado; muchos describen el mismo problema. **Esta sección manda sobre el texto de las tareas.** Los recuentos de pruebas de los pasos son orientativos.

### Respuestas del dueño (2026-12-26)

- Acepta las decisiones 1 (una ronda nueva borra las tiradas anteriores), 2 (la caducidad individual es solo del backend), 5 (el backend cierra también los rolls de equipo) y 6 (el mensaje no se borra con ganador pendiente).
- Decisión 3: un roll que vence sin tiradas se cierra y el pedido se vuelve a anunciar.
- Decisión 8: en la demo el roll individual dura 60 segundos; el valor por defecto sigue siendo 10.
- El recorrido final puede hacerse en su demo con un pedido de prueba (`WOW-0021`, ya creado).
- El bot de la demo (`local/offline_bot.py`) abre también los rolls individuales, como el bot real. Entra en la tarea 6, cuando el backend ya cierra los vencidos.
- **Asignar a mano con un roll abierto cierra el roll sin ganador** (hallazgo S2): se borran las tiradas, el pedido pasa a `in_progress` con el booster elegido y el mensaje de Discord dice que está asignado. Vale para la web y para `/admin assign`. Entra en la tarea 6. El hallazgo S3 (`/admin assign` no crea la fila de participación) va aparte y también está hecho: ver «Estado de ejecución».

### Estado de ejecución

- **Tarea 3 hecha** (`8d9c26d`): 19 pruebas del bot, acción `test-bot` y trabajo `bot-tests` en el CI.
- **Tarea 4 hecha** (`14d0cd1`): 926 pruebas de backend y 33 del bot. Diferencias con el texto de las tareas que las siguientes deben tener en cuenta:
  - la plaza del ganador sale de `roll_service.lead_slot(db, order, booster_id, invited=...)`, que reutiliza la fila anterior; `close_roll` la usa en vez del bloque del plan;
  - `reset_round` borra también `roll_ends_at` y se llama en las dos rutas que abren un roll, en la anulación de administrador y en los dos `PATCH` que llevan a `rolling`;
  - `test_web_solo_roll_reaches_discord` se llama `test_web_roll_reaches_discord` y cubre también equipos;
  - las pruebas de `sync_roll` en `bot/tests/test_check_orders.py` usan atributos que quita la tarea 6 y se reescriben allí.
- **Tarea 5 hecha** (en el commit que añade esta entrada): 962 pruebas de backend y 67 del bot. Diferencias con el texto de las tareas que las siguientes deben tener en cuenta:
  - `roll_service.pending_invitation()` sustituye a `pending_invitations(db, orders)`: devuelve dos columnas para un `select` sobre `Order`, así salen de la misma consulta;
  - `accept_assignment` confirma la transacción antes de avisar al bot. El bot escribe el ticket en ese pedido antes de contestar, y con la transacción abierta los dos se esperan. Las rutas de la tarea 8 conservan ese orden;
  - en `BoosterCog` ya existen `_pending_winners`, `accepted_orders`, `_accepting`, `_cleanup_tasks`, `_delete_later(messages)` y `_finish_roll_message(order_number, embed)`, que edita el mensaje del roll y lo borra a los 20 s. No existen `_delete_roll_message_later` ni `cleanup_messages(keep_main)`;
  - `announce_assignment_accepted` devuelve `False` mientras el ticket no está abierto y el webhook responde entonces 503. `accepted_orders` solo guarda pedidos ya atendidos;
  - `follow_pending_winners` hace la parte `in_progress` de C1(c) y cierra el mensaje de un pedido cancelado o dado a otro booster. Devolver a la cola un `confirmed` sin booster queda para la tarea 8;
  - `handle_roll_winner` no abre nunca el ticket de un pedido individual. Sin servidor de Discord o sin cog sigue respondiendo 500: nadie repite ese aviso y la tarea 7 quita el manejador.
- **Tarea 6 hecha** (en el commit que añade esta entrada): 1022 pruebas de backend y 132 del bot. Diferencias con el texto de las tareas que las siguientes deben tener en cuenta:
  - `roll_state` devuelve 11 claves, no 10: `booster` (`{discord_id, username}` o nulo) es quien tiene el pedido. Sin `winner`, lo asignó un administrador. `winner` solo se rellena mientras el pedido sigue siendo del ganador;
  - `sync_roll(number, order=None)` se conserva: lee la ronda y la muestra, abierta o cerrada. Es la base de `catch_up_rounds` (C1), así que la tarea 7 no la sustituye por `publish_open_round`. Devuelve `False` si hay que volver a leer, y `apply_roll_state` devuelve `False` si no pudo mostrar un cierre: el webhook responde entonces 503;
  - tras un reinicio, `_left_open` guarda los pedidos que el canal ofrecía hasta que su ronda se lee y se muestra. Mientras tanto no se vuelven a anunciar;
  - `apply_roll_state` vuelve a leer la ronda cuando le llega un cierre sin ganador ni booster: un aviso tardío cerraría la ronda siguiente;
  - `handle_roll_winner` ya llama a `sync_roll`: hay una sola forma de cerrar en Discord. El líder de un equipo recibe ticket y mensajes solo si el pedido sigue `confirmed`;
  - `reset_round`, el cambio de estado y la plaza de una asignación a mano con el roll abierto están en `roll_service.assign_over_roll`, que usan las tres rutas. `PATCH` con `rolling` y un booster a la vez responde 409;
  - un pedido en `rolling` sin plazo recibe el de `start-roll` (5 minutos) en la siguiente pasada del cierre;
  - los textos que piden aceptar llevan el tiempo que queda (`countdown`), no «30 minutos»: el bot puede escribirlos bastante después del cierre. `build_pending_dm_embed(order)` lo toma de `order["invitation_expires_at"]`;
  - `local/bot_check.py` ya envía las rondas por `handle_roll_state`.
- **Tarea 7 hecha** (en el commit que añade esta entrada): 1046 pruebas de backend y 146 del bot. Diferencias con el texto de las tareas que las siguientes deben tener en cuenta:
  - `apply_roll_state` vuelve a leer la ronda con cualquier cierre, también con ganador o booster: un aviso tardío cerraría la ronda siguiente. Una prueba que envía un cierre da la misma respuesta a `get_order_rolls`;
  - no existe `publish_open_round`: `handle_roll_started` llama a `sync_roll` y responde 503 si la ronda no se pudo leer o mostrar;
  - desaparecen la ruta `/webhook/roll-winner`, `handle_roll_winner`, `notify_bot_roll_winner` y la acción `roll` de `team-update`, que sin acción responde 400;
  - las dos rutas `end-roll` avisan con `announce_roll_closed_by_request`: encola el aviso al bot, no convierte en error un aviso web que falla y cierra la transacción antes de esperar al bot. Usa `announce_closed_roll`, y esta `notify_web_pending_acceptance`, que por eso se conserva;
  - `RollClosure` ya no tiene `pending_acceptance` ni `invitation_expires_at`: salen de `roll_state`. `OrderRollView` se construye con `(bot, order, state)` y no guarda quién tiró: lo dice la ronda;
  - el límite de peticiones del bot no cuenta las que traen su clave;
  - en el paso 4 de la tarea 9, `sync_roll` y `notify_web_pending_acceptance` aparecen a propósito.
- **Tarea 8 hecha** (en el commit que añade esta entrada): 1107 pruebas de backend y 192 del bot. Diferencias con el texto de la tarea:
  - las rutas web y las del bot comparten `answer_assignment` (`routers/orders/booster.py`): mismas reglas, mismo orden de confirmación y mismos avisos;
  - `refuse_unfit_booster` decide a quién se puede asignar a mano en las tres rutas, y `/admin assign` enseña el motivo que da la API (`SharedAPIClient.assign_booster`);
  - **un pedido individual que arranca a mano no deja respuestas pendientes** (`end_invitations`, desde S3 `roll_service.hand_over`): al asignar desde Discord, o al pasar el pedido a `in_progress` desde la web, la plaza del ganador queda activa si el pedido es suyo y rechazada si es de otro (desde S3, reasignada). Sin esto, el ganador haría el pedido con la plaza rechazada y nadie podría pagarle;
  - un pedido ya empezado no se puede rechazar;
  - el mensaje «Roll Won: N» se busca por su título, no por el pedido: el de la ronda siguiente no se toca. Los mensajes directos se buscan en el historial del ganador;
  - al arrancar, el bot lee también los «Roll Won» del canal (`_left_waiting`) y cierra los que ya no esperan a nadie. No abre tickets de esos pedidos;
  - las dos pruebas `test_a_new_round_after_a_decline` no se añaden: `test_roll_service.py` ya cubre la regla.
- **S3 hecho** (en el commit que añade esta entrada, aprobado por el dueño el 2026-12-26): 1167 pruebas de backend y 193 del bot. `/admin assign` registra la participación igual que la web:
  - `roll_service.hand_over` deja en un pedido individual una sola plaza que se pueda pagar, la de su booster. La usan las tres rutas que lo asignan o lo arrancan a mano y `settle_completion`;
  - sustituir a un booster desde Discord sigue permitido. Su plaza pasa a `REASSIGNED`, y el nuevo empieza por el primer paso y con el tiempo de entrega entero. El pedido sigue `in_progress`; en la web vuelve a `confirmed`;
  - nombrar al booster que ya tiene el pedido no cambia nada;
  - no se cambia el booster de un pedido terminado o cancelado, ni el de uno con un pago manual registrado. Lo segundo vale también para la asignación y la reasignación web (`refuse_if_paid`), y la reasignación rechaza ya una cuenta suspendida;
  - `GET /bot/orders/{número}/boosters` no devuelve a quien rechazó ni a quien fue sustituido: `/payout-export` repartía el oro también con ellos. El resto de R2 sigue en el plan de dinero;
  - `/booster track` bloquea el pedido, como la web. Sin eso, un paso del booster sustituido que llegase a la vez se escribiría sobre el primer paso del nuevo;
  - **los pedidos que Discord asignó antes** reciben su plaza al completarse, sin migración: se corrige el pedido cuando se liquida, con la fila bloqueada, y los terminados no se tocan. Si ya hay un pago manual registrado no se crea la plaza y el resto se sigue pagando a mano. Si Discord había sustituido a un booster, cobra quien tiene el pedido y no el anterior;
  - si un administrador devuelve a `pending` un pedido con ganador pendiente, rechazar o dejar caducar también lo suelta. El bot vuelve a mirar ese pedido cuando se confirma, aunque el aviso se pierda;
  - **queda para el plan 3C** (ya pasaba antes): `/admin assign` no cierra el ticket del booster sustituido ni le avisa, y repetido con el mismo booster abre otro ticket y vuelve a escribir a los dos.
- **Tarea 9, el ejemplo del dueño** (en el commit que añade esta entrada). Dos pruebas nuevas, que el CI ejecuta con la API real:
  - `local/bot_check.py` (`check_solo_discord`, trabajo `local`): una tirada hecha con el botón de Discord llega por WebSocket a una sesión web abierta y está en su API; la tirada de la web sale en el mensaje del canal; la primera tirada fija el plazo y el backend no cierra antes; el ganador acepta con el botón del mensaje directo y el ticket se abre una vez. Los avisos del backend llegan a `local/offline_bot.py`, que solo los cuenta: la prueba lee cada ronda de la API y se la da al mismo manejador con las claves de un aviso. El contenido de los avisos reales no se comprueba de extremo a extremo;
  - `frontend/local-tests/roll-sync.spec.ts` (etiqueta `@roll`, trabajo `roll`): dos navegadores, cierre en su plazo, rechazo, ronda nueva y aceptación, sin recargar. No tira «como Discord»: haría falta la clave del bot o una ruta local que la usara por el navegador. Esa mitad la cubre la prueba anterior;
  - `@roll` tiene su propio entorno: hace unas 160 peticiones en menos de un minuto y `@team` unas 215, y la API admite 300 por dirección;
  - `bot_check.py` usa los objetos simulados de `bot/tests/fakes.py`, montados en el contenedor del bot de `local/compose.yaml`;
  - **comprobadas con la API real** el 2026-12-26 en una copia desechable, con rondas de 10 s: `@roll` pasa en 38 s, `check` completo en 15 s, y `@payout` y `@team` siguen pasando, sin respuestas 429 ni 500. El dueño hizo ese día el recorrido web en su demo con `WOW-0022` (cuatro tiradas, cierre, rechazo, segunda ronda y aceptación);
  - **sin verificar**: el Discord real. Los botones, el canal, los mensajes directos y el ticket son simulados en todas las pruebas.
- **Pendiente del dueño, visto en la tarea 8** (los dos puntos quedan resueltos con S3):
  - S3 pesa más que antes. Rechazar es ahora normal y deja una plaza rechazada. Si después `/admin assign` nombra a otro booster, este no tiene plaza (Booster Pays no lo lista) y el pago manual se niega porque el pedido ya tiene plazas: no se le puede pagar por el pedido. Le pasa también a quien rechazó y luego es nombrado desde Discord. Reactivar su plaza sin decidir S3 pagaría a dos boosters si el pedido ya tenía otro activo;
  - si un administrador devuelve a `pending` un pedido con ganador pendiente, la caducidad cierra la plaza y el pedido conserva a ese booster.

### Todas las tareas

- **C1. El bot se pone al día solo.** Los webhooks son el camino rápido y el estado del backend es la verdad. `check_orders_task` (cada 15 s) repasa: (a) un roll que el bot muestra abierto y ya no está en `rolling`: pide su estado y, si está cerrado con ganador o sin tiradas, lo aplica; (b) una vez por arranque del bot, los pedidos con `pending_acceptance` y los equipos con líder y sin ticket, y solo si el mensaje del canal sigue titulado «Order Available: N»; (c) `_pending_winners` (pedido → id de Discord): cuando deja de estar pendiente, `in_progress` abre el ticket y `confirmed` sin booster lo devuelve a la cola. No abre tickets de pedidos que este proceso no vio pendientes.
- **C2. Un aviso que el bot no puede atender responde 503** (servidor de Discord o cog no disponibles), no 200. `notify_bot_assignment` reintenta el aviso `accepted` hasta 3 veces con espera corta ante error de conexión, de tiempo o 5xx; el resto no reintenta porque lo cubre C1.
- **C3. Orden de bloqueo:** primero el pedido y después la plaza, en aceptar, rechazar y caducar. Los bucles recogen ids simples antes de empezar y vuelven a leer cada fila; no usan objetos del ORM después de un `rollback`.
- **C4. `local/` también cuenta.** `local/bot_check.py` (lo ejecuta el CI) y `local/offline_bot.py` se actualizan en el mismo commit que cambia lo que usan.

### Tarea 3

- Las pruebas del bot no van dentro de la imagen: `tests/` y `pytest.ini` en `bot/.dockerignore` y montados en solo lectura en `local/checks.yaml`, como el backend.
- `local/windows.ps1` admite `test-bot`.
- Se añaden pruebas de `OrderRollView.handle_roll` (primera tirada) y del `sync_roll` real, que las tareas siguientes cambian.
- Las pruebas no esperan con `asyncio.sleep` (está sustituido): esperan la tarea o usan `REAL_SLEEP`.

### Tarea 4

- `reset_round` se adelanta aquí desde la tarea 8 (paso 8), en las dos rutas que abren un roll, con sus pruebas. Sin él, una ronda reabierta no aplica el plazo corto.
- `SOLO_ROLL_SECONDS: "${IB_SOLO_ROLL_SECONDS:-60}"` en `local/compose.yaml`; el CI define 10.
- El anuncio público de una tirada se envía con `allowed_mentions` vacío: lleva texto libre del booster.

### Tarea 5

- `was_invited` se lee antes de activar la plaza y solo entonces se avisa al bot: una reasignación desde la web no abre otro ticket.
- `open_accepted_order` no escribe al cliente: ya lo hace el aviso `Booster Assigned` del backend, y se le menciona en el ticket.
- `pending_acceptance` e `invitation_expires_at` salen de la misma consulta que el pedido. `PATCH /bot/orders/{n}` a `in_progress` de un pedido individual sin `booster_discord_id` y con la plaza `INVITED` (o sin booster) responde 409.
- Los dos avisos nuevos tienen prueba propia de destinatario, ruta y claves.

### Tarea 6

- `GET /bot/orders/{n}/rolls` devuelve ya aquí el estado completo (lo necesita C1); la tarea 7 solo cambia quién lo envía.
- El cuerpo del bucle va en `run_roll_expiry(db)`, con prueba; la tarea de fondo solo espera y la llama. El aviso al bot no bloquea el cierre de los demás rolls.
- Un cierre por plazo avisa a cliente y ganador igual que un cierre por ruta (`order_update`).
- `bot/webhook_server.py` conserva `handle_assignment_update` y su ruta. Una prueba construye la aplicación y comprueba la lista de rutas.
- `test_find_roll_message_scans_the_orders_channel` se reescribe con el renderizador nuevo. Las pruebas de «una sola vez» dan respuesta a `get_order` para llegar a la segunda llamada, y hay prueba de un cierre sin vista en memoria.
- La lista de tiradas se recorta a 1.024 caracteres. El mensaje «Roll Expired» se borra con los demás. Si el ganador tiene cerrados los mensajes directos, se le menciona en el canal.
- El cierre retira la vista dentro de `_publish_lock`; ningún estado abierto se pinta después de uno cerrado, y se ignora el que trae menos tiradas con el mismo plazo.
- `local/offline_bot.py` deja de cerrar rolls.

### Tarea 7

- Los imports se amplían, no se sustituyen: `routers/bot.py` conserva `pending_invitation` y `webhook_server.py` conserva `handle_assignment_update`.
- `test_web_solo_roll_reaches_discord` se elimina: su regla queda cubierta por la prueba nueva. La prueba del aviso al ganador se parametriza por las dos rutas.
- El commit incluye las pruebas borradas y las editadas de tareas anteriores.

### Tarea 8

- Caducar suelta el pedido solo si sigue `CONFIRMED` y su booster es el invitado; si no, marca la plaza y no avisa.
- Las rutas del bot rechazan una cuenta suspendida, como la web.
- `release_assignment` usa `_delete_later`, no toca el mensaje si el pedido ya tiene una ronda nueva y siempre lo quita de `posted_orders`.
- Los botones del mensaje directo se desactivan cuando la decisión llega por otro lado, y un botón tardío explica que la asignación caducó.
- La prueba del cliente inyecta la sesión por el constructor real. Hay prueba de que el webhook admite `declined` y `expired`.

### Tarea 9

- El ejemplo del dueño se prueba en `frontend/local-tests/roll-sync.spec.ts` (dos sesiones; se espera el mensaje `rolling_update` del WebSocket, no el sondeo) y en un escenario individual de `local/bot_check.py` contra la API real. Los dos corren en el CI.
- El recorrido con el Discord real no tiene lanzador hoy (`Probar-InfinityBOT.cmd` no arranca webhooks ni tareas): queda como **no verificado** y se dice así.
- La demo no tiene ningún control para abrir un roll individual: se abre con `POST /orders/{id}/start-roll` desde la sesión de administrador.

## Reparto de tareas

Las tareas 1 y 2 ya están hechas y subidas (commit `1b3c15f`, CI en verde). Este plan se apoya en sus interfaces:

```python
# backend/app/websocket.py
STAFF_ROLES = frozenset({"admin", "booster", "advertiser"})
async def connect(self, websocket, user_id: str | None = None, roles: Iterable[str] = (), account_id=None) -> None
async def broadcast(self, message: dict, audience: Iterable[str] = STAFF_ROLES, skip: Iterable[WebSocket] = ()) -> None
async def send_personal(self, message: dict, user_id) -> Set[WebSocket]   # id de Discord o UUID interno; devuelve las conexiones alcanzadas
```

### Task 1: Los avisos generales llegan a quien está conectado (hecha)

`broadcast()` recorría solo las conexiones anónimas, que nunca existen, así que `rolling_update`, `order_update` y `new_order` no llegaban a ningún navegador (hallazgo S13). El gestor guarda ahora los roles de cada conexión y un aviso general llega a administradores, boosters y anunciantes conectados; los clientes solo reciben lo que va dirigido a ellos y la alerta de SLA va solo a administradores. Pruebas en `backend/tests/test_websocket_manager.py`.

### Task 2: Un aviso personal admite el id de Discord o el id interno (hecha)

Las conexiones se guardan por id de Discord y varios avisos se enviaban con el UUID interno, así que se perdían (hallazgo S14). `send_personal` acepta cualquiera de los dos sin consultar la base de datos, y un cambio de pedido llega una sola vez a cada conexión. Mismas pruebas y mismo commit que la tarea 1.

Falta una prueba de punta a punta en el navegador (un roll de un booster aparece en la sesión de otro sin recargar): entra en la verificación de la tarea 9.

`{"type": "rolling_update", "data": {"order_id", "order_number"}}` es la señal que la web ya atiende (`frontend/src/hooks/useWebSocket.ts:157-164` invalida las consultas del roll), así que este plan no toca el frontend.

| Tarea | Qué deja hecho |
|---|---|
| 3 | Arnés de pruebas del bot y trabajo de CI |
| 4 | Una sola función para tirar (`add_roll`) y plazo del roll individual guardado en el pedido |
| 5 | Una sola función para cerrar (`close_roll`): el ganador individual queda invitado también desde Discord, y el ticket se abre al aceptar |
| 6 | El backend cierra los rolls vencidos y el bot deja su temporizador |
| 7 | Cada tirada y cada cierre llegan a Discord con el estado completo |
| 8 | Aceptar o rechazar desde la web o desde Discord, con caducidad y vuelta a la cola anunciadas |
| 9 | Verificación |

Cambios respecto al reparto inicial, todos para que cada commit deje los dos lados coherentes:

- La tarea 4 incluye un puente: al fijar el plazo de 10 s en el pedido individual, la tirada hecha en la web tiene que llegar ya a Discord y el temporizador del bot tiene que seguir `roll_ends_at`. Si no, una tirada web dejaría el roll vencido y sin cerrar hasta la tarea 6. El puente reutiliza el aviso `team-update` que hoy solo se envía en pedidos de equipo. La tarea 7 lo sustituye por el estado completo.
- La tarea 5 adelanta de la tarea 8 el aviso de «aceptado» al bot. Sin él, al dejar de abrir el ticket en el cierre del roll no lo abriría nadie.
- La función pura que pinta el embed nace en la tarea 6, que es la primera que necesita pintar un cierre que el bot no ha pedido. La tarea 7 la extiende a todas las tiradas.
- Las tareas 5 y 8 incluyen lo mínimo del hallazgo S4: la 5 reutiliza la plaza de quien ya rechazó si vuelve a ganar y la 8 borra las tiradas viejas al abrir una ronda nueva. Con D1, rechazar o dejar caducar es un camino normal también en Discord, y sin ese mínimo la segunda ronda rechaza a quien ya tiró o falla por la restricción `uq_order_booster`. Ver «Dudas y supuestos».

---


### Task 3: Arnés de pruebas del bot

El bot no tiene ninguna prueba. Esta tarea no cambia su comportamiento: crea el arnés, lo ejecuta en un contenedor desechable igual que el backend y fija con pruebas lo que el bot hace hoy en el roll, para que las tareas 4 a 8 tengan algo que poner en rojo.

**Comando de pruebas del bot** (PowerShell, raíz del repositorio; los argumentos de pytest son relativos a `bot/`): `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot [args]`. Lo crea el Step 2: la acción nueva `test-bot` de `local/manage.py` construye la imagen del bot en el proyecto desechable `infinityboost-checks` y ejecuta `python -m pytest -p no:cacheprovider --tb=short -q [args]` dentro. No usa red, base de datos ni Discord, y no toca el proyecto `infinityboost-local` de la demo. No debe lanzarse a la vez que las pruebas de backend: las dos acciones terminan con `compose down` del mismo proyecto.

**Files:**
- Create: `bot/pytest.ini`, `bot/tests/__init__.py`, `bot/tests/fakes.py`, `bot/tests/conftest.py`, `bot/tests/test_roll_view.py`, `bot/tests/test_check_orders.py`
- Modify: `bot/requirements.in` (dos líneas nuevas), `bot/requirements.txt` (regenerado), `local/checks.yaml:26-48` (servicio nuevo tras `test`), `local/manage.py:68-69,96-104` (acción `test-bot`), `.github/workflows/ci.yml:112-117` (trabajo nuevo tras `backend-tests`)

**Interfaces:**
- Consumes: `cogs.tickets.OrderRollView` (`bot/cogs/tickets.py:513-849`), `cogs.tickets.BoosterCog` (`bot/cogs/tickets.py:853-1049,1242-1432`), `config.Config` (`bot/config.py:11-51`).
- Produces (nombres fijos para las tareas 4 a 8):
  - `tests/fakes.py`: `FakeAPI` (`calls`, `responses`, `called(name)`), `FakeMessage(embed=None, view=None, content=None, author=None)` (`edits`, `deleted`, `embeds`, `embed`, `view`, `content`, `author`), `FakeChannel(id=1, name="channel", category_id=None)` (`sent`, `send`, `history`, `mention`, `delete`, `set_permissions`), `FakeRole(id, name="role")`, `FakeMember(id, name="Booster", role_ids=(), dm_error=None)` (`dms`, `send`), `FakeGuild(channels=(), members=(), roles=())` (`add_channel`, `add_member`, `get_channel`, `get_member`, `fetch_member`, `get_role`, `default_role`, `me`, `created`, `create_text_channel`), `FakeBot(api, guild)` (`shared_api`, `user`, `cogs`, `views`, `users`, `get_guild`, `get_cog`, `fetch_user`, `add_view`, `wait_until_ready`), y las funciones `embed_fields(embed) -> dict[str, str]`, `forbidden() -> discord.Forbidden`, `not_found() -> discord.NotFound`.
  - `tests/conftest.py`: fixtures `fake_api`, `orders_channel` (id 10), `booster_member` (id 111, «Ana», rol 50), `customer_member` (id 222, «Customer»), `fake_guild` (id 1, con el canal de pedidos, la categoría de tickets 20, los dos miembros y los roles 40 y 50), `fake_bot`, `make_order(**overrides) -> dict`, `booster_cog`, `make_roll_view(order) -> OrderRollView`; y dos fixtures automáticas: `bot_config` (fija `Config.GUILD_ID=1`, `ORDER_CHANNEL_ID=10`, `TICKET_CATEGORY_ID=20`, `WFPAYMENT_CATEGORY_ID=30`, `ADMIN_ROLE_ID=40`, `BOOSTER_ROLE_ID=50`, `FRONTEND_URL="https://app.test"`, `OG_BASE_URL="https://og.test"`) y `no_sleep` (todo `asyncio.sleep` vuelve al instante y devuelve la lista de esperas pedidas; el original queda en `tests.conftest.REAL_SLEEP`).
  - Un temporizador armado con `asyncio.create_task(...)` se dispara en cuanto la prueba cede el control, porque `no_sleep` no espera. Las pruebas que no quieran ese efecto sustituyen el método que arma (como hace `test_solo_timer_is_ten_seconds_whatever_the_order_says`).

- [ ] **Step 1: Dependencias de prueba fijadas como en el backend.** El backend fija `pytest` y `pytest-asyncio` en su `requirements.in` (`backend/requirements.in:26-27`) y los compila con hashes en `requirements.txt`; el bot sigue el mismo camino para que la imagen del contenedor de pruebas los traiga y el trabajo `python-audit` de CI (`.github/workflows/ci.yml:91-110`) los audite. Añadir al final de `bot/requirements.in`:

```
pytest==9.0.3
pytest-asyncio==1.3.0
```

Regenerar con el comando que figura en la cabecera de `bot/requirements.txt:2`, en Git Bash desde `bot/`:

```bash
cd bot
uv pip compile --no-python-downloads --python 3.12 --python-platform x86_64-unknown-linux-gnu --generate-hashes --no-emit-index-url --no-emit-trusted-host -o requirements.txt requirements.in
git diff -- requirements.txt | grep -E '^[-+][a-z]'
cd ..
```

Resultado esperado del `grep`: solo líneas `+` (ninguna `-`) con `pytest==9.0.3`, `pytest-asyncio==1.3.0` y sus dependencias (`iniconfig`, `packaging`, `pluggy`, `pygments`). Si aparece una línea `-`, uv ha movido una versión ya fijada: deshacer con `git checkout -- bot/requirements.txt` desde la raíz y repetir añadiendo esa versión exacta a `requirements.in`.

- [ ] **Step 2: Contenedor desechable y acción `test-bot`.** Añadir a `local/checks.yaml`, después del servicio `test` (línea 48) y antes de `networks:`:

```yaml
  bot-test:
    # Pure unit tests: no database, no Redis, no Discord. The image is rebuilt
    # on every run, so it always holds the current bot/ (bot/.dockerignore
    # keeps any .env out of it).
    build: ../bot
    image: ib-local-bot-checks:dev
    environment:
      PYTHONDONTWRITEBYTECODE: "1"
    command: ["python", "-m", "pytest", "-p", "no:cacheprovider", "--tb=short", "-q"]
```

En `local/manage.py`, sustituir las líneas 68-69:

```python
    if action not in ("up", "status", "logs", "check", "test", "down", "config"):
        raise SystemExit("Uso: python local/manage.py up|status|logs|check|test|down|config")
```

por:

```python
    if action not in ("up", "status", "logs", "check", "test", "test-bot", "down", "config"):
        raise SystemExit("Uso: python local/manage.py up|status|logs|check|test|test-bot|down|config")
```

y sustituir las líneas 96-104:

```python
    elif action == "down":
        compose("down")
    else:
        try:
            compose("build", "test", tests=True)
            compose("run", "--rm", "-T", "test", "python", "-m", "pytest",
                    "-p", "no:cacheprovider", "--tb=short", "-q", *rest, tests=True)
        finally:
            compose("down", tests=True)
```

por:

```python
    elif action == "down":
        compose("down")
    elif action == "test-bot":
        try:
            compose("build", "bot-test", tests=True)
            compose("run", "--rm", "-T", "--no-deps", "bot-test", "python", "-m", "pytest",
                    "-p", "no:cacheprovider", "--tb=short", "-q", *rest, tests=True)
        finally:
            compose("down", tests=True)
    else:
        try:
            compose("build", "test", tests=True)
            compose("run", "--rm", "-T", "test", "python", "-m", "pytest",
                    "-p", "no:cacheprovider", "--tb=short", "-q", *rest, tests=True)
        finally:
            compose("down", tests=True)
```

Crear `bot/pytest.ini`:

```ini
[pytest]
asyncio_mode = auto
asyncio_default_fixture_loop_scope = function
asyncio_default_test_loop_scope = function
testpaths = tests
python_files = test_*.py
python_functions = test_*
```

Cada prueba tiene su propio bucle de eventos (el backend usa uno por sesión porque comparte el motor de base de datos, `backend/pyproject.toml:1-4`; aquí no hay nada que compartir).

- [ ] **Step 3: Dobles de Discord y fixtures.** Crear `bot/tests/__init__.py` vacío. Crear `bot/tests/fakes.py`:

```python
"""Small stand-ins for the Discord objects and the API client the cogs touch.

They record what the bot did (messages sent, embeds edited, channels created,
API calls) so a test can assert on it. Nothing here opens a connection.
"""
from __future__ import annotations

import itertools
from types import SimpleNamespace

import discord

_message_ids = itertools.count(5001)
_channel_ids = itertools.count(9001)


def embed_fields(embed: discord.Embed) -> dict[str, str]:
    """Field name -> value, in the order the embed shows them."""
    return {field.name: field.value for field in embed.fields}


def forbidden() -> discord.Forbidden:
    """What discord.py raises when a member has DMs closed."""
    return discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Cannot send messages to this user")


def not_found() -> discord.NotFound:
    """What discord.py raises when a member or user does not exist."""
    return discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Member")


class FakeAPI:
    """Stands in for shared_api.SharedAPI.

    Every method is async, records its call and returns the canned answer
    stored under its name in ``responses`` (a value, or a callable that
    receives the same arguments).
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.responses: dict[str, object] = {"list_orders": [], "update_order": True}

    def called(self, name: str) -> list[tuple[tuple, dict]]:
        return [(args, kwargs) for called_name, args, kwargs in self.calls if called_name == name]

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        async def method(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            answer = self.responses.get(name)
            return answer(*args, **kwargs) if callable(answer) else answer

        method.__name__ = name
        return method


class FakeMessage:
    def __init__(self, embed=None, view=None, content=None, author=None) -> None:
        self.id = next(_message_ids)
        self.content = content
        self.embeds = [embed] if embed is not None else []
        self.view = view
        self.author = author
        self.edits: list[dict] = []
        self.deleted = False

    @property
    def embed(self):
        return self.embeds[0] if self.embeds else None

    async def edit(self, **kwargs) -> "FakeMessage":
        self.edits.append(kwargs)
        if "embed" in kwargs:
            self.embeds = [kwargs["embed"]] if kwargs["embed"] is not None else []
        if "view" in kwargs:
            self.view = kwargs["view"]
        if "content" in kwargs:
            self.content = kwargs["content"]
        return self

    async def delete(self, **kwargs) -> None:
        self.deleted = True


class FakeChannel:
    """A text channel; with ``text_channels`` it also passes for a category."""

    def __init__(self, id: int = 1, name: str = "channel", category_id: int | None = None) -> None:
        self.id = id
        self.name = name
        self.category_id = category_id
        self.mention = f"<#{id}>"
        self.me = None  # set by FakeGuild.add_channel: the author of what the bot sends here
        self.sent: list[FakeMessage] = []
        self.deleted = False
        self.permissions: list[tuple[object, dict]] = []
        self.text_channels: list[FakeChannel] = []
        self.overwrites: dict = {}

    async def send(self, content=None, **kwargs) -> FakeMessage:
        message = FakeMessage(
            embed=kwargs.get("embed"), view=kwargs.get("view"), content=content, author=self.me,
        )
        self.sent.append(message)
        return message

    async def history(self, limit: int | None = 100):
        visible = [message for message in reversed(self.sent) if not message.deleted]
        for message in visible[:limit]:
            yield message

    async def delete(self, reason=None) -> None:
        self.deleted = True

    async def set_permissions(self, target, **kwargs) -> None:
        self.permissions.append((target, kwargs))


class FakeRole:
    def __init__(self, id: int, name: str = "role") -> None:
        self.id = id
        self.name = name
        self.mention = f"<@&{id}>"


class FakeMember:
    """A guild member or a plain user: both only need an id, a name and DMs here."""

    def __init__(self, id: int, name: str = "Booster", role_ids=(), dm_error: Exception | None = None) -> None:
        self.id = id
        self.name = name
        self.display_name = name
        self.mention = f"<@{id}>"
        self.roles = [FakeRole(role_id) for role_id in role_ids]
        self.guild_permissions = SimpleNamespace(administrator=False)
        self.dms: list[dict] = []
        self.dm_error = dm_error

    async def send(self, content=None, **kwargs) -> FakeMessage:
        if self.dm_error is not None:
            raise self.dm_error
        self.dms.append({"content": content, **kwargs})
        return FakeMessage(embed=kwargs.get("embed"), view=kwargs.get("view"), content=content)


class FakeGuild:
    def __init__(self, channels=(), members=(), roles=(), id: int = 1, name: str = "Test Guild") -> None:
        self.id = id
        self.name = name
        self.default_role = FakeRole(id, "@everyone")
        self.me = FakeMember(999, "InfinityBot")
        self.channels: dict[int, FakeChannel] = {}
        self.members: dict[int, FakeMember] = {}
        self.roles: dict[int, FakeRole] = {role.id: role for role in roles}
        self.created: list[dict] = []
        for channel in channels:
            self.add_channel(channel)
        for member in members:
            self.add_member(member)

    def add_channel(self, channel: FakeChannel) -> FakeChannel:
        channel.me = self.me
        self.channels[channel.id] = channel
        return channel

    def add_member(self, member: FakeMember) -> FakeMember:
        self.members[member.id] = member
        return member

    def get_channel(self, channel_id: int):
        channel = self.channels.get(channel_id)
        return None if channel is None or channel.deleted else channel

    def get_member(self, member_id: int):
        return self.members.get(member_id)

    async def fetch_member(self, member_id: int) -> FakeMember:
        member = self.members.get(member_id)
        if member is None:
            raise not_found()
        return member

    def get_role(self, role_id: int):
        return self.roles.get(role_id)

    async def create_text_channel(self, **kwargs) -> FakeChannel:
        channel = FakeChannel(
            id=next(_channel_ids),
            name=kwargs.get("name", "channel"),
            category_id=getattr(kwargs.get("category"), "id", None),
        )
        self.add_channel(channel)
        self.created.append({**kwargs, "channel": channel})
        return channel


class FakeBot:
    def __init__(self, api: FakeAPI, guild: FakeGuild) -> None:
        self.shared_api = api
        self.guild = guild
        self.user = guild.me
        self.cogs: dict[str, object] = {}
        self.views: list = []
        self.users: dict[int, FakeMember] = {}

    def get_guild(self, guild_id: int):
        return self.guild if guild_id == self.guild.id else None

    def get_channel(self, channel_id: int):
        return self.guild.get_channel(channel_id)

    def get_cog(self, name: str):
        return self.cogs.get(name)

    async def fetch_user(self, user_id: int) -> FakeMember:
        user = self.users.get(user_id) or self.guild.members.get(user_id)
        if user is None:
            raise not_found()
        return user

    def add_view(self, view, **kwargs) -> None:
        self.views.append(view)

    async def wait_until_ready(self) -> None:
        return None
```

Crear `bot/tests/conftest.py`:

```python
"""Fixtures for the bot tests: a real cog and a real roll view over fake Discord objects."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

BOT_DIR = Path(__file__).resolve().parents[1]
if str(BOT_DIR) not in sys.path:
    sys.path.insert(0, str(BOT_DIR))

# config.Config reads the environment once, at import. Harmless values only.
os.environ.setdefault("FRONTEND_URL", "https://app.test")
os.environ.setdefault("OG_BASE_URL", "https://og.test")

from discord.ext import tasks  # noqa: E402

from cogs import tickets  # noqa: E402
from config import Config  # noqa: E402
from tests.fakes import (  # noqa: E402
    FakeAPI, FakeBot, FakeChannel, FakeGuild, FakeMember, FakeMessage, FakeRole,
)

REAL_SLEEP = asyncio.sleep

CONFIG_VALUES = {
    "GUILD_ID": 1,
    "ORDER_CHANNEL_ID": 10,
    "TICKET_CATEGORY_ID": 20,
    "WFPAYMENT_CATEGORY_ID": 30,
    "ADMIN_ROLE_ID": 40,
    "BOOSTER_ROLE_ID": 50,
    "FRONTEND_URL": "https://app.test",
    "OG_BASE_URL": "https://og.test",
}


@pytest.fixture(autouse=True)
def bot_config(monkeypatch):
    """Config values are class attributes read at import: pin them for every test."""
    for name, value in CONFIG_VALUES.items():
        monkeypatch.setattr(Config, name, value)
    return CONFIG_VALUES


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """The bot pauses 20-60 s in several paths. Return at once and record what was asked."""
    delays: list[float] = []

    async def instant(delay, *args, **kwargs):
        delays.append(delay)
        await REAL_SLEEP(0)

    monkeypatch.setattr(asyncio, "sleep", instant)
    return delays


@pytest.fixture
def fake_api() -> FakeAPI:
    return FakeAPI()


@pytest.fixture
def orders_channel() -> FakeChannel:
    return FakeChannel(id=CONFIG_VALUES["ORDER_CHANNEL_ID"], name="orders")


@pytest.fixture
def booster_member() -> FakeMember:
    return FakeMember(111, "Ana", role_ids=(CONFIG_VALUES["BOOSTER_ROLE_ID"],))


@pytest.fixture
def customer_member() -> FakeMember:
    return FakeMember(222, "Customer")


@pytest.fixture
def fake_guild(orders_channel, booster_member, customer_member) -> FakeGuild:
    return FakeGuild(
        channels=(orders_channel, FakeChannel(id=CONFIG_VALUES["TICKET_CATEGORY_ID"], name="Tickets")),
        members=(booster_member, customer_member),
        roles=(
            FakeRole(CONFIG_VALUES["ADMIN_ROLE_ID"], "Admin"),
            FakeRole(CONFIG_VALUES["BOOSTER_ROLE_ID"], "Booster"),
        ),
        id=CONFIG_VALUES["GUILD_ID"],
    )


@pytest.fixture
def fake_bot(fake_api, fake_guild) -> FakeBot:
    return FakeBot(fake_api, fake_guild)


@pytest.fixture
def make_order():
    """A solo order as the bot API lists it (GET /bot/orders), open for rolling by default."""
    def build(**overrides) -> dict:
        order = {
            "id": "00000000-0000-0000-0000-000000000001",
            "order_number": "WOW-0001",
            "status": "rolling",
            "service_name": "Mythic+ 10",
            "region": "eu",
            "total_gold": 100000,
            "gold_paid": 100000,
            "character_name": "Thrall",
            "character_realm": "Draenor",
            "customer_discord_id": "222",
            "booster_id": None,
            "booster_discord_id": None,
            "discord_channel_id": None,
            "required_boosters": 1,
            "booster_earnings": 65000,
            "roll_ends_at": None,
        }
        order.update(overrides)
        return order
    return build


@pytest.fixture
def booster_cog(fake_bot, monkeypatch):
    """A real BoosterCog. Its __init__ starts three tasks.loop (tickets.py:861-863):
    Loop.start is neutralised so nothing polls in the background; a test runs one
    pass with ``await cog.check_orders_task.coro(cog)``."""
    monkeypatch.setattr(tasks.Loop, "start", lambda self, *args, **kwargs: None)
    cog = tickets.BoosterCog(fake_bot)
    fake_bot.cogs["BoosterCog"] = cog
    return cog


@pytest.fixture
def make_roll_view(fake_bot, booster_cog):
    """A real OrderRollView. discord.ui.View needs a running loop, so call this
    inside an async test, never at import or in a sync test."""
    def build(order: dict):
        view = tickets.OrderRollView(fake_bot, order, booster_cog)
        view.message = FakeMessage(author=fake_bot.user)
        booster_cog._active_roll_views[order["order_number"]] = view
        return view
    return build
```

- [ ] **Step 4: Ejecutar el arnés vacío y verlo terminar sin pruebas.**

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot
```

Resultado esperado: la imagen `ib-local-bot-checks:dev` se construye, pytest importa `tests/conftest.py` (y con él `cogs.tickets` y `discord`) sin errores y termina con `no tests ran` y código de salida 5. Un `ImportError` o un `ERROR` de colección aquí es un fallo del arnés, no el resultado esperado.

- [ ] **Step 5: Pruebas que fijan la vista del roll.** Crear `bot/tests/test_roll_view.py`:

```python
"""Pins what the roll view shows and does today (bot/cogs/tickets.py:513-849).

Later tasks change these rules on purpose: each change must first turn the
matching test red and then update it.
"""
from tests.fakes import embed_fields


async def test_embed_before_first_roll_invites_to_roll(make_order, make_roll_view):
    view = make_roll_view(make_order())

    await view.update_embed()

    edit = view.message.edits[-1]
    embed = edit["embed"]
    assert edit["view"] is view
    assert embed.title == "Order Available: WOW-0001"
    assert embed.description == (
        "A new order is ready for boosters! Click the button to roll. **Highest roll wins!**"
    )
    assert embed_fields(embed) == {
        "Service": "Mythic+ 10",
        "Region": "EU",
        "Total": "100,000g",
        "Character": "Thrall-Draenor",
    }
    assert embed.footer.text == "Click the button below to roll for this order!"


async def test_embed_after_first_roll_lists_rolls_and_promises_ten_seconds(make_order, make_roll_view):
    view = make_roll_view(make_order())
    view.rolls = [
        {"discord_id": "333", "username": "Ben", "roll_value": 12},
        {"discord_id": "111", "username": "Ana", "roll_value": 87},
    ]
    view.roll_started = True

    await view.update_embed()

    embed = view.message.edits[-1]["embed"]
    assert embed_fields(embed)["🎲 Current Rolls"] == "🥇 Ana: **87**\n🎲 Ben: **12**"
    assert embed.footer.text == "⏱️ Roll ends in 10 seconds from first roll! Highest roll wins!"


async def test_embed_with_timer_started_and_no_known_rolls_says_no_one_yet(make_order, make_roll_view):
    view = make_roll_view(make_order())
    view.roll_started = True

    await view.update_embed()

    assert embed_fields(view.message.edits[-1]["embed"])["🎲 Current Rolls"] == "No one yet"


async def test_team_embed_shows_the_leader_roll_line(make_order, make_roll_view):
    view = make_roll_view(make_order(required_boosters=4, booster_earnings=16250))

    await view.update_embed()

    assert embed_fields(view.message.edits[-1]["embed"])["Leader roll"] == "4 boosters · 16,250g each"


async def test_solo_timer_is_ten_seconds_whatever_the_order_says(make_order, make_roll_view, fake_guild):
    view = make_roll_view(make_order(roll_ends_at="2030-01-01T00:00:00"))
    delays = []

    async def record(guild, delay=10):
        delays.append(delay)

    view.finish_roll = record

    view.arm_timer(fake_guild)
    await view.roll_task

    assert view.roll_started is True
    assert delays == [10]


async def test_finish_roll_closes_through_the_api_and_opens_the_ticket_at_once(
    make_order, make_roll_view, fake_api, fake_guild, booster_cog, booster_member, customer_member, no_sleep,
):
    view = make_roll_view(make_order())
    fake_api.responses["end_roll"] = {
        "order_number": "WOW-0001",
        "winner": {"discord_id": "111", "username": "Ana", "roll_value": 87},
        "all_rolls": [
            {"discord_id": "111", "username": "Ana", "roll_value": 87},
            {"discord_id": "333", "username": "Ben", "roll_value": 12},
        ],
        "status": "in_progress",
        "required_boosters": 1,
        "assembly_status": None,
    }

    await view.finish_roll(fake_guild, 0)

    assert fake_api.called("end_roll") == [(("WOW-0001",), {})]
    assert "WOW-0001" not in booster_cog._active_roll_views
    assert all(child.disabled for child in view.children)

    # The ticket exists although nobody accepted anything.
    assert [created["name"] for created in fake_guild.created] == ["order-wow-0001"]
    ticket = fake_guild.created[0]["channel"]
    assert fake_api.called("update_order") == [
        (("WOW-0001", {"discord_channel_id": str(ticket.id)}), {}),
    ]

    final = view.message.edits[-1]["embed"]
    assert final.title == "🎉 Order Assigned: WOW-0001"
    assert final.description == "**Ana** won with a roll of **87**!"
    assert embed_fields(final)["Winner"] == "<@111> (🎲 87)"
    assert embed_fields(final)["All Rolls"] == "🏆 Ana: **87**\n🎲 Ben: **12**"
    assert embed_fields(final)["Ticket"] == ticket.mention

    winner_dm = booster_member.dms[0]["embed"]
    assert winner_dm.title == "🎉 You won the roll!"
    assert winner_dm.description == "You have been assigned to order **WOW-0001**"
    assert embed_fields(winner_dm)["Your Earnings"] == "65,000g"

    customer_dm = customer_member.dms[0]["embed"]
    assert customer_dm.title == "Booster Assigned!"
    assert customer_dm.description == "**Ana** has been assigned to your order **WOW-0001**"

    # The announcement is removed 20 s later.
    assert 20 in no_sleep
    assert view.message.deleted is True


async def test_finish_roll_without_rolls_shows_roll_expired(make_order, make_roll_view, fake_api, fake_guild):
    view = make_roll_view(make_order())
    fake_api.responses["end_roll"] = {
        "order_number": "WOW-0001",
        "winner": None,
        "message": "No boosters rolled. Order returned to confirmed status.",
    }

    await view.finish_roll(fake_guild, 0)

    final = view.message.edits[-1]["embed"]
    assert final.title == "⏰ Roll Expired: WOW-0001"
    assert final.description == "No boosters rolled for this order."
    assert fake_guild.created == []
```

Ejecutar:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot tests/test_roll_view.py
```

Resultado esperado: `7 passed`. Estas pruebas fijan el código actual, así que pasan a la primera; si alguna falla, el fallo está en el arnés o en la lectura del código (`bot/cogs/tickets.py:619-652` para el embed, `:654-662` para el temporizador, `:664-849` para el cierre) y se corrige la prueba, no el bot.

- [ ] **Step 6: Pruebas que fijan `check_orders_task`.** Crear `bot/tests/test_check_orders.py`:

```python
"""Pins what the 15-second order check does today (bot/cogs/tickets.py:874-1049)."""
from tests.fakes import embed_fields


def listing(**by_status):
    """A list_orders answer that depends on the status filter."""
    def answer(status=None, **kwargs):
        return by_status.get(status, [])
    return answer


async def test_confirmed_solo_order_with_booster_is_moved_to_in_progress(
    booster_cog, fake_api, fake_guild, make_order, booster_member, customer_member,
):
    order = make_order(status="confirmed", booster_id="b-1", booster_discord_id="111")
    fake_api.responses["list_orders"] = listing(confirmed=[order])

    await booster_cog.check_orders_task.coro(booster_cog)

    # Nobody accepted on the web: the bot starts the order by itself.
    ticket = fake_guild.created[0]["channel"]
    assert fake_api.called("update_order") == [
        (("WOW-0001", {"status": "in_progress", "discord_channel_id": str(ticket.id)}), {}),
    ]
    assert booster_member.dms[0]["embed"].title == "🎯 Order Ready to Start!"
    assert embed_fields(booster_member.dms[0]["embed"])["Your Earnings"] == "65,000g"
    assert customer_member.dms[0]["embed"].title == "🚀 Your Boost is Starting!"
    assert "WOW-0001" in booster_cog.posted_orders
    assert fake_api.called("start_roll") == []


async def test_unassigned_confirmed_order_is_posted_for_roll(
    booster_cog, fake_api, orders_channel, make_order,
):
    order = make_order(status="confirmed")
    fake_api.responses["list_orders"] = listing(confirmed=[order])
    fake_api.responses["start_roll"] = {
        "order_number": "WOW-0001",
        "status": "rolling",
        "roll_ends_at": "2030-01-01T01:00:00",
        "service_name": "Mythic+ 10",
        "total_gold": 100000,
        "booster_earnings": 65000,
    }

    await booster_cog.check_orders_task.coro(booster_cog)

    assert fake_api.called("start_roll") == [(("WOW-0001",), {"duration_minutes": 60})]
    message = orders_channel.sent[0]
    assert message.content == "<@&50>"
    assert message.embeds[0].title == "Order Available: WOW-0001"
    assert embed_fields(message.embeds[0])["Your Earnings"] == "65,000g"
    assert message.embeds[0].footer.text == "Click the button below to roll for this order!"
    view = booster_cog._active_roll_views["WOW-0001"]
    assert view.message is message
    assert message.view is view
    assert "WOW-0001" in booster_cog.posted_orders
    assert fake_api.called("update_order") == []


async def test_an_order_is_posted_only_once_per_bot_session(booster_cog, fake_api, orders_channel, make_order):
    order = make_order(status="confirmed")
    fake_api.responses["list_orders"] = listing(confirmed=[order])
    fake_api.responses["start_roll"] = {"roll_ends_at": "2030-01-01T01:00:00", "booster_earnings": 65000}

    await booster_cog.check_orders_task.coro(booster_cog)
    await booster_cog.check_orders_task.coro(booster_cog)

    assert len(fake_api.called("start_roll")) == 1
    assert len(orders_channel.sent) == 1


async def test_only_team_rounds_are_reattached(booster_cog, fake_api, make_order):
    solo = make_order(order_number="WOW-0001")
    team = make_order(order_number="WOW-0002", required_boosters=4)
    fake_api.responses["list_orders"] = listing(rolling=[solo, team])
    synced = []

    async def record(number, order=None):
        synced.append(number)

    booster_cog.sync_roll = record

    await booster_cog.check_orders_task.coro(booster_cog)

    assert synced == ["WOW-0002"]
```

Ejecutar todo el arnés:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot
```

Resultado esperado: `11 passed`.

- [ ] **Step 7: Comprobar que una prueba fijada puede fallar.** Con `git diff --stat bot/cogs/tickets.py` vacío, cambiar temporalmente `delay = 10` por `delay = 11` en `bot/cogs/tickets.py:658` y ejecutar:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot tests/test_roll_view.py
```

Resultado esperado: `1 failed, 6 passed`, con `test_solo_timer_is_ten_seconds_whatever_the_order_says` fallando en `assert delays == [10]`. Deshacer el cambio con `git checkout -- bot/cogs/tickets.py` y repetir el comando: `7 passed`.

- [ ] **Step 8: Trabajo de CI.** En `.github/workflows/ci.yml`, después del trabajo `backend-tests` (líneas 112-117) y antes de `browser-tests`, añadir:

```yaml
  bot-tests:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - run: python3 local/manage.py test-bot
```

Es el mismo patrón que `backend-tests` (`python3 local/manage.py test`): `manage.py` crea su fichero de claves efímero si no existe y el contenedor no necesita ninguna.

- [ ] **Step 9: La acción de backend sigue funcionando.** `local/manage.py` y `local/checks.yaml` han cambiado, así que se ejecuta una prueba de backend por el camino de siempre:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_web.py -q
```

Resultado esperado: todas las pruebas del fichero pasan, sin errores de Compose por el servicio nuevo.

- [ ] **Step 10: Commit y push.** En Git Bash, desde la raíz:

```bash
git add bot/requirements.in bot/requirements.txt bot/pytest.ini bot/tests local/checks.yaml local/manage.py .github/workflows/ci.yml
git commit -F - <<'EOF'
test: add a bot test harness that pins today's roll behaviour

The bot had no tests, so the roll changes that follow (one closing rule,
one deadline kept by the backend, acceptance from Discord) had nothing to
turn red. Fakes for the Discord objects, a disposable checks container and
a CI job make the current embed, timer and auto-start behaviour explicit
before any of it changes.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
EOF
git push origin codex/entorno-local-aislado
```

Tras el push, el trabajo `bot-tests` debe aparecer en GitHub Actions y terminar en verde con `11 passed`.

### Task 4: Una sola función para tirar y plazo del roll individual en el pedido

Hoy la tirada está escrita dos veces (`backend/app/routers/orders/rolls.py:105-198` y `backend/app/routers/bot.py:1419-1514`) y solo los pedidos de equipo fijan `roll_ends_at` en la primera tirada (`rolls.py:140-141`, `bot.py:1470-1473`). El plazo del individual son 10 s que el bot cuenta en memoria (`bot/cogs/tickets.py:654-662`) y una tirada individual hecha en la web no se avisa a Discord (`rolls.py:168-169`).

**Files:**
- Create: `backend/app/services/roll_service.py`, `backend/tests/test_roll_service.py`, `bot/tests/test_roll_timer.py`
- Modify: `backend/app/config.py:59`, `backend/app/routers/orders/rolls.py:1-33,105-198`, `backend/app/routers/bot.py:38,1419-1514`, `bot/cogs/tickets.py:602-604,654-662,878-884`, `bot/tests/test_roll_view.py` y `bot/tests/test_check_orders.py` (dos pruebas fijadas en la tarea 3 que esta tarea retira)

**Interfaces:**
- Produces: `solo_roll_seconds: int = Field(default=10, ge=10, le=3600)` en `Settings`.
- Produces: `sort_rolls(rolls: Iterable[OrderRoll]) -> list[OrderRoll]`, `async load_rolls(db: AsyncSession, order_id: uuid.UUID) -> list[OrderRoll]` y `async add_roll(db: AsyncSession, order: Order, user: User) -> OrderRoll` en `app.services.roll_service`. `add_roll` espera la fila del pedido bloqueada por quien llama, lanza `HTTPException` con los mismos códigos y textos que hoy, fija `roll_ends_at` en la primera tirada (equipo: `group_roll_seconds`; individual: `solo_roll_seconds`), hace `flush` y no hace `commit`.
- Produces: `OrderRollView.seconds_left() -> float` en el bot.
- Consumes: `notify_team(number, action)` de `app.services.team_sync` y el arnés de la tarea 3 (`make_order`, `make_roll_view`, `booster_cog`, `fake_api`, `fake_guild`).

- [ ] **Step 1:** Escribir las pruebas de backend. Crear `backend/tests/test_roll_service.py`:

```python
"""A roll follows the same rules through the web route and the bot route."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.models.order import Faction, Order, OrderStatus, Region
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROUTES = ("web", "bot")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _order(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    required_boosters: int = 1,
    minutes: int = 120,
    status: OrderStatus = OrderStatus.ROLLING,
    advertiser_id: uuid.UUID | None = None,
) -> Order:
    now = _now()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-S{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        advertiser_id=advertiser_id,
        service_id=service_id,
        booster_id=None,
        status=status,
        total_gold=100000,
        gold_paid=0,
        character_name="RollTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        required_boosters=required_boosters,
        roll_ends_at=now + timedelta(minutes=minutes),
    )
    db_session.add(order)
    await db_session.commit()
    await db_session.refresh(order)
    return order


async def _roll(route: str, order: Order, web_client, bot_client, discord_id: str):
    """The same booster rolls through the web session or through the bot key."""
    if route == "web":
        return await web_client.post(f"/orders/{order.id}/roll")
    return await bot_client.post(
        f"/bot/orders/{order.order_number}/roll", json={"discord_id": discord_id}
    )


def _seconds_left(order: Order) -> float:
    return (order.roll_ends_at - _now()).total_seconds()


@pytest.mark.parametrize("route", ROUTES)
async def test_first_solo_roll_sets_a_short_deadline(
    route, booster_client, bot_client, db_session, customer_user, booster_user, test_service
):
    order = await _order(db_session, customer_user.id, test_service.id)

    resp = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
    assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert 0 < _seconds_left(order) <= 3600
    sent_deadline = datetime.fromisoformat(resp.json()["roll_ends_at"].replace("Z", "+00:00"))
    assert sent_deadline.replace(tzinfo=None) == order.roll_ends_at


@pytest.mark.parametrize("route", ROUTES)
async def test_later_rolls_keep_the_deadline(
    route, booster_client, booster2_client, bot_client, db_session,
    customer_user, booster_user, booster2_user, test_service,
):
    order = await _order(db_session, customer_user.id, test_service.id)

    first = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
    assert first.status_code == 200, first.text
    await db_session.refresh(order)
    deadline = order.roll_ends_at
    assert 0 < _seconds_left(order) <= 3600

    second = await _roll(route, order, booster2_client, bot_client, booster2_user.discord_id)
    assert second.status_code == 200, second.text
    await db_session.refresh(order)
    assert order.roll_ends_at == deadline


async def test_solo_and_team_deadlines_come_from_their_own_setting(
    monkeypatch, booster_client, db_session, customer_user, test_service
):
    monkeypatch.setattr(get_settings(), "solo_roll_seconds", 45)
    monkeypatch.setattr(get_settings(), "group_roll_seconds", 20)
    solo = await _order(db_session, customer_user.id, test_service.id)
    team = await _order(db_session, customer_user.id, test_service.id, required_boosters=4)

    assert (await booster_client.post(f"/orders/{solo.id}/roll")).status_code == 200
    assert (await booster_client.post(f"/orders/{team.id}/roll")).status_code == 200

    await db_session.refresh(solo)
    await db_session.refresh(team)
    assert 40 < _seconds_left(solo) <= 45
    assert 15 < _seconds_left(team) <= 20


@pytest.mark.parametrize(
    "case, expected",
    [
        ("customer", (403, "Not eligible for this roll")),
        ("advertiser", (403, "Not eligible for this roll")),
        ("duplicate", (400, "You have already rolled on this order")),
        ("expired", (400, "Roll period has ended")),
        ("not_rolling", (400, "Order is not open for rolling")),
    ],
)
async def test_both_routes_refuse_the_same_rolls(
    case, expected, booster_client, bot_client, db_session, customer_user, booster_user, test_service
):
    answers = []
    for route in ROUTES:
        order = await _order(
            db_session,
            booster_user.id if case == "customer" else customer_user.id,
            test_service.id,
            advertiser_id=booster_user.id if case == "advertiser" else None,
            minutes=-1 if case == "expired" else 120,
            status=OrderStatus.CONFIRMED if case == "not_rolling" else OrderStatus.ROLLING,
        )
        if case == "duplicate":
            first = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
            assert first.status_code == 200, first.text
        resp = await _roll(route, order, booster_client, bot_client, booster_user.discord_id)
        answers.append((resp.status_code, resp.json()["detail"]))

    assert answers == [expected, expected]


async def test_web_solo_roll_reaches_discord(
    monkeypatch, booster_client, db_session, customer_user, test_service
):
    sent = []

    async def fake_notify_team(number, action, **fields):
        sent.append((number, action))

    monkeypatch.setattr("app.routers.orders.rolls.notify_team", fake_notify_team)
    order = await _order(db_session, customer_user.id, test_service.id)

    resp = await booster_client.post(f"/orders/{order.id}/roll")

    assert resp.status_code == 200, resp.text
    assert sent == [(order.order_number, "roll")]


async def test_solo_roll_seconds_has_the_bounds_of_group_roll_seconds():
    required = {"database_url": "postgresql+asyncpg://u:p@localhost/x", "bot_api_key": "k", "secret_key": "s"}

    assert Settings(**required).solo_roll_seconds == 10
    with pytest.raises(ValidationError):
        Settings(**required, solo_roll_seconds=9)
    with pytest.raises(ValidationError):
        Settings(**required, solo_roll_seconds=3601)
```

- [ ] **Step 2:** Ejecutarlas y comprobar que fallan por el motivo esperado:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_service.py -q
```

Resultado esperado: `7 failed, 5 passed`. Fallan las dos de `test_first_solo_roll_sets_a_short_deadline` y las dos de `test_later_rolls_keep_the_deadline` (el plazo sigue en 120 minutos: `assert 0 < 7199.9 <= 3600`), `test_solo_and_team_deadlines_come_from_their_own_setting` (`ValueError: "Settings" object has no field "solo_roll_seconds"`), `test_web_solo_roll_reaches_discord` (`assert [] == [(..., 'roll')]`) y `test_solo_roll_seconds_has_the_bounds_of_group_roll_seconds` (`AttributeError: 'Settings' object has no attribute 'solo_roll_seconds'`). Las cinco de `test_both_routes_refuse_the_same_rolls` pasan ya: fijan las reglas de elegibilidad que hoy coinciden para que la extracción no las rompa.

- [ ] **Step 3:** Añadir el ajuste. En `backend/app/config.py`, debajo de la línea 59 (`group_roll_seconds`):

```python
    solo_roll_seconds: int = Field(default=10, ge=10, le=3600)
```

- [ ] **Step 4:** Crear `backend/app/services/roll_service.py`:

```python
"""One set of roll rules, shared by the web routes and the bot routes."""
import random
import uuid
from datetime import timedelta
from typing import Iterable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.order import Order, OrderRoll, OrderStatus, _utc_now_naive
from app.models.user import User
from app.services.auth import has_role


def sort_rolls(rolls: Iterable[OrderRoll]) -> list[OrderRoll]:
    """Highest value first. A tie goes to the earliest roll, then to the lowest id."""
    return sorted(rolls, key=lambda r: (-r.roll_value, r.rolled_at, r.id))


async def load_rolls(db: AsyncSession, order_id: uuid.UUID) -> list[OrderRoll]:
    """Every roll of the order, winner first, with each booster loaded."""
    result = await db.execute(
        select(OrderRoll)
        .options(selectinload(OrderRoll.booster))
        .where(OrderRoll.order_id == order_id)
    )
    return sort_rolls(result.scalars().all())


async def add_roll(db: AsyncSession, order: Order, user: User) -> OrderRoll:
    """Register one roll. The caller holds the order row lock and commits."""
    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not open for rolling")

    if order.required_boosters > 1 and not has_role(user, "booster"):
        raise HTTPException(403, "A booster role is required to lead a team")
    if user.is_banned or user.id in (order.customer_id, order.advertiser_id):
        raise HTTPException(403, "Not eligible for this roll")

    now = _utc_now_naive()
    if order.roll_ends_at and now > order.roll_ends_at:
        raise HTTPException(status_code=400, detail="Roll period has ended")

    rolled = (
        await db.scalars(select(OrderRoll.booster_id).where(OrderRoll.order_id == order.id))
    ).all()
    if user.id in rolled:
        raise HTTPException(status_code=400, detail="You have already rolled on this order")

    if not rolled:
        # The first roll starts the countdown, for solo orders as well as teams.
        settings = get_settings()
        seconds = settings.group_roll_seconds if order.required_boosters > 1 else settings.solo_roll_seconds
        order.roll_ends_at = now + timedelta(seconds=seconds)

    roll = OrderRoll(order_id=order.id, booster_id=user.id, roll_value=random.randint(1, 100))
    db.add(roll)
    await db.flush()
    return roll
```

- [ ] **Step 5:** Usarla en la ruta web. En `backend/app/routers/orders/rolls.py`: borrar `import random` (línea 3), cambiar la línea 26 a `from app.services.auth import get_booster_or_admin` y añadir debajo de la línea 28 `from app.services.roll_service import add_roll, load_rolls`. Sustituir la función `roll_on_order` completa (líneas 105-198) por:

```python
@router.post("/{order_id}/roll", response_model=OrderRollResult)
async def roll_on_order(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Booster rolls on an order. Only during active roll period."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    new_roll = await add_roll(db, order, user)
    rolls = await load_rolls(db, order.id)

    # Save fields before commit to avoid MissingGreenlet on expired attributes
    saved_order_id = order.id
    saved_order_number = order.order_number
    saved_roll_ends_at = order.roll_ends_at
    roll_value = new_roll.roll_value
    roll_responses = [
        OrderRollResponse(
            id=r.id,
            booster_id=r.booster_id,
            booster_username=r.booster.discord_username if r.booster else None,
            roll_value=r.roll_value,
            rolled_at=r.rolled_at
        )
        for r in rolls
    ]

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": str(saved_order_id),
            "order_number": saved_order_number,
        }
    })

    # Solo orders too: Discord shows the same round as the web.
    background_tasks.add_task(notify_team, saved_order_number, "roll")

    return OrderRollResult(
        order_id=saved_order_id,
        order_number=saved_order_number,
        roll_value=roll_value,
        current_rolls=roll_responses,
        roll_ends_at=saved_roll_ends_at
    )
```

- [ ] **Step 6:** Usarla en la ruta del bot. En `backend/app/routers/bot.py`: borrar `import random` (línea 38, era su único uso) y añadir debajo de la línea 46 `from app.services.roll_service import add_roll, load_rolls`. Sustituir la función `bot_roll_on_order` completa (líneas 1419-1514) por:

```python
@router.post("/orders/{order_number}/roll")
async def bot_roll_on_order(
    order_number: str,
    data: RollBotRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Booster rolls on an order via Discord bot."""
    user_result = await db.execute(
        select(User).where(User.discord_id == data.discord_id)
    )
    user = user_result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail="Only boosters can roll on orders")

    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    new_roll = await add_roll(db, order, user)
    rolls = await load_rolls(db, order.id)

    # Save fields before commit to avoid MissingGreenlet on expired attributes
    saved_order_id = str(order.id)
    saved_order_number = order.order_number
    saved_roll_ends_at = order.roll_ends_at
    roll_value = new_roll.roll_value
    roll_list = [
        {
            "discord_id": r.booster.discord_id if r.booster else None,
            "username": r.booster.discord_username if r.booster else "Unknown",
            "roll_value": r.roll_value,
            "rolled_at": r.rolled_at.isoformat()
        }
        for r in rolls
    ]

    await db.commit()
    await manager.broadcast({
        "type": "rolling_update",
        "data": {"order_id": saved_order_id, "order_number": saved_order_number},
    })

    return {
        "order_number": saved_order_number,
        "your_roll": roll_value,
        "all_rolls": roll_list,
        "roll_ends_at": saved_roll_ends_at.isoformat() if saved_roll_ends_at else None
    }
```

La respuesta conserva sus cuatro claves y el mensaje WebSocket gana `order_number`, que la ruta web ya enviaba.

- [ ] **Step 7:** Ejecutar el archivo nuevo y las pruebas de roll que ya existían:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_service.py tests/test_roll_web.py tests/test_group_workflow.py tests/test_multi_booster.py -q
```

Resultado esperado: todas pasan, con `12 passed` en `test_roll_service.py` y ningún fallo en los otros tres archivos.

- [ ] **Step 8:** Escribir las pruebas del bot. Crear `bot/tests/test_roll_timer.py`:

```python
"""The roll view counts down to the deadline stored on the order."""
from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.asyncio


def _iso_in(seconds: float) -> str:
    """Naive UTC ISO string, the format the API sends for roll_ends_at."""
    moment = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    return moment.replace(tzinfo=None).isoformat()


async def test_seconds_left_follows_the_deadline_of_a_solo_order(make_order, make_roll_view):
    view = make_roll_view(make_order(required_boosters=1, roll_ends_at=_iso_in(45)))

    assert 40 < view.seconds_left() <= 45


async def test_seconds_left_falls_back_to_ten_without_a_deadline(make_order, make_roll_view):
    view = make_roll_view(make_order(required_boosters=1, roll_ends_at=None))

    assert view.seconds_left() == 10


async def test_arm_timer_closes_a_solo_round_at_the_deadline(make_order, make_roll_view, fake_guild):
    view = make_roll_view(make_order(required_boosters=1, roll_ends_at=_iso_in(45)))
    delays = []

    async def fake_finish(guild, delay=10):
        delays.append(delay)

    view.finish_roll = fake_finish
    view.arm_timer(fake_guild)
    await view.roll_task

    assert len(delays) == 1
    assert 40 < delays[0] <= 45


async def test_solo_round_is_reattached_like_a_team_round(booster_cog, fake_api, make_order, monkeypatch):
    order = make_order(status="rolling", required_boosters=1, roll_ends_at=_iso_in(45))
    synced = []

    async def fake_sync(number, current=None):
        synced.append(number)

    monkeypatch.setattr(booster_cog, "sync_roll", fake_sync)
    fake_api.responses["list_orders"] = (
        lambda status=None, **kwargs: [order] if status == "rolling" else []
    )

    await booster_cog.check_orders_task.coro(booster_cog)

    assert synced == [order["order_number"]]
```

- [ ] **Step 9:** Ejecutarlas y comprobar que fallan:

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot tests/test_roll_timer.py -q
```

Resultado esperado: `4 failed`. Las dos primeras por `AttributeError: 'OrderRollView' object has no attribute 'seconds_left'`, la tercera porque el pedido individual usa 10 fijo (`assert 40 < 10`) y la cuarta porque `check_orders_task` solo resincroniza pedidos de equipo (`assert [] == ['WOW-...']`).

- [ ] **Step 10:** El temporizador del bot sigue el plazo del pedido. En `bot/cogs/tickets.py`, sustituir el método `arm_timer` completo (líneas 654-662) por estos dos:

```python
    def seconds_left(self) -> float:
        """Seconds until the deadline stored on the order. 10 when the API sent none."""
        ends_at = self.order.get("roll_ends_at")
        if not ends_at:
            return 10
        end = datetime.fromisoformat(ends_at).replace(tzinfo=timezone.utc)
        return max(0, (end - datetime.now(timezone.utc)).total_seconds())

    def arm_timer(self, guild):
        if self.roll_started:
            return
        self.roll_started = True
        self.roll_task = asyncio.create_task(self.finish_roll(guild, self.seconds_left()))
```

En `handle_roll`, el aviso público de la primera tirada (líneas 602-604) deja de llevar el número escrito a mano. Antes:

```python
            msg = await interaction.channel.send(
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! Timer started - 10 seconds remaining!"
            )
```

Después:

```python
            msg = await interaction.channel.send(
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! "
                f"Timer started - {round(self.seconds_left())} seconds remaining!"
            )
```

`self.order["roll_ends_at"]` ya se actualiza con la respuesta de la API antes de este punto (`tickets.py:585`).

- [ ] **Step 11:** El bot resincroniza también los rolls individuales. En `check_orders_task` (`bot/cogs/tickets.py:878-884`), antes:

```python
            # Reattach a team round if the gateway restarted or the web opened it.
            for current in await self.api.list_orders(status="rolling"):
                number = current["order_number"]
                if current.get("required_boosters", 1) > 1:
                    view = self._active_roll_views.get(number)
                    if not view or not view.roll_started:
                        await self.sync_roll(number, current)
```

Después:

```python
            # Reattach any round, solo or team, if the gateway restarted or the web opened it.
            for current in await self.api.list_orders(status="rolling"):
                number = current["order_number"]
                view = self._active_roll_views.get(number)
                if not view or not view.roll_started:
                    await self.sync_roll(number, current)
```

`sync_roll` (`tickets.py:1348-1373`) no cambia: ya publica el embed si falta, copia las tiradas de la API, arma el temporizador y cierra la ronda vencida sin tiradas. Hasta ahora solo se llamaba para equipos.

- [ ] **Step 12:** Ejecutar toda la batería del bot y retirar las dos pruebas de la tarea 3 que fijaban justo lo que esta tarea cambia:

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot -q
```

Resultado esperado en la primera pasada: `2 failed`, y solo estas dos: `test_solo_timer_is_ten_seconds_whatever_the_order_says` (`bot/tests/test_roll_view.py`) y `test_only_team_rounds_are_reattached` (`bot/tests/test_check_orders.py`). Borrar esas dos funciones: las sustituyen `test_arm_timer_closes_a_solo_round_at_the_deadline` y `test_solo_round_is_reattached_like_a_team_round`. Repetir el comando. Resultado esperado: `13 passed` (9 de la tarea 3 y las 4 nuevas). El texto «Timer started - 10 seconds remaining!» no cambia cuando la respuesta simulada no trae `roll_ends_at`.

- [ ] **Step 13:** Batería completa de backend:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test -q
```

Resultado esperado: `911 passed` (899 más 12) y ningún fallo.

- [ ] **Step 14:** Commit y push:

```bash
git add backend/app/config.py backend/app/services/roll_service.py backend/app/routers/orders/rolls.py backend/app/routers/bot.py backend/tests/test_roll_service.py bot/cogs/tickets.py bot/tests/test_roll_timer.py bot/tests/test_roll_view.py bot/tests/test_check_orders.py
git commit -m "$(cat <<'EOF'
fix: give solo rolls one stored deadline and one roll rule

The roll was written twice, once for the web and once for the bot, and
a solo round had no deadline on the order: Discord counted ten seconds
in memory while the web showed sixty minutes. Both routes now call one
service, the first roll of a solo order stores roll_ends_at, a solo roll
made on the web is announced to Discord, and the bot timer follows the
stored deadline.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
EOF
)"
git push origin codex/entorno-local-aislado
```

Estado al terminar la tarea: una tirada individual, venga de la web o de Discord, fija el mismo plazo en el pedido, aparece en el embed y el bot cierra la ronda al llegar ese plazo. El cierre sigue haciéndolo el bot hasta la tarea 6, y sigue dejando el pedido en curso sin aceptación hasta la tarea 5.


### Task 5: Una sola forma de cerrar un roll

Decisión D1. Hoy el mismo roll termina distinto según quién lo cierre: la web deja al ganador de un pedido individual `INVITED` con 30 minutos para aceptar y el pedido `CONFIRMED` (`backend/app/routers/orders/rolls.py:319-337`); el bot lo deja `ACTIVE` y el pedido `IN_PROGRESS` (`backend/app/routers/bot.py:1609-1626`). Esta tarea deja una sola función, `close_roll`, con la regla de la web, y en el mismo commit el bot deja de saltarse la aceptación: no abre ticket al cerrar, anuncia «pendiente de aceptar», `check_orders_task` no pasa esos pedidos a `in_progress` y el ticket se abre cuando el backend anuncia la aceptación hecha en la web.

Tras esta tarea el ganador de un roll individual solo puede aceptar en la web (el aviso de Discord lleva el enlace a `/booster/assigned`). Aceptar desde Discord llega en la Task 8.

**Files:**
- Create: `backend/tests/test_roll_close.py`, `bot/tests/test_roll_close.py`
- Modify (backend): `backend/app/services/roll_service.py` (añade `RollClosure`, `close_roll`, `pending_invitations`), `backend/app/routers/orders/rolls.py:17-33,233-405` (`end_roll`), `backend/app/routers/bot.py:99-119,353-374,477-517,1561-1663` (`BotOrderResponse`, `get_bot_order`, `list_bot_orders`, `bot_end_roll`), `backend/app/routers/orders/_helpers.py` (tras `notify_bot_roll_winner`, línea 404), `backend/app/routers/orders/booster.py:4,36-40,591-684` (`accept_assignment`)
- Modify (bot): `bot/cogs/tickets.py:14-16` (constructores de embeds), `:664-849` (`finish_roll`), `:853-872` (`BoosterCog.__init__`, `cog_unload`), `:895-902` (`check_orders_task`), `:1346` (métodos nuevos tras `create_order_ticket`); `bot/webhook_handlers.py:2021-2125` (`handle_roll_winner`, `handle_assignment_update`); `bot/webhook_server.py:20,108`
- Modify (pruebas de la Task 3): `bot/tests/test_roll_view.py`

Los números de línea son los de antes del plan; las Tasks 3 y 4 pueden haberlos desplazado unas líneas.

**Interfaces:**
- Consumes: `load_rolls(db, order_id)` y `sort_rolls` de la Task 4; el arnés de la Task 3 (`fake_api`, `fake_bot`, `fake_guild`, `orders_channel`, `make_order`, `booster_cog`, `make_roll_view`, `FakeMember`, `FakeMessage`, `FakeChannel`); `manager.send_personal` de la Task 2 (acepta el UUID interno).
- Produces (backend):
  - `RollClosure(order_id, order_number, rolls, winner, winning_roll, pending_acceptance, invitation_expires_at)` y `async def close_roll(db: AsyncSession, order: Order, actor_type: ActorType, actor_id: uuid.UUID | None) -> RollClosure`. El llamador bloquea la fila del pedido, lee de `RollClosure` lo que necesite **antes** de `commit` (contiene objetos ORM) y confirma él.
  - `async def pending_invitations(db: AsyncSession, orders: Sequence[Order]) -> dict[uuid.UUID, datetime | None]`: pedidos individuales `CONFIRMED` cuyo booster asignado sigue `INVITED`, con su caducidad. Una sola consulta por página.
  - `async def notify_web_pending_acceptance(order_id: str, order_number: str, booster_id: str, service_name: str | None, total_gold: int, required_boosters: int, invitation_expires_at: datetime | None) -> None` en `_helpers.py`: el aviso `booster_assigned` que hoy solo envía la web (`rolls.py:375-387`), ahora común a los dos cierres.
  - `async def notify_bot_assignment(order_number: str, action: str, booster_discord_id: str | None) -> None` en `_helpers.py` → `POST {BOT_WEBHOOK_URL}/webhook/assignment-update`.
  - `POST /bot/orders/{n}/end-roll` conserva todas sus claves y gana `pending_acceptance: bool` e `invitation_expires_at: str | None` (también en la respuesta sin rolls, que además gana `status` y `all_rolls`). `GET /bot/orders` y `GET /bot/orders/{n}` ganan esos dos campos.
- Produces (bot): `build_pending_dm_embed(order)`, `build_roll_won_embed(order, winner, rolls)`, `build_order_assigned_embed(order_number, username, ticket_mention=None)` (funciones puras de módulo en `bot/cogs/tickets.py`); `OrderRollView.cleanup_messages(keep_main=False)`; `BoosterCog.accepted_orders`, `find_roll_message`, `send_pending_acceptance_dm`, `open_accepted_order`, `on_assignment_update`; `handle_assignment_update` en `/webhook/assignment-update`.

- [ ] **Step 1:** Pruebas de backend que fallan. Crear `backend/tests/test_roll_close.py`:

```python
"""Closing a roll gives the same result from the web and from the bot (decision D1)."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.models.order import (
    AssemblyStatus,
    BoosterRole,
    Faction,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderRoll,
    OrderStatus,
    Region,
    _utc_now_naive,
)
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")

ROUTES = ["web", "bot"]


async def _rolling_order(db_session, customer_id, service_id, *, required_boosters: int = 1) -> Order:
    now = _utc_now_naive()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-C{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=None,
        status=OrderStatus.ROLLING,
        total_gold=100000,
        gold_paid=0,
        character_name="CloseTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        required_boosters=required_boosters,
        roll_ends_at=now + timedelta(seconds=10),
    )
    db_session.add(order)
    await db_session.commit()
    await db_session.refresh(order)
    return order


async def _add_roll(db_session, order: Order, booster, value: int) -> None:
    db_session.add(OrderRoll(order_id=order.id, booster_id=booster.id, roll_value=value))
    await db_session.commit()


async def _close(route: str, admin_client, bot_client, order: Order):
    if route == "web":
        return await admin_client.post(f"/orders/{order.id}/end-roll")
    return await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")


async def _slot(db_session, order: Order, booster) -> OrderBooster | None:
    result = await db_session.execute(
        select(OrderBooster).where(
            OrderBooster.order_id == order.id,
            OrderBooster.booster_id == booster.id,
        )
    )
    return result.scalar_one_or_none()


@pytest.mark.parametrize("route", ROUTES)
async def test_solo_winner_is_invited_whoever_closes(
    route, admin_client, bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)
    await _add_roll(db_session, order, booster2_user, 20)

    before = _utc_now_naive()
    resp = await _close(route, admin_client, bot_client, order)
    assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id == booster_user.id
    assert order.roll_winner_id == booster_user.id
    assert order.roll_ends_at is None
    assert order.started_at is None

    slot = await _slot(db_session, order, booster_user)
    assert slot is not None
    assert slot.role == BoosterRole.LEAD
    assert slot.status == OrderBoosterStatus.INVITED
    assert slot.accepted_at is None
    assert before + timedelta(minutes=29) < slot.invitation_expires_at <= _utc_now_naive() + timedelta(minutes=30)
    assert await _slot(db_session, order, booster2_user) is None


async def test_bot_close_answer_announces_pending_acceptance(
    bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)
    await _add_roll(db_session, order, booster2_user, 20)

    resp = await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["order_number"] == order.order_number
    assert body["winner"] == {"discord_id": booster_user.discord_id, "username": "TestBooster", "roll_value": 90}
    assert [r["roll_value"] for r in body["all_rolls"]] == [90, 20]
    assert body["status"] == "confirmed"
    assert body["required_boosters"] == 1
    assert body["assembly_status"] is None
    assert body["pending_acceptance"] is True
    slot = await _slot(db_session, order, booster_user)
    assert body["invitation_expires_at"] == slot.invitation_expires_at.isoformat()


async def test_bot_close_tells_the_winner_on_the_web(
    bot_client, db_session, customer_user, booster_user, test_service, monkeypatch,
):
    notices = []

    async def fake_notice(order_id, order_number, booster_id, *args):
        notices.append((order_number, booster_id))

    monkeypatch.setattr("app.routers.bot.notify_web_pending_acceptance", fake_notice)
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)

    resp = await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")
    assert resp.status_code == 200, resp.text
    assert notices == [(order.order_number, str(booster_user.id))]


@pytest.mark.parametrize("route", ROUTES)
async def test_team_roll_still_enters_assembly(
    route, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, required_boosters=4)
    await _add_roll(db_session, order, booster_user, 77)

    resp = await _close(route, admin_client, bot_client, order)
    assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.assembly_status == AssemblyStatus.ASSEMBLING
    assert order.booster_id == booster_user.id
    slot = await _slot(db_session, order, booster_user)
    assert slot.status == OrderBoosterStatus.ACTIVE
    assert slot.role == BoosterRole.LEAD
    assert slot.accepted_at is not None
    assert slot.invitation_expires_at is None
    if route == "bot":
        body = resp.json()
        assert body["pending_acceptance"] is False
        assert body["invitation_expires_at"] is None
        assert body["assembly_status"] == AssemblyStatus.ASSEMBLING.value
        assert body["required_boosters"] == 4


@pytest.mark.parametrize("route", ROUTES)
async def test_roll_without_rolls_returns_to_confirmed(
    route, admin_client, bot_client, db_session, customer_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)

    resp = await _close(route, admin_client, bot_client, order)
    assert resp.status_code == 200, resp.text

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id is None
    assert order.roll_winner_id is None
    assert order.roll_ends_at is None
    body = resp.json()
    if route == "web":
        assert body["winner_id"] is None
        assert body["all_rolls"] == []
    else:
        assert body["winner"] is None
        assert body["message"] == "No boosters rolled. Order returned to confirmed status."
        assert body["status"] == "confirmed"
        assert body["pending_acceptance"] is False
        assert body["invitation_expires_at"] is None


@pytest.mark.parametrize("route", ROUTES)
async def test_former_slot_of_the_winner_is_reused(
    route, admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    old = OrderBooster(
        order_id=order.id,
        booster_id=booster_user.id,
        role=BoosterRole.LEAD,
        status=OrderBoosterStatus.DECLINED,
        invited_at=_utc_now_naive() - timedelta(hours=2),
        invitation_expires_at=_utc_now_naive() - timedelta(hours=1),
    )
    db_session.add(old)
    await db_session.commit()
    old_id = old.id
    await _add_roll(db_session, order, booster_user, 55)

    resp = await _close(route, admin_client, bot_client, order)
    assert resp.status_code == 200, resp.text

    count = await db_session.scalar(
        select(func.count()).select_from(OrderBooster).where(OrderBooster.order_id == order.id)
    )
    assert count == 1
    slot = await _slot(db_session, order, booster_user)
    await db_session.refresh(slot)
    assert slot.id == old_id
    assert slot.status == OrderBoosterStatus.INVITED
    assert slot.invitation_expires_at > _utc_now_naive()


async def test_close_twice_is_rejected(
    admin_client, bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)
    assert (await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")).status_code == 200

    for resp in (
        await admin_client.post(f"/orders/{order.id}/end-roll"),
        await bot_client.post(f"/bot/orders/{order.order_number}/end-roll"),
    ):
        assert resp.status_code == 400
        assert resp.json()["detail"] == "Order is not in rolling state"


async def test_bot_order_payloads_expose_pending_acceptance(
    bot_client, db_session, customer_user, booster_user, booster2_user, test_service,
):
    pending = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, pending, booster_user, 90)
    assert (await bot_client.post(f"/bot/orders/{pending.order_number}/end-roll")).status_code == 200

    # Pre-assigned from Discord (/admin assign): a booster and no invitation row.
    preassigned = await _rolling_order(db_session, customer_user.id, test_service.id)
    preassigned.status = OrderStatus.CONFIRMED
    preassigned.roll_ends_at = None
    preassigned.booster_id = booster2_user.id
    await db_session.commit()

    listed = (await bot_client.get("/bot/orders", params={"status": "confirmed", "limit": 200})).json()["orders"]
    by_number = {o["order_number"]: o for o in listed}
    assert by_number[pending.order_number]["pending_acceptance"] is True
    assert by_number[pending.order_number]["invitation_expires_at"] is not None
    assert by_number[preassigned.order_number]["pending_acceptance"] is False
    assert by_number[preassigned.order_number]["invitation_expires_at"] is None

    single = (await bot_client.get(f"/bot/orders/{pending.order_number}")).json()
    assert single["pending_acceptance"] is True
    assert single["invitation_expires_at"] is not None
    other = (await bot_client.get(f"/bot/orders/{preassigned.order_number}")).json()
    assert other["pending_acceptance"] is False
    assert other["invitation_expires_at"] is None


async def test_web_acceptance_of_a_discord_roll_is_announced_to_the_bot(
    bot_client, booster_client, db_session, customer_user, booster_user, test_service, monkeypatch,
):
    announced = []

    async def fake_notify(order_number, action, booster_discord_id):
        announced.append((order_number, action, booster_discord_id))

    monkeypatch.setattr("app.routers.orders.booster.notify_bot_assignment", fake_notify)

    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)
    assert (await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")).status_code == 200

    resp = await booster_client.post(f"/orders/{order.id}/accept-assignment")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "in_progress"
    assert announced == [(order.order_number, "accepted", booster_user.discord_id)]
```

- [ ] **Step 2:** Ejecutarlas y comprobar los fallos (PowerShell, raíz del repositorio):

`wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_close.py -q`

Resultado esperado: 4 pasan y 9 fallan. Pasan las que solo fijan la regla de la web o lo que ya coincide en los dos lados: `test_solo_winner_is_invited_whoever_closes[web]`, `test_team_roll_still_enters_assembly[web]`, `test_roll_without_rolls_returns_to_confirmed[web]` y `test_close_twice_is_rejected`. Fallan:
  - `test_solo_winner_is_invited_whoever_closes[bot]`: `assert <OrderStatus.IN_PROGRESS> == <OrderStatus.CONFIRMED>`.
  - `test_bot_close_answer_announces_pending_acceptance`: `body["status"] == "in_progress"`.
  - `test_bot_close_tells_the_winner_on_the_web` y `test_web_acceptance_of_a_discord_roll_is_announced_to_the_bot`: `AttributeError` de `monkeypatch.setattr` (los nombres aún no existen en esos módulos).
  - `test_team_roll_still_enters_assembly[bot]` y `test_roll_without_rolls_returns_to_confirmed[bot]`: `KeyError: 'pending_acceptance'` (el estado de la base ya coincidía).
  - `test_former_slot_of_the_winner_is_reused[web]` y `[bot]`: `IntegrityError` por `uq_order_booster` (`backend/app/models/order.py:340`).
  - `test_bot_order_payloads_expose_pending_acceptance`: `KeyError` (el pedido cerrado por el bot está `in_progress` y no sale en la lista de confirmados).

  Si el recuento difiere, parar y leer el fallo antes de seguir.

- [ ] **Step 3:** `close_roll` y `pending_invitations`. En `backend/app/services/roll_service.py`, completar las importaciones (las que ya existan de la Task 4 no se repiten):

```python
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import (
    ActorType,
    BoosterRole,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderRoll,
    OrderStatus,
    _utc_now_naive,
)
from app.models.user import User
from app.services.assembly_service import AssemblyService, INVITATION_TIMEOUT_MINUTES
from app.services.state_machine import execute_status_transition
```

Y añadir al final del archivo:

```python
@dataclass(frozen=True)
class RollClosure:
    """What closing a roll produced. Holds ORM objects: read it before committing."""
    order_id: uuid.UUID
    order_number: str
    rolls: list[OrderRoll]
    winner: User | None
    winning_roll: int | None
    pending_acceptance: bool
    invitation_expires_at: datetime | None


async def close_roll(
    db: AsyncSession,
    order: Order,
    actor_type: ActorType,
    actor_id: uuid.UUID | None,
) -> RollClosure:
    """Close the round of an order and pick the winner. The only way to end a roll.

    The caller holds the row lock on the order and commits. Highest roll wins.
    A solo winner is invited and has INVITATION_TIMEOUT_MINUTES to accept;
    a team winner becomes the active lead and the order enters assembly.
    Without rolls the order goes back to CONFIRMED.
    """
    if order.status != OrderStatus.ROLLING:
        raise HTTPException(status_code=400, detail="Order is not in rolling state")

    rolls = await load_rolls(db, order.id)

    if not rolls:
        await execute_status_transition(
            db=db,
            order=order,
            new_status=OrderStatus.CONFIRMED,
            actor_type=actor_type,
            actor_id=actor_id,
        )
        order.roll_ends_at = None
        await db.flush()
        return RollClosure(
            order_id=order.id,
            order_number=order.order_number,
            rolls=[],
            winner=None,
            winning_roll=None,
            pending_acceptance=False,
            invitation_expires_at=None,
        )

    winning = rolls[0]
    now = _utc_now_naive()
    solo = order.required_boosters == 1

    order.booster_id = winning.booster_id
    order.roll_winner_id = winning.booster_id
    order.roll_ends_at = None

    # uq_order_booster allows one row per (order, booster): a booster who
    # declined or was reassigned earlier keeps that row, so it is reused.
    slot = await db.scalar(
        select(OrderBooster)
        .where(
            OrderBooster.order_id == order.id,
            OrderBooster.booster_id == winning.booster_id,
        )
        .with_for_update()
    )
    if slot is None:
        slot = OrderBooster(order_id=order.id, booster_id=winning.booster_id, role=BoosterRole.LEAD)
        db.add(slot)
    slot.role = BoosterRole.LEAD
    slot.invited_at = now
    slot.completed_at = None
    slot.payout_amount = None

    if solo:
        slot.status = OrderBoosterStatus.INVITED
        slot.accepted_at = None
        slot.invitation_expires_at = now + timedelta(minutes=INVITATION_TIMEOUT_MINUTES)
    else:
        slot.status = OrderBoosterStatus.ACTIVE
        slot.accepted_at = now
        slot.invitation_expires_at = None
        await AssemblyService().begin_assembly(db, order)

    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.CONFIRMED,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    await db.flush()

    return RollClosure(
        order_id=order.id,
        order_number=order.order_number,
        rolls=rolls,
        winner=winning.booster,
        winning_roll=winning.roll_value,
        pending_acceptance=solo,
        invitation_expires_at=slot.invitation_expires_at,
    )


async def pending_invitations(
    db: AsyncSession, orders: Sequence[Order]
) -> dict[uuid.UUID, datetime | None]:
    """Solo CONFIRMED orders whose assigned booster still has to accept.

    Maps order id -> invitation_expires_at. One query for the whole page.
    """
    assigned = {
        o.id: o.booster_id
        for o in orders
        if o.status == OrderStatus.CONFIRMED and o.required_boosters == 1 and o.booster_id
    }
    if not assigned:
        return {}
    rows = await db.execute(
        select(
            OrderBooster.order_id,
            OrderBooster.booster_id,
            OrderBooster.invitation_expires_at,
        ).where(
            OrderBooster.order_id.in_(list(assigned)),
            OrderBooster.status == OrderBoosterStatus.INVITED,
        )
    )
    return {
        order_id: expires_at
        for order_id, booster_id, expires_at in rows
        if assigned[order_id] == booster_id
    }
```

- [ ] **Step 4:** Avisos comunes en `backend/app/routers/orders/_helpers.py`. Añadir tras `notify_bot_roll_winner` (línea 404). Todas las importaciones que usan ya están en el archivo (`manager`, `estimate_payout_per_booster`, `get_settings`, `datetime`, `httpx`):

```python
async def notify_web_pending_acceptance(
    order_id: str,
    order_number: str,
    booster_id: str,
    service_name: str | None,
    total_gold: int,
    required_boosters: int,
    invitation_expires_at: datetime | None,
) -> None:
    """Tell the winner's web session that the order waits for their acceptance."""
    await manager.send_personal({
        "type": "booster_assigned",
        "data": {
            "order_id": order_id,
            "order_number": order_number,
            "booster_id": booster_id,
            "service_name": service_name,
            "total_gold": total_gold,
            "payout_amount": estimate_payout_per_booster(
                total_gold, required_boosters, get_settings().booster_earnings_rate_bp
            ),
            "invitation_expires_at": invitation_expires_at.isoformat() if invitation_expires_at else None,
        }
    }, booster_id)


async def notify_bot_assignment(order_number: str, action: str, booster_discord_id: str | None) -> None:
    """Tell the bot that an assignment was accepted, declined or expired."""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/assignment-update",
                json={
                    "order_number": order_number,
                    "action": action,
                    "booster_discord_id": booster_discord_id,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
            response.raise_for_status()
            logger.info("Notified bot of assignment %s: %s", action, order_number)
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of assignment %s for %s: %s", action, order_number, e)
```

`notify_web_pending_acceptance` usa `estimate_payout_per_booster` donde la web usaba `calculate_payout_per_booster` (`rolls.py:384`): es la misma fórmula y no lanza una excepción después del `commit` si el pedido no tiene precio.

- [ ] **Step 5:** `end_roll` de la web. En `backend/app/routers/orders/rolls.py`: borrar la línea 18 (`from app.models.order import OrderBooster, BoosterRole, OrderBoosterStatus`) y la línea 28 (`from app.services.assembly_service import calculate_payout_per_booster, INVITATION_TIMEOUT_MINUTES`), que dejan de usarse en este archivo, añadir `close_roll` a la importación de `app.services.roll_service` que dejó la Task 4, y `notify_web_pending_acceptance` a la de `app.routers.orders._helpers`. Sustituir la función completa (`rolls.py:233-405`) por:

```python
@router.post("/{order_id}/end-roll", response_model=RollWinnerResponse)
async def end_roll(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """End roll period and determine winner (admin only). Highest roll wins."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    closure = await close_roll(db, order, ActorType.ADMIN, user.id)

    # Read everything before commit to avoid MissingGreenlet on expired attributes
    roll_responses = [
        OrderRollResponse(
            id=r.id,
            booster_id=r.booster_id,
            booster_username=r.booster.discord_username if r.booster else None,
            roll_value=r.roll_value,
            rolled_at=r.rolled_at
        )
        for r in closure.rolls
    ]
    winner_id = closure.rolls[0].booster_id if closure.rolls else None
    winner_username = closure.winner.discord_username if closure.winner else None
    winner_discord_id = closure.winner.discord_id if closure.winner else None
    service_name = order.service.name if order.service else None
    order_total_gold = order.total_gold
    order_required_boosters = order.required_boosters

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": str(closure.order_id),
            "order_number": closure.order_number,
        }
    })

    # Notify the assigned booster for single-booster orders (acceptance step)
    if closure.pending_acceptance:
        await notify_web_pending_acceptance(
            str(closure.order_id),
            closure.order_number,
            str(winner_id),
            service_name,
            order_total_gold,
            order_required_boosters,
            closure.invitation_expires_at,
        )

    # Notify bot about winner
    if winner_discord_id:
        background_tasks.add_task(
            notify_bot_roll_winner,
            closure.order_number,
            winner_discord_id,
            closure.winning_roll
        )

    return RollWinnerResponse(
        order_id=closure.order_id,
        order_number=closure.order_number,
        winner_id=winner_id,
        winner_username=winner_username,
        winning_roll=closure.winning_roll,
        all_rolls=roll_responses
    )
```

Comprobar con `grep -n "OrderBooster\|BoosterRole\|INVITATION_TIMEOUT_MINUTES\|calculate_payout_per_booster\|get_settings\|timedelta" backend/app/routers/orders/rolls.py` que cada nombre que siga importado se usa (`timedelta` y `_utc_now_naive` los usa `start_roll`); borrar de las importaciones los que ya no aparezcan en el cuerpo.

- [ ] **Step 6:** `bot_end_roll` y los dos campos nuevos. En `backend/app/routers/bot.py`:

  Importaciones, tras la línea 46 (`from app.services.team_sync import refresh_team`):

```python
from app.services.roll_service import close_roll, pending_invitations
from app.routers.orders._helpers import notify_web_pending_acceptance
```

  (si la Task 4 ya importa de `app.services.roll_service`, ampliar esa línea en vez de duplicarla).

  `BotOrderResponse` (`bot.py:99-119`), añadir al final de la clase:

```python
    pending_acceptance: bool = False
    invitation_expires_at: datetime | None = None
```

  `get_bot_order` (`bot.py:304-374`): antes del `return BotOrderResponse(` añadir

```python
    pending = await pending_invitations(db, [order])
```

  y dentro del constructor, tras `created_at=order.created_at`:

```python
        pending_acceptance=order.id in pending,
        invitation_expires_at=pending.get(order.id),
```

  `list_bot_orders` (`bot.py:446-519`): tras `orders = result.scalars().all()` (línea 475) añadir

```python
    pending = await pending_invitations(db, orders)
```

  y en el diccionario de cada pedido, tras `"cancellation_dm_sent": order.cancellation_dm_sent`:

```python
            "pending_acceptance": order.id in pending,
            "invitation_expires_at": pending[order.id].isoformat() if pending.get(order.id) else None,
```

  Sustituir `bot_end_roll` completa (`bot.py:1561-1663`) por:

```python
@router.post("/orders/{order_number}/end-roll")
async def bot_end_roll(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """End roll period and determine winner. Same rule as the web: close_roll."""
    result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    closure = await close_roll(db, order, ActorType.SYSTEM, None)

    # Read everything before commit to avoid MissingGreenlet on expired attributes
    roll_list = [
        {
            "discord_id": r.booster.discord_id if r.booster else None,
            "username": r.booster.discord_username if r.booster else "Unknown",
            "roll_value": r.roll_value,
        }
        for r in closure.rolls
    ]
    winner = None
    if closure.winner:
        winner = {
            "discord_id": closure.winner.discord_id,
            "username": closure.winner.discord_username,
            "roll_value": closure.winning_roll,
        }
    order_id = str(order.id)
    customer_id = str(order.customer_id) if order.customer_id else None
    booster_id = str(order.booster_id) if order.booster_id else None
    status_value = order.status.value
    required_boosters = order.required_boosters
    assembly_status = order.assembly_status.value if order.assembly_status else None
    service_name = order.service.name if order.service else None
    total_gold = order.total_gold
    expires_at = closure.invitation_expires_at

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {"order_id": order_id, "order_number": closure.order_number},
    })

    if winner is None:
        return {
            "order_number": closure.order_number,
            "winner": None,
            "message": "No boosters rolled. Order returned to confirmed status.",
            "all_rolls": [],
            "status": status_value,
            "pending_acceptance": False,
            "invitation_expires_at": None,
        }

    # Same acceptance notice the web sends when an admin closes the roll there
    if closure.pending_acceptance:
        await notify_web_pending_acceptance(
            order_id, closure.order_number, booster_id, service_name,
            total_gold, required_boosters, expires_at,
        )

    # Broadcast assignment to web clients (manager auto-resolves UUID → discord_id)
    try:
        await manager.notify_order_update(
            {"id": order_id, "order_number": closure.order_number, "status": status_value},
            customer_id,
            booster_id,
        )
    except Exception:
        pass

    return {
        "order_number": closure.order_number,
        "winner": winner,
        "all_rolls": roll_list,
        "status": status_value,
        "required_boosters": required_boosters,
        "assembly_status": assembly_status,
        "pending_acceptance": closure.pending_acceptance,
        "invitation_expires_at": expires_at.isoformat() if expires_at else None,
    }
```

  `OrderBooster`, `BoosterRole`, `OrderBoosterStatus`, `AssemblyService` e `INVITATION_TIMEOUT_MINUTES` siguen importados en `bot.py` porque otros endpoints del archivo los usan; comprobarlo con `grep -n "BoosterRole\.\|AssemblyService()\|INVITATION_TIMEOUT_MINUTES" backend/app/routers/bot.py` y borrar de la importación el que no devuelva ningún uso.

- [ ] **Step 7:** La aceptación en la web avisa al bot. En `backend/app/routers/orders/booster.py`:

  Línea 4: `from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query`.

  Importación de `_helpers` (líneas 36-40):

```python
from app.routers.orders._helpers import (
    _fetch_queue_orders,
    _build_queue_fields,
    _compute_delta,
    notify_bot_assignment,
)
```

  En `accept_assignment` (`booster.py:591-684`), tres cambios exactos. La firma pasa a:

```python
@router.post("/{order_id}/accept-assignment", response_model=OrderResponse)
async def accept_assignment(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
```

  El bloque «Save IDs before commit» (`booster.py:656-659`) pasa a:

```python
    # Save IDs before commit to avoid MissingGreenlet
    customer_id = str(order.customer_id)
    booster_username = user.discord_username
    booster_discord_id = user.discord_id
    order_id_str = str(order.id)
```

  Y justo antes de `return OrderResponse.model_validate(order)` (línea 684):

```python
    # Discord opens the order ticket when the acceptance is announced (decision D1)
    background_tasks.add_task(notify_bot_assignment, order.order_number, "accepted", booster_discord_id)
```

- [ ] **Step 8:** Ejecutar y ver que pasan:

`wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_close.py tests/test_assignment.py tests/test_roll_web.py tests/test_group_workflow.py tests/test_multi_booster.py -q`

Resultado esperado: todo pasa, 0 fallos (13 pruebas nuevas en `test_roll_close.py`). `test_group_workflow.py` cierra un roll de equipo por la ruta del bot y debe seguir igual.

- [ ] **Step 8b:** El bucle de caducidad del bot no toca a los ganadores individuales (hallazgo S6). Desde este commit todo ganador individual de Discord queda invitado, y el bot recorre cada 30 s las invitaciones caducadas (`bot/cogs/recruitment.py:709-723`) y las marca rechazadas sin soltar el pedido (`backend/app/routers/bot.py:2437-2494`), antes de que llegue la tarea del backend, que va cada 60 s (`backend/app/main.py:643`). Sin esta protección el pedido quedaría `CONFIRMED`, con booster y fuera de toda cola. Añadir a `backend/tests/test_roll_close.py`:

```python
async def test_discord_expiry_loop_does_not_list_solo_winners(
    bot_client, db_session, customer_user, booster_user, test_service,
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)
    closed = await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")
    assert closed.status_code == 200, closed.text
    slot = await _slot(db_session, order, booster_user)
    slot.invitation_expires_at = slot.invited_at - timedelta(minutes=1)
    await db_session.commit()

    listed = await bot_client.get("/bot/assembly/expired")

    assert listed.status_code == 200
    assert order.order_number not in {item["order_number"] for item in listed.json()["expired"]}
```

Ejecutar `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_close.py -q -k expiry_loop` y comprobar que falla: el pedido individual aparece en la lista. Después, en `bot_get_expired_invitations` de `backend/app/routers/bot.py`, sustituir la consulta de `bot.py:2410-2420` por:

```python
    result = await db.execute(
        select(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .where(
            OrderBooster.status == OrderBoosterStatus.INVITED,
            OrderBooster.invitation_expires_at < now,
            # Solo assignments are expired by the backend task with the shared rule.
            Order.required_boosters > 1,
        )
        .options(
            joinedload(OrderBooster.order),
            joinedload(OrderBooster.booster),
        )
    )
```

Repetir el comando: `1 passed`. Las invitaciones de equipo siguen caducando como hoy; las individuales las caduca solo `expired_assignment_task`, que sí devuelve el pedido a la cola (`main.py:675-684`).

- [ ] **Step 9:** Pruebas del bot que fallan. Primero, en `bot/tests/test_roll_view.py` (Task 3), la prueba que fija que `finish_roll` abre un ticket para el ganador de un pedido individual describe una respuesta que el backend ya no da: cambiar en ella el pedido y la respuesta simulada de `end_roll` a un pedido de equipo (`make_order(required_boosters=4)` y, en la respuesta, `"required_boosters": 4, "assembly_status": "assembling", "pending_acceptance": False, "invitation_expires_at": None`), que es el único caso que conserva el ticket al cerrar. Es la única prueba de ese archivo que comprueba la creación del ticket.

  Después crear `bot/tests/test_roll_close.py`:

```python
"""Roll closure on Discord: the solo winner is pending acceptance (decision D1)."""
import asyncio
import json

import pytest

import webhook_handlers
from cogs.tickets import (
    build_order_assigned_embed,
    build_pending_dm_embed,
    build_roll_won_embed,
)
from config import Config
from tests.fakes import FakeChannel, FakeMember, FakeMessage

BOOSTER_ID = 123456789012345678
CUSTOMER_ID = 223456789012345678


class FakeRequest:
    def __init__(self, payload, key="test-key"):
        self._payload = payload
        self.headers = {"X-Bot-Key": key}

    async def json(self):
        return self._payload


@pytest.fixture
def no_sleep(monkeypatch):
    async def instant(_seconds):
        return None

    monkeypatch.setattr("cogs.tickets.asyncio.sleep", instant)


def _join(guild, *members):
    """Make the fake guild resolve exactly these members."""
    by_id = {m.id: m for m in members}

    async def fetch_member(member_id):
        return by_id.get(member_id)

    guild.get_member = lambda member_id: by_id.get(member_id)
    guild.fetch_member = fetch_member


def _customer(bot, customer):
    async def fetch_user(_user_id):
        return customer

    bot.fetch_user = fetch_user


def _record_tickets(cog, channel=None):
    calls = []
    channel = channel or FakeChannel(id=4242)

    async def create_order_ticket(guild, order, booster, customer_id):
        calls.append((order["order_number"], booster.id, customer_id))
        return channel

    cog.create_order_ticket = create_order_ticket
    return calls


def _pending_result(order_number):
    return {
        "order_number": order_number,
        "winner": {"discord_id": str(BOOSTER_ID), "username": "Ana", "roll_value": 87},
        "all_rolls": [
            {"discord_id": str(BOOSTER_ID), "username": "Ana", "roll_value": 87},
            {"discord_id": "333", "username": "Ben", "roll_value": 12},
        ],
        "status": "confirmed",
        "required_boosters": 1,
        "assembly_status": None,
        "pending_acceptance": True,
        "invitation_expires_at": "2026-12-26T10:30:00",
    }


def test_pending_dm_embed_has_the_canonical_text(make_order, monkeypatch):
    monkeypatch.setattr(Config, "FRONTEND_URL", "https://example.test")
    order = make_order(order_number="WOW-0001", service_name="Mythic+ 10", booster_earnings=65000,
                       character_name="Thrall", character_realm="Silvermoon")

    embed = build_pending_dm_embed(order)

    assert embed.title == "🎉 You won the roll!"
    assert embed.description == (
        "You won the roll for order **WOW-0001**. "
        "Accept it within 30 minutes or it goes back to the queue."
    )
    assert [(f.name, f.value) for f in embed.fields] == [
        ("Service", "Mythic+ 10"),
        ("Your Earnings", "65,000g"),
        ("Character", "Thrall-Silvermoon"),
        ("Accept or decline", "[Open your assigned orders](https://example.test/booster/assigned)"),
    ]
    assert embed.footer.text == "Order WOW-0001"


async def test_solo_winner_is_announced_as_pending_acceptance(
    booster_cog, fake_api, fake_bot, fake_guild, make_order, make_roll_view, no_sleep,
):
    order = make_order(order_number="WOW-0001", customer_discord_id=str(CUSTOMER_ID))
    view = make_roll_view(order)
    winner = FakeMember(BOOSTER_ID, "Ana")
    customer = FakeMember(CUSTOMER_ID, "Customer")
    _join(fake_guild, winner)
    _customer(fake_bot, customer)
    tickets = _record_tickets(booster_cog)
    announcement = FakeMessage(content="Ana rolled 87")
    view.roll_messages.append(announcement)
    fake_api.responses["end_roll"] = _pending_result("WOW-0001")

    await view.finish_roll(fake_guild, 0)

    assert tickets == []
    assert fake_api.called("update_order") == []
    embed = view.message.edits[-1]["embed"]
    assert embed.title == "🎲 Roll Won: WOW-0001"
    assert embed.description == "**Ana** won the roll with **87**. Pending acceptance."
    assert embed.footer.text == "The winner has 30 minutes to accept."
    assert [f.name for f in embed.fields] == ["Service", "Region", "Winner", "All Rolls"]
    assert embed.fields[3].value == "🏆 Ana: **87**\n🎲 Ben: **12**"
    dm = winner.dms[-1]["embed"]
    assert dm.title == "🎉 You won the roll!"
    assert dm.footer.text == "Order WOW-0001"
    assert customer.dms == []
    assert view.message.deleted is False
    assert announcement.deleted is True


async def test_check_orders_leaves_a_pending_winner_alone(
    booster_cog, fake_api, fake_guild, make_order, monkeypatch,
):
    monkeypatch.setattr(Config, "GUILD_ID", 1)
    order = make_order(
        order_number="WOW-0002", status="confirmed", booster_id="b-uuid",
        booster_discord_id=str(BOOSTER_ID), pending_acceptance=True,
        invitation_expires_at="2026-12-26T10:30:00",
    )
    fake_api.responses["list_orders"] = lambda status=None, **kw: [order] if status == "confirmed" else []
    _join(fake_guild, FakeMember(BOOSTER_ID, "Ana"))
    tickets = _record_tickets(booster_cog)

    await booster_cog.check_orders_task()

    assert tickets == []
    assert fake_api.called("update_order") == []
    assert "WOW-0002" not in booster_cog.posted_orders


async def test_check_orders_still_starts_a_preassigned_order(
    booster_cog, fake_api, fake_bot, fake_guild, make_order, monkeypatch,
):
    monkeypatch.setattr(Config, "GUILD_ID", 1)
    order = make_order(
        order_number="WOW-0003", status="confirmed", booster_id="b-uuid",
        booster_discord_id=str(BOOSTER_ID), customer_discord_id=str(CUSTOMER_ID),
        discord_channel_id=None, pending_acceptance=False,
    )
    fake_api.responses["list_orders"] = lambda status=None, **kw: [order] if status == "confirmed" else []
    _join(fake_guild, FakeMember(BOOSTER_ID, "Ana"))
    _customer(fake_bot, FakeMember(CUSTOMER_ID, "Customer"))
    tickets = _record_tickets(booster_cog)

    await booster_cog.check_orders_task()

    assert tickets == [("WOW-0003", BOOSTER_ID, CUSTOMER_ID)]
    assert fake_api.called("update_order") == [
        (("WOW-0003", {"status": "in_progress", "discord_channel_id": "4242"}), {}),
    ]
    assert "WOW-0003" in booster_cog.posted_orders


async def test_roll_winner_webhook_opens_no_ticket_for_a_pending_winner(
    booster_cog, fake_api, fake_bot, fake_guild, make_order, monkeypatch,
):
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    monkeypatch.setattr(Config, "GUILD_ID", 1)
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    order = make_order(order_number="WOW-0004", status="confirmed", pending_acceptance=True)
    fake_api.responses["get_order"] = order
    winner = FakeMember(BOOSTER_ID, "Ana")
    _join(fake_guild, winner)
    tickets = _record_tickets(booster_cog)

    response = await webhook_handlers.handle_roll_winner(FakeRequest({
        "order_number": "WOW-0004", "winner_discord_id": str(BOOSTER_ID), "roll_value": 87,
    }))

    assert response.status == 200
    assert json.loads(response.text) == {
        "success": True, "ticket_channel_id": None, "pending_acceptance": True,
    }
    assert tickets == []
    assert fake_api.called("update_order") == []
    assert winner.dms[-1]["embed"].title == "🎉 You won the roll!"
    assert winner.dms[-1]["embed"].footer.text == "Order WOW-0004"


async def test_find_roll_message_scans_the_orders_channel(
    booster_cog, fake_bot, fake_guild, orders_channel, monkeypatch,
):
    monkeypatch.setattr(Config, "GUILD_ID", 1)
    monkeypatch.setattr(Config, "ORDER_CHANNEL_ID", orders_channel.id)
    fake_guild.get_channel = lambda channel_id: orders_channel if channel_id == orders_channel.id else None
    other = FakeMessage(embed=build_order_assigned_embed("WOW-0009", "Ben"))
    other.author = fake_bot.user
    wanted = FakeMessage(embed=build_roll_won_embed(
        {"order_number": "WOW-0005", "service_name": "Mythic+ 10", "region": "eu"},
        {"discord_id": str(BOOSTER_ID), "username": "Ana", "roll_value": 87},
        [{"discord_id": str(BOOSTER_ID), "username": "Ana", "roll_value": 87}],
    ))
    wanted.author = fake_bot.user
    orders_channel.sent.extend([wanted, other])

    assert await booster_cog.find_roll_message("WOW-0005") is wanted
    assert await booster_cog.find_roll_message("WOW-0404") is None


async def test_accepted_assignment_opens_the_ticket_once(
    booster_cog, fake_api, fake_bot, fake_guild, make_order, monkeypatch, no_sleep,
):
    monkeypatch.setattr(Config, "GUILD_ID", 1)
    order = make_order(
        order_number="WOW-0006", status="in_progress", booster_discord_id=str(BOOSTER_ID),
        customer_discord_id=str(CUSTOMER_ID), discord_channel_id=None,
    )
    fake_api.responses["get_order"] = order
    booster = FakeMember(BOOSTER_ID, "Ana")
    customer = FakeMember(CUSTOMER_ID, "Customer")
    _join(fake_guild, booster)
    _customer(fake_bot, customer)
    tickets = _record_tickets(booster_cog)
    roll_message = FakeMessage()

    async def find_roll_message(_order_number):
        return roll_message

    booster_cog.find_roll_message = find_roll_message

    await booster_cog.on_assignment_update("WOW-0006", "accepted", str(BOOSTER_ID))
    await booster_cog.on_assignment_update("WOW-0006", "accepted", str(BOOSTER_ID))
    await asyncio.gather(*list(booster_cog._cleanup_tasks))

    assert tickets == [("WOW-0006", BOOSTER_ID, CUSTOMER_ID)]
    assert fake_api.called("update_order") == [(("WOW-0006", {"discord_channel_id": "4242"}), {})]
    assert booster.dms[-1]["embed"].title == "🎯 Order Ready to Start!"
    assert customer.dms[-1]["embed"].title == "Booster Assigned!"
    assigned = roll_message.edits[-1]["embed"]
    assert assigned.title == "🎉 Order Assigned: WOW-0006"
    assert assigned.description == "**Ana** accepted the order."
    assert roll_message.deleted is True


async def test_assignment_webhook_dispatches_to_the_cog(booster_cog, fake_bot, monkeypatch):
    monkeypatch.setattr(Config, "BOT_API_KEY", "test-key")
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    seen = []

    async def on_assignment_update(order_number, action, booster_discord_id):
        seen.append((order_number, action, booster_discord_id))

    booster_cog.on_assignment_update = on_assignment_update

    ok = await webhook_handlers.handle_assignment_update(FakeRequest({
        "order_number": "WOW-0007", "action": "accepted", "booster_discord_id": str(BOOSTER_ID),
    }))
    unknown = await webhook_handlers.handle_assignment_update(FakeRequest({
        "order_number": "WOW-0007", "action": "promoted", "booster_discord_id": str(BOOSTER_ID),
    }))
    unauthorized = await webhook_handlers.handle_assignment_update(FakeRequest({
        "order_number": "WOW-0007", "action": "accepted", "booster_discord_id": str(BOOSTER_ID),
    }, key="wrong"))

    assert ok.status == 200
    assert unknown.status == 400
    assert unauthorized.status == 401
    assert seen == [("WOW-0007", "accepted", str(BOOSTER_ID))]
```

- [ ] **Step 10:** Ejecutarlas y comprobar que fallan:

`wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot tests/test_roll_close.py -q`

Resultado esperado: error de colección, `ImportError: cannot import name 'build_order_assigned_embed' from 'cogs.tickets'`. (Sin esa importación fallarían una a una: el ticket se crea en `finish_roll` y en `handle_roll_winner`, `check_orders_task` hace `PATCH` a `in_progress` con el pedido pendiente, y `on_assignment_update`, `find_roll_message` y `handle_assignment_update` no existen. `test_check_orders_still_starts_a_preassigned_order` es la única que ya describe el comportamiento actual.)

- [ ] **Step 11:** Textos y constructores puros. En `bot/cogs/tickets.py`, tras `logger = logging.getLogger(__name__)` (línea 14):

```python
def build_pending_dm_embed(order: dict) -> discord.Embed:
    """DM for the winner of a solo roll, who still has to accept the order."""
    number = order["order_number"]
    embed = discord.Embed(
        title="🎉 You won the roll!",
        description=(
            f"You won the roll for order **{number}**. "
            "Accept it within 30 minutes or it goes back to the queue."
        ),
        color=discord.Color.green(),
    )
    embed.add_field(name="Service", value=order.get("service_name", "Unknown"), inline=True)
    embed.add_field(name="Your Earnings", value=f"{order.get('booster_earnings', 0):,}g", inline=True)
    embed.add_field(
        name="Character",
        value=f"{order.get('character_name', 'Unknown')}-{order.get('character_realm', 'Unknown')}",
        inline=False,
    )
    embed.add_field(
        name="Accept or decline",
        value=f"[Open your assigned orders]({Config.FRONTEND_URL}/booster/assigned)",
        inline=False,
    )
    embed.set_footer(text=f"Order {number}")
    return embed


def build_roll_won_embed(order: dict, winner: dict, rolls: list[dict]) -> discord.Embed:
    """Channel embed for a closed solo round: there is a winner, pending acceptance."""
    winner_id = winner.get("discord_id")
    username = winner.get("username", "Unknown")
    roll_value = winner.get("roll_value", 0)
    embed = discord.Embed(
        title=f"🎲 Roll Won: {order['order_number']}",
        description=f"**{username}** won the roll with **{roll_value}**. Pending acceptance.",
        color=discord.Color.blue(),
    )
    embed.add_field(name="Service", value=order.get("service_name", "Unknown"), inline=True)
    embed.add_field(name="Region", value=str(order.get("region", "")).upper(), inline=True)
    embed.add_field(
        name="Winner",
        value=f"{f'<@{winner_id}>' if winner_id else username} (🎲 {roll_value})",
        inline=True,
    )
    sorted_rolls = sorted(rolls, key=lambda x: x.get("roll_value", 0), reverse=True)
    rollers_text = "\n".join(
        f"{'🏆' if r.get('discord_id') == winner_id else '🎲'} {r.get('username', 'Unknown')}: **{r.get('roll_value', 0)}**"
        for r in sorted_rolls
    )
    embed.add_field(name="All Rolls", value=rollers_text or "No rolls", inline=False)
    embed.set_footer(text="The winner has 30 minutes to accept.")
    return embed


def build_order_assigned_embed(
    order_number: str, username: str, ticket_mention: str | None = None
) -> discord.Embed:
    """Channel embed once the winner accepted the order."""
    embed = discord.Embed(
        title=f"🎉 Order Assigned: {order_number}",
        description=f"**{username}** accepted the order.",
        color=discord.Color.green(),
    )
    if ticket_mention:
        embed.add_field(name="Ticket", value=ticket_mention, inline=False)
    return embed
```

- [ ] **Step 12:** `finish_roll` sin ticket para el ganador individual. En `OrderRollView` (`bot/cogs/tickets.py`), sustituir el método completo `finish_roll` (`tickets.py:664-849`) por estos dos métodos. La rama de equipo es el código actual sin cambios; la limpieza de mensajes pasa a `cleanup_messages`:

```python
    async def cleanup_messages(self, keep_main: bool = False) -> None:
        """Delete the roll messages 20 seconds after closing to keep the channel clean.

        With keep_main the roll message itself stays: it is the announcement
        that the winner still has to accept.
        """
        await asyncio.sleep(20)
        deleted_count = 0

        if not keep_main:
            try:
                if self.message:
                    await self.message.delete()
                    deleted_count += 1
            except (discord.NotFound, discord.Forbidden):
                pass
            except discord.HTTPException as e:
                logger.warning("[OrderRoll] Error deleting main message: %s", e)

        # Delete all "X rolled!" announcement messages
        for msg in self.roll_messages:
            try:
                await msg.delete()
                deleted_count += 1
            except (discord.NotFound, discord.Forbidden):
                pass
            except discord.HTTPException as e:
                logger.warning("[OrderRoll] Error deleting roll message: %s", e)

        logger.info("[OrderRoll] Cleaned up %s messages for order %s", deleted_count, self.order["order_number"])

    async def finish_roll(self, guild: discord.Guild, delay: float = 10):
        """Close the shared web/Discord round at the API's deadline."""
        await asyncio.sleep(delay)
        self.cog._active_roll_views.pop(self.order["order_number"], None)

        # Disable the button
        for child in self.children:
            child.disabled = True

        # Call backend API to end roll and get winner
        result = await self.api.end_roll(self.order["order_number"])
        self.stop()

        if not result:
            # Fallback: No winner
            try:
                embed = discord.Embed(
                    title=f"❌ Roll Failed: {self.order['order_number']}",
                    description="Failed to determine winner. Please contact an admin.",
                    color=discord.Color.red()
                )
                await self.message.edit(embed=embed, view=self)
            except Exception:
                pass
            return

        winner_data = result.get("winner")
        all_rolls = result.get("all_rolls", [])

        if not winner_data:
            # No one rolled
            try:
                embed = discord.Embed(
                    title=f"⏰ Roll Expired: {self.order['order_number']}",
                    description="No boosters rolled for this order.",
                    color=discord.Color.orange()
                )
                await self.message.edit(embed=embed, view=self)
            except Exception:
                pass
            return

        # Get winner Discord member
        winner_discord_id = winner_data.get("discord_id")
        winner_roll_value = winner_data.get("roll_value", 0)
        winner_username = winner_data.get("username", "Unknown")

        try:
            winner = await guild.fetch_member(int(winner_discord_id))
        except Exception:
            winner = None

        if result.get("pending_acceptance"):
            # Decision D1: the winner of a solo roll is invited, not assigned.
            # No ticket and no "Booster Assigned!" until the backend announces
            # the acceptance (BoosterCog.on_assignment_update).
            try:
                await self.message.edit(
                    embed=build_roll_won_embed(self.order, winner_data, all_rolls), view=self
                )
            except Exception:
                pass
            if winner:
                await self.cog.send_pending_acceptance_dm(winner, self.order)
            await self.cleanup_messages(keep_main=True)
            return

        # Team order: the winner leads the group and gets the ticket now.
        ticket_channel = None
        if winner:
            ticket_channel = await self.cog.create_order_ticket(
                guild,
                self.order,
                winner,
                int(self.order["customer_discord_id"])
            )

            # Update order with ticket channel ID
            if ticket_channel:
                await self.api.update_order(self.order["order_number"], {
                    "discord_channel_id": str(ticket_channel.id)
                })

        # For multi-booster orders, post the initial group assembly embed
        required_boosters = self.order.get("required_boosters", 1)
        if required_boosters > 1 and ticket_channel and winner:
            recruitment_cog = self.bot.get_cog("RecruitmentCog")
            if recruitment_cog:
                await recruitment_cog.update_group_embed(
                    self.order["order_number"], ticket_channel
                )
                await ticket_channel.send(
                    f"{winner.mention} You are the lead booster for this group order. "
                    f"This order requires **{required_boosters}** boosters. "
                    f"Use `/invite @user1 @user2` to invite boosters to fill the remaining slots."
                )

        # Update embed with winner - show all rolls sorted by value
        embed = discord.Embed(
            title=f"🎉 Order Assigned: {self.order['order_number']}",
            description=f"**{winner_username}** won with a roll of **{winner_roll_value}**!",
            color=discord.Color.green()
        )
        embed.add_field(name="Service", value=self.order["service_name"], inline=True)
        embed.add_field(name="Region", value=self.order["region"].upper(), inline=True)
        embed.add_field(name="Winner", value=f"{winner.mention if winner else winner_username} (🎲 {winner_roll_value})", inline=True)

        # Show all rollers with their values
        sorted_rolls = sorted(all_rolls, key=lambda x: x.get("roll_value", 0), reverse=True)
        rollers_text = "\n".join([
            f"{'🏆' if r.get('discord_id') == winner_discord_id else '🎲'} {r.get('username', 'Unknown')}: **{r.get('roll_value', 0)}**"
            for r in sorted_rolls
        ])
        embed.add_field(name="All Rolls", value=rollers_text or "No rolls", inline=False)

        if ticket_channel:
            embed.add_field(name="Ticket", value=ticket_channel.mention, inline=False)

        try:
            await self.message.edit(embed=embed, view=self)
        except Exception:
            pass

        # Notify winner via DM
        if not winner:
            return
        try:
            booster_earnings = self.order["booster_earnings"]

            winner_embed = discord.Embed(
                title="🎉 You won the roll!",
                description=f"You have been assigned to order **{self.order['order_number']}**",
                color=discord.Color.green()
            )
            winner_embed.add_field(name="Service", value=self.order["service_name"], inline=True)
            winner_embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
            winner_embed.add_field(name="Character", value=f"{self.order['character_name']}-{self.order['character_realm']}", inline=False)
            if required_boosters > 1:
                winner_embed.add_field(
                    name="Group Order",
                    value=(
                        f"This order requires **{required_boosters}** boosters. "
                        f"You are the lead. Use `/invite` in the ticket channel to recruit your team."
                    ),
                    inline=False,
                )
            if ticket_channel:
                winner_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
            await winner.send(embed=winner_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", winner.id)
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(self.order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Booster Assigned!",
                    description=f"**{winner.display_name}** has been assigned to your order **{self.order['order_number']}**",
                    color=discord.Color.green()
                )
                customer_embed.add_field(
                    name="Track Your Order",
                    value=f"[View on website]({Config.FRONTEND_URL}/lookup?order={self.order['order_number']})",
                    inline=False,
                )
                if ticket_channel:
                    customer_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
                await customer.send(embed=customer_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM customer %s - DMs disabled", self.order.get("customer_discord_id"))
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Failed to DM customer: %s", e)

        await self.cleanup_messages()
```

- [ ] **Step 13:** `BoosterCog`: no saltarse la aceptación y abrir el ticket al aceptar. En `bot/cogs/tickets.py`:

  En `BoosterCog.__init__` (`tickets.py:859-860`), tras `self.processed_cancellations: set[str] = set()` añadir:

```python
        self.accepted_orders: set[str] = set()  # Orders whose acceptance was already announced
        self._cleanup_tasks: set[asyncio.Task] = set()  # Delayed deletions of roll messages
```

  (la fixture `booster_cog` de la Task 3 construye el cog con su `__init__` real, así que los atributos existen en las pruebas).

  En `cog_unload` (`tickets.py:865-872`), antes de `self.check_stale_payout_tickets_task.cancel()`:

```python
        for task in self._cleanup_tasks:
            task.cancel()
```

  En `check_orders_task`, sustituir (`tickets.py:895-902`)

```python
                # Check if booster is pre-assigned
                if order.get("booster_id"):
                    # A roll winner on a group is recruiting, even after a bot restart.
                    if order.get("required_boosters", 1) > 1:
                        continue
                    # Skip if already processed
                    if order["order_number"] in self.posted_orders:
                        continue
```

  por

```python
                # Check if booster is pre-assigned
                if order.get("booster_id"):
                    # A roll winner on a group is recruiting, even after a bot restart.
                    if order.get("required_boosters", 1) > 1:
                        continue
                    # Decision D1: a roll winner who has not accepted yet is not
                    # started from here. The ticket opens when the backend
                    # announces the acceptance (on_assignment_update).
                    if order.get("pending_acceptance"):
                        continue
                    # Skip if already processed
                    if order["order_number"] in self.posted_orders:
                        continue
```

  El resto de esa rama (pedidos con booster y sin invitación pendiente, es decir, los preasignados con `/admin assign`) no cambia.

  Tras `create_order_ticket` (después de `tickets.py:1346`, antes de `sync_roll`) añadir:

```python
    async def find_roll_message(self, order_number: str):
        """The message of an order's roll: the live view's, else found in the channel."""
        view = self._active_roll_views.get(order_number)
        if view and view.message:
            return view.message
        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild or not Config.ORDER_CHANNEL_ID:
            return None
        channel = guild.get_channel(Config.ORDER_CHANNEL_ID)
        if not channel:
            return None
        suffix = f": {order_number}"
        async for previous in channel.history(limit=50):
            if (
                previous.author == self.bot.user
                and previous.embeds
                and (previous.embeds[0].title or "").endswith(suffix)
            ):
                return previous
        return None

    async def send_pending_acceptance_dm(self, member, order: dict) -> bool:
        """DM the winner of a solo roll that the order waits for their acceptance."""
        try:
            await member.send(embed=build_pending_dm_embed(order))
            return True
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", member.id)
            return False
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)
            return False

    async def open_accepted_order(self, guild, order: dict, booster) -> discord.TextChannel | None:
        """Open the order ticket once the booster accepted, and tell booster and customer."""
        order_number = order["order_number"]
        ticket_channel = await self.create_order_ticket(
            guild, order, booster, int(order["customer_discord_id"])
        )
        if ticket_channel:
            await self.api.update_order(order_number, {"discord_channel_id": str(ticket_channel.id)})

        try:
            booster_embed = discord.Embed(
                title="🎯 Order Ready to Start!",
                description=f"You accepted order **{order_number}**. It is now in progress.",
                color=discord.Color.green()
            )
            booster_embed.add_field(name="Service", value=order.get("service_name", "Unknown"), inline=True)
            booster_embed.add_field(name="Your Earnings", value=f"{order.get('booster_earnings', 0):,}g", inline=True)
            booster_embed.add_field(
                name="Character",
                value=f"{order.get('character_name', 'Unknown')}-{order.get('character_realm', 'Unknown')}",
                inline=False,
            )
            booster_embed.add_field(
                name="Dashboard",
                value=f"[View on website]({Config.FRONTEND_URL}/booster/assigned)",
                inline=False,
            )
            if ticket_channel:
                booster_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
            await booster.send(embed=booster_embed)
        except discord.Forbidden:
            logger.warning("[Assignment] Cannot DM booster for %s - DMs disabled", order_number)
        except discord.HTTPException as e:
            logger.error("[Assignment] Failed to DM booster for %s: %s", order_number, e)

        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Booster Assigned!",
                    description=f"**{booster.display_name}** has been assigned to your order **{order_number}**",
                    color=discord.Color.green()
                )
                customer_embed.add_field(
                    name="Track Your Order",
                    value=f"[View on website]({Config.FRONTEND_URL}/lookup?order={order_number})",
                    inline=False,
                )
                if ticket_channel:
                    customer_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
                await customer.send(embed=customer_embed)
        except discord.Forbidden:
            logger.warning("[Assignment] Cannot DM customer for %s - DMs disabled", order_number)
        except discord.HTTPException as e:
            logger.warning("[Assignment] Failed to DM customer for %s: %s", order_number, e)

        return ticket_channel

    async def _delete_roll_message_later(self, message, delay: float = 20) -> None:
        await asyncio.sleep(delay)
        try:
            await message.delete()
        except (discord.NotFound, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("[Assignment] Error deleting roll message: %s", e)

    async def announce_assignment_accepted(self, order_number: str, booster_discord_id: str | None) -> None:
        """The winner accepted: open the ticket and close the roll announcement. Runs once per order."""
        if order_number in self.accepted_orders:
            return
        self.accepted_orders.add(order_number)

        guild = self.bot.get_guild(Config.GUILD_ID)
        order = await self.api.get_order(order_number) if guild else None
        if not guild or not order:
            # Nothing was done: let a retry of the webhook try again.
            self.accepted_orders.discard(order_number)
            logger.warning("[Assignment] Cannot announce acceptance of %s (guild or order missing)", order_number)
            return

        # A retried webhook after a restart must not open a second ticket.
        existing = order.get("discord_channel_id")
        if existing:
            channel = guild.get_channel(int(existing))
            if channel is not None and getattr(channel, "name", "") == f"order-{order_number.lower()}":
                return

        discord_id = booster_discord_id or order.get("booster_discord_id")
        booster = None
        if discord_id:
            try:
                booster = guild.get_member(int(discord_id)) or await guild.fetch_member(int(discord_id))
            except (ValueError, discord.HTTPException):
                booster = None
        if not booster:
            logger.warning("[Assignment] Booster %s of %s is not in the guild", discord_id, order_number)
            return

        ticket_channel = await self.open_accepted_order(guild, order, booster)

        message = await self.find_roll_message(order_number)
        if message:
            try:
                await message.edit(
                    embed=build_order_assigned_embed(
                        order_number,
                        booster.display_name,
                        ticket_channel.mention if ticket_channel else None,
                    ),
                    view=None,
                )
            except discord.HTTPException as e:
                logger.warning("[Assignment] Could not update roll message of %s: %s", order_number, e)
            task = asyncio.create_task(self._delete_roll_message_later(message))
            self._cleanup_tasks.add(task)
            task.add_done_callback(self._cleanup_tasks.discard)

    async def on_assignment_update(self, order_number: str, action: str, booster_discord_id: str | None) -> None:
        """React to an assignment decision announced by the backend."""
        if action == "accepted":
            await self.announce_assignment_accepted(order_number, booster_discord_id)
```

- [ ] **Step 14:** Webhooks del bot. En `bot/webhook_handlers.py`, sustituir `handle_roll_winner` completa (`webhook_handlers.py:2021-2125`) por estas dos funciones:

```python
async def handle_roll_winner(request):
    """Handle roll winner webhook from backend.

    Solo order: the winner is pending acceptance, so only the DM is sent and
    the ticket waits for /webhook/assignment-update. Team order: the winner
    leads the group and gets the ticket now.
    """
    try:
        # Verify API key
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        order_number = data.get("order_number")
        winner_discord_id = data.get("winner_discord_id")
        roll_value = data.get("roll_value", 0)

        logger.info("[Webhook] Roll winner: %s - Winner: %s with roll %s", order_number, winner_discord_id, roll_value)

        if not order_number or not winner_discord_id:
            return web.json_response({"error": "Missing order_number or winner_discord_id"}, status=400)

        if not _validate_discord_id(winner_discord_id):
            logger.warning("[Webhook] Invalid winner_discord_id: %s", winner_discord_id)
            return web.json_response({"error": "Invalid winner_discord_id"}, status=400)

        guild = _bot.get_guild(Config.GUILD_ID)
        if not guild:
            logger.error("[Webhook] Guild not found: %s", Config.GUILD_ID)
            return web.json_response({"error": "Guild not found"}, status=500)

        # Get the booster cog for ticket creation
        booster_cog = _bot.get_cog("BoosterCog")
        if not booster_cog:
            logger.error("[Webhook] BoosterCog not found")
            return web.json_response({"error": "BoosterCog not found"}, status=500)

        # Get order details from API
        order = await booster_cog.api.get_order(order_number)
        if not order:
            logger.error("[Webhook] Order not found: %s", order_number)
            return web.json_response({"error": "Order not found"}, status=404)

        # Get the winner member
        try:
            winner = guild.get_member(int(winner_discord_id))
            if not winner:
                winner = await guild.fetch_member(int(winner_discord_id))
        except discord.HTTPException as e:
            logger.warning("[Webhook] Could not find winner member %s: %s", winner_discord_id, e)
            winner = None

        if order.get("pending_acceptance"):
            # Decision D1: invited, not assigned. No ticket until acceptance.
            if winner:
                await booster_cog.send_pending_acceptance_dm(winner, order)
            return web.json_response({
                "success": True,
                "ticket_channel_id": None,
                "pending_acceptance": True,
            })

        ticket_channel = None
        if winner:
            # Create ticket channel
            customer_discord_id = order.get("customer_discord_id")
            if customer_discord_id:
                ticket_channel = await booster_cog.create_order_ticket(
                    guild,
                    order,
                    winner,
                    int(customer_discord_id)
                )

                # Update order with ticket channel ID
                if ticket_channel:
                    await booster_cog.api.update_order(order_number, {
                        "discord_channel_id": str(ticket_channel.id)
                    })
                    logger.info("[Webhook] Created ticket channel %s for %s", ticket_channel.id, order_number)

            booster_earnings = order["booster_earnings"]

            # Send DM to winner
            try:
                winner_embed = discord.Embed(
                    title="\U0001f389 You won the roll!",
                    description=f"You have been assigned to order **{order_number}**",
                    color=discord.Color.green()
                )
                winner_embed.add_field(name="Service", value=order.get("service_name", "Unknown"), inline=True)
                winner_embed.add_field(name="\U0001f4b0 Your Earnings", value=f"{booster_earnings:,}g", inline=True)
                winner_embed.add_field(name="\U0001f3b2 Your Roll", value=str(roll_value), inline=True)
                winner_embed.add_field(
                    name="Character",
                    value=f"{order.get('character_name', 'Unknown')}-{order.get('character_realm', 'Unknown')} ({order.get('region', 'EU').upper()})",
                    inline=False
                )
                if ticket_channel:
                    winner_embed.add_field(name="Ticket", value=ticket_channel.mention, inline=False)
                winner_embed.set_footer(text="Good luck with the boost!")
                await winner.send(embed=winner_embed)
                logger.info("[Webhook] Sent roll winner DM to %s", winner_discord_id)
            except discord.Forbidden:
                logger.warning("[Webhook] Cannot DM winner %s - DMs disabled", winner_discord_id)
            except discord.HTTPException as e:
                logger.error("[Webhook] Failed to DM winner: %s", e)

        return web.json_response({
            "success": True,
            "ticket_channel_id": str(ticket_channel.id) if ticket_channel else None
        })

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Roll winner bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Roll winner error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)


ASSIGNMENT_ACTIONS = ("accepted",)


async def handle_assignment_update(request):
    """Handle an assignment decision announced by the backend (accepted)."""
    try:
        api_key = request.headers.get("X-Bot-Key")
        if not _verify_api_key(api_key):
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        order_number = data.get("order_number")
        action = data.get("action")
        booster_discord_id = data.get("booster_discord_id")

        if not order_number or action not in ASSIGNMENT_ACTIONS:
            return web.json_response({"error": "Missing order_number or unknown action"}, status=400)

        if booster_discord_id and not _validate_discord_id(booster_discord_id):
            logger.warning("[Webhook] Invalid booster_discord_id: %s", booster_discord_id)
            return web.json_response({"error": "Invalid booster_discord_id"}, status=400)

        booster_cog = _bot.get_cog("BoosterCog")
        if not booster_cog:
            logger.error("[Webhook] BoosterCog not found")
            return web.json_response({"error": "BoosterCog not found"}, status=500)

        logger.info("[Webhook] Assignment %s: %s", action, order_number)
        await booster_cog.on_assignment_update(order_number, action, booster_discord_id)
        return web.json_response({"success": True})

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        logger.warning("[Webhook] Assignment update bad payload: %s", e)
        return web.json_response({"error": "Invalid request payload"}, status=400)
    except Exception as e:
        logger.error("[Webhook] Assignment update error: %s", e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)
```

  En `bot/webhook_server.py`, la línea 20 de la importación pasa de `    handle_roll_winner, handle_team_update,` a:

```python
    handle_roll_winner, handle_team_update, handle_assignment_update,
```

  y tras la línea 108 (`app.router.add_post("/webhook/roll-winner", handle_roll_winner)`):

```python
    app.router.add_post("/webhook/assignment-update", handle_assignment_update)
```

- [ ] **Step 15:** Ejecutar las pruebas del bot y ver que pasan:

`wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot -q`

Resultado esperado: toda la batería del bot pasa, incluidas las 9 de `tests/test_roll_close.py` y la prueba de `tests/test_roll_view.py` adaptada a equipo en el Step 9. 0 fallos.

- [ ] **Step 16:** Batería completa de backend:

`wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test -q`

Resultado esperado: 0 fallos y, como mínimo, las 899 de la línea base más las pruebas añadidas en las Tasks 4 y 5 (14 en esta). Si falla una prueba antigua que cerraba un roll individual por `/bot/orders/{n}/end-roll` y esperaba `in_progress`, esa prueba describía la regla retirada: se ajusta a `confirmed` más `accept-assignment`, y se anota en el commit.

- [ ] **Step 17:** Commit y push:

```bash
git add backend/app/services/roll_service.py backend/app/routers/orders/rolls.py backend/app/routers/bot.py backend/app/routers/orders/_helpers.py backend/app/routers/orders/booster.py backend/tests/test_roll_close.py bot/cogs/tickets.py bot/webhook_handlers.py bot/webhook_server.py bot/tests/test_roll_close.py bot/tests/test_roll_view.py
git commit -m "$(cat <<'EOF'
fix: close a roll the same way from the web and from Discord

The same roll ended differently depending on who closed it: the web left
the solo winner invited with 30 minutes to accept, Discord started the
order at once. Both routes now call close_roll, which keeps the web rule.
The bot no longer opens the ticket at roll end, no longer moves a pending
winner to in_progress, announces "pending acceptance" with the link to
/booster/assigned, and opens the ticket when the backend announces the
acceptance. A former slot of the winner is reused instead of violating
uq_order_booster.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
EOF
)"
git push origin codex/entorno-local-aislado
```

### Task 6: El backend cierra los rolls vencidos

Decisión D2: el plazo del roll vive en el pedido (`roll_ends_at`) y lo hace cumplir el backend. Hasta aquí lo cerraba un temporizador en la memoria del bot (`bot/cogs/tickets.py:654-674`), que se pierde al reiniciar y no existe si el roll se hizo en la web. Esta tarea añade la tarea de fondo que cierra, el aviso con el estado completo (`/webhook/roll-state`) y la función pura que pinta el embed, y quita el temporizador del bot.

Cambio respecto al reparto inicial: la función pura de pintado (`bot/roll_embed.py`) nace aquí y no en la tarea 7, porque el bot ya necesita pintar el cierre a partir del estado que le llega. La tarea 7 solo extiende su uso a cada roll.

**Files:**
- Create: `backend/tests/test_roll_expiry.py`, `bot/roll_embed.py`, `bot/tests/test_roll_embed.py`, `bot/tests/test_roll_state.py`
- Modify: `backend/app/services/roll_service.py` (añade `roll_state`), `backend/app/routers/orders/_helpers.py` (tras `notify_bot_roll_winner`, `_helpers.py:387-403`), `backend/app/main.py` (tras `expired_assignment_task`, `main.py:630-718`; arranque `main.py:1157-1159`; parada `main.py:1197-1202`), `bot/cogs/tickets.py` (`OrderRollView` `tickets.py:513-849`, `BoosterCog.__init__` y `cog_unload` `tickets.py:853-872`, bloque de reenganche `tickets.py:878-884`, `sync_roll` y `post_order_for_roll` `tickets.py:1348-1432`), `bot/webhook_handlers.py` (tras `handle_team_update`, `webhook_handlers.py:2005-2018`), `bot/webhook_server.py:20,108-110`
- Replace: `bot/tests/test_roll_view.py` (las pruebas fijadas en las tareas 3 a 5 que llaman a `finish_roll`, `arm_timer` o `update_embed`)

**Interfaces:**
- Consumes: `roll_service.close_roll`, `roll_service.load_rolls` (tareas 4 y 5); `BoosterCog.find_roll_message`, `BoosterCog.send_pending_acceptance_dm` (tarea 5); `manager.broadcast` y `manager.send_personal` (tareas 1 y 2).
- Produces (backend):
  - `async def roll_state(db: AsyncSession, order: Order) -> dict` en `roll_service.py`, con las diez claves `order_id, order_number, status, closed, required_boosters, roll_ends_at, rolls, winner, pending_acceptance, invitation_expires_at`.
  - `async def notify_bot_roll_state(state: dict) -> None` y `async def announce_closed_roll(db: AsyncSession, state: dict) -> None` en `_helpers.py`. La segunda solo habla por WebSocket (`rolling_update` a todos y `booster_assigned` al ganador invitado); el webhook va aparte para que las rutas puedan mandarlo en segundo plano.
  - `async def close_expired_rolls(db) -> list[dict]` y `async def expired_roll_task() -> None` en `main.py`.
- Produces (bot):
  - `bot/roll_embed.py`: `build_roll_embed(order: dict, state: dict) -> discord.Embed`, `roll_lines(state: dict) -> str`, `empty_roll_state(order: dict) -> dict`, `seconds_left(naive_utc_iso: str | None, now: datetime | None = None) -> int`.
  - `BoosterCog.apply_roll_state(state: dict) -> None`, `handle_roll_state(request)` en `/webhook/roll-state`.
  - `OrderRollView` sin `arm_timer`, `finish_roll`, `roll_task` ni `roll_started`; guarda `state: dict`.

**Coherencia tras esta tarea sola:** el backend manda `/webhook/roll-state` solo desde `expired_roll_task`. Un roll hecho en la web sigue llegando al bot por `team-update` → `sync_roll` (tarea 4) y un cierre manual de un administrador en la web sigue usando `notify_bot_roll_winner` (tarea 5). Ambos caminos dejan el mismo estado en base de datos y el bot pinta el mismo embed, porque `sync_roll` y el cierre pasan ya por `build_roll_embed`. El bot deja de llamar a `/bot/orders/{n}/end-roll`; la ruta se conserva para las pruebas y para un cierre manual.

- [ ] **Step 1:** Pruebas de backend que fallan. Crear `backend/tests/test_roll_expiry.py`:

```python
"""The backend closes rolls whose roll_ends_at has passed (decision D2)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.order import (
    AssemblyStatus, Faction, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus, Region,
)
from app.utils.code_generation import generate_payment_code

pytestmark = pytest.mark.asyncio(loop_scope="session")

STATE_KEYS = {
    "order_id", "order_number", "status", "closed", "required_boosters",
    "roll_ends_at", "rolls", "winner", "pending_acceptance", "invitation_expires_at",
}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _rolling_order(db_session, customer_id, service_id, *, ends_in_seconds: int, required_boosters: int = 1) -> Order:
    now = _now()
    order = Order(
        id=uuid.uuid4(),
        order_number=f"WOW-X{uuid.uuid4().hex[:6].upper()}",
        customer_id=customer_id,
        service_id=service_id,
        booster_id=None,
        status=OrderStatus.ROLLING,
        total_gold=100000,
        gold_paid=0,
        character_name="ExpiryTest",
        character_realm="Silvermoon",
        faction=Faction.HORDE,
        region=Region.EU,
        verification_code=generate_payment_code(),
        created_at=now,
        updated_at=now,
        required_boosters=required_boosters,
        roll_ends_at=now + timedelta(seconds=ends_in_seconds),
    )
    db_session.add(order)
    await db_session.commit()
    return order


async def _roll(db_session, order: Order, user, value: int) -> None:
    db_session.add(OrderRoll(order_id=order.id, booster_id=user.id, roll_value=value))
    await db_session.commit()


def _state_of(states: list[dict], number: str) -> dict | None:
    return next((s for s in states if s["order_number"] == number), None)


async def test_roll_state_of_an_open_round(db_session, customer_user, booster_user, test_service):
    from app.services.roll_service import roll_state

    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    await _roll(db_session, order, booster_user, 42)

    state = await roll_state(db_session, order)

    assert set(state) == STATE_KEYS
    assert state["order_id"] == str(order.id)
    assert state["status"] == "rolling" and state["closed"] is False
    assert state["required_boosters"] == 1
    assert state["roll_ends_at"] == order.roll_ends_at.isoformat()
    assert state["rolls"] == [
        {"discord_id": booster_user.discord_id, "username": booster_user.discord_username, "roll_value": 42}
    ]
    assert state["winner"] is None
    assert state["pending_acceptance"] is False and state["invitation_expires_at"] is None


async def test_expired_solo_roll_invites_the_winner(
    db_session, customer_user, booster_user, booster2_user, test_service
):
    from app.main import close_expired_rolls

    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    number = order.order_number
    await _roll(db_session, order, booster_user, 90)
    await _roll(db_session, order, booster2_user, 20)

    state = _state_of(await close_expired_rolls(db_session), number)

    assert state is not None
    assert state["closed"] is True and state["status"] == "confirmed"
    assert state["winner"] == {
        "discord_id": booster_user.discord_id, "username": booster_user.discord_username, "roll_value": 90,
    }
    assert state["pending_acceptance"] is True
    assert state["invitation_expires_at"] is not None
    assert [r["roll_value"] for r in state["rolls"]] == [90, 20]

    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id == booster_user.id and order.roll_ends_at is None
    slot = (await db_session.execute(
        select(OrderBooster).where(OrderBooster.order_id == order.id)
    )).scalar_one()
    assert slot.status == OrderBoosterStatus.INVITED


async def test_expired_round_without_rolls_returns_to_confirmed(db_session, customer_user, test_service):
    from app.main import close_expired_rolls

    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    number = order.order_number

    state = _state_of(await close_expired_rolls(db_session), number)

    assert state is not None
    assert state["closed"] is True and state["winner"] is None and state["rolls"] == []
    assert state["pending_acceptance"] is False
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED and order.booster_id is None and order.roll_ends_at is None


async def test_round_still_open_is_left_alone(db_session, customer_user, booster_user, test_service):
    from app.main import close_expired_rolls

    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=60)
    number = order.order_number
    await _roll(db_session, order, booster_user, 50)

    assert _state_of(await close_expired_rolls(db_session), number) is None
    await db_session.refresh(order)
    assert order.status == OrderStatus.ROLLING and order.booster_id is None


async def test_expired_team_roll_enters_assembly(db_session, customer_user, booster_user, test_service):
    from app.main import close_expired_rolls

    order = await _rolling_order(
        db_session, customer_user.id, test_service.id, ends_in_seconds=-5, required_boosters=4
    )
    number = order.order_number
    await _roll(db_session, order, booster_user, 77)

    state = _state_of(await close_expired_rolls(db_session), number)

    assert state is not None
    assert state["closed"] is True and state["required_boosters"] == 4
    assert state["winner"]["discord_id"] == booster_user.discord_id
    assert state["pending_acceptance"] is False and state["invitation_expires_at"] is None
    await db_session.refresh(order)
    assert order.status == OrderStatus.CONFIRMED
    assert order.assembly_status == AssemblyStatus.ASSEMBLING
    slot = (await db_session.execute(
        select(OrderBooster).where(OrderBooster.order_id == order.id)
    )).scalar_one()
    assert slot.status == OrderBoosterStatus.ACTIVE


async def test_one_failing_order_does_not_block_the_rest(
    db_session, customer_user, booster_user, test_service, monkeypatch
):
    from app.main import close_expired_rolls
    from app.services import roll_service

    broken = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-10)
    broken_number = broken.order_number
    healthy = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    healthy_number = healthy.order_number
    real_close = roll_service.close_roll

    async def flaky(db, order, actor_type, actor_id):
        if order.order_number == broken_number:
            raise RuntimeError("boom")
        return await real_close(db, order, actor_type, actor_id)

    monkeypatch.setattr(roll_service, "close_roll", flaky)

    numbers = [s["order_number"] for s in await close_expired_rolls(db_session)]

    assert healthy_number in numbers
    assert broken_number not in numbers


async def test_closure_is_announced_to_web_and_winner(
    db_session, customer_user, booster_user, test_service, monkeypatch
):
    from app.main import close_expired_rolls
    from app.routers.orders._helpers import announce_closed_roll
    from app.websocket import manager

    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-5)
    number = order.order_number
    await _roll(db_session, order, booster_user, 77)
    broadcasts, personal = [], []

    async def fake_broadcast(message, *args, **kwargs):
        broadcasts.append(message)

    async def fake_personal(message, user_id):
        personal.append((message, user_id))

    monkeypatch.setattr(manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(manager, "send_personal", fake_personal)

    state = _state_of(await close_expired_rolls(db_session), number)
    await announce_closed_roll(db_session, state)

    assert broadcasts == [
        {"type": "rolling_update", "data": {"order_id": state["order_id"], "order_number": number}}
    ]
    assert len(personal) == 1
    message, target = personal[0]
    assert target == booster_user.discord_id
    assert message["type"] == "booster_assigned"
    assert message["data"]["order_number"] == number
    assert message["data"]["payout_amount"] == 65000
    assert message["data"]["invitation_expires_at"] == state["invitation_expires_at"]
```

Las pruebas comparten una sola sesión con SAVEPOINT (`backend/tests/conftest.py:316-345`), así que el bloqueo `skip_locked` entre dos procesos no se ejercita aquí: se comprueba a mano en la tarea 9. Los números de pedido se guardan en una variable antes de llamar porque un `rollback` caduca los objetos de la sesión.

- [ ] **Step 2:** Ejecutarlas y comprobar que fallan.

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_expiry.py -q
```

Resultado esperado: 7 fallos con `ImportError: cannot import name 'roll_state' from 'app.services.roll_service'`, `cannot import name 'close_expired_rolls' from 'app.main'` y `cannot import name 'announce_closed_roll'`.

- [ ] **Step 3:** `roll_state` en `backend/app/services/roll_service.py`. Añadir a las importaciones del módulo las que falten de `from sqlalchemy import select` y `from app.models.order import Order, OrderBooster, OrderBoosterStatus, OrderStatus`, y al final del archivo:

```python
async def roll_state(db: AsyncSession, order: Order) -> dict:
    """Whole state of an order's roll: the only shape Discord renders from.

    Built before the commit so no attribute is read from an expired object.
    """
    rolls = await load_rolls(db, order.id)

    winner = None
    if order.roll_winner_id:
        won = next((r for r in rolls if r.booster_id == order.roll_winner_id), None)
        if won is not None and won.booster is not None:
            winner = {
                "discord_id": won.booster.discord_id,
                "username": won.booster.discord_username,
                "roll_value": won.roll_value,
            }

    invitation = None
    if order.status == OrderStatus.CONFIRMED and order.required_boosters == 1 and order.booster_id:
        invitation = (await db.execute(
            select(OrderBooster).where(
                OrderBooster.order_id == order.id,
                OrderBooster.booster_id == order.booster_id,
                OrderBooster.status == OrderBoosterStatus.INVITED,
            )
        )).scalar_one_or_none()

    return {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "status": order.status.value,
        "closed": order.status != OrderStatus.ROLLING,
        "required_boosters": order.required_boosters,
        "roll_ends_at": order.roll_ends_at.isoformat() if order.roll_ends_at else None,
        "rolls": [
            {
                "discord_id": r.booster.discord_id if r.booster else None,
                "username": r.booster.discord_username if r.booster else "Unknown",
                "roll_value": r.roll_value,
            }
            for r in rolls
        ],
        "winner": winner,
        "pending_acceptance": invitation is not None,
        "invitation_expires_at": (
            invitation.invitation_expires_at.isoformat()
            if invitation is not None and invitation.invitation_expires_at else None
        ),
    }
```

- [ ] **Step 4:** Avisos en `backend/app/routers/orders/_helpers.py`, justo después de `notify_bot_roll_winner` (`_helpers.py:387-403`). El módulo ya importa `httpx`, `select`, `AsyncSession`, `manager`, `Order`, `Service`, `get_settings` y `estimate_payout_per_booster` (`_helpers.py:8-30`); añadir `from uuid import UUID` arriba.

```python
async def notify_bot_roll_state(state: dict) -> None:
    """Send the whole roll state to the bot, which renders Discord from it."""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/roll-state",
                json=state,
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0,
            )
            response.raise_for_status()
    except httpx.HTTPError as e:
        logger.warning("Failed to send roll state of %s to the bot: %s", state.get("order_number"), e)


async def announce_closed_roll(db: AsyncSession, state: dict) -> None:
    """After the commit: tell the web that a roll was closed.

    Everyone refreshes the roll lists; an invited solo winner also gets the
    personal message that starts the 30-minute acceptance countdown.
    """
    await manager.broadcast({
        "type": "rolling_update",
        "data": {"order_id": state["order_id"], "order_number": state["order_number"]},
    })

    winner = state.get("winner")
    if not (state.get("pending_acceptance") and winner and winner.get("discord_id")):
        return

    row = (await db.execute(
        select(Order.booster_id, Order.total_gold, Order.required_boosters, Service.name)
        .outerjoin(Service, Service.id == Order.service_id)
        .where(Order.id == UUID(state["order_id"]))
    )).one()
    await manager.send_personal({
        "type": "booster_assigned",
        "data": {
            "order_id": state["order_id"],
            "order_number": state["order_number"],
            "booster_id": str(row.booster_id),
            "service_name": row.name,
            "total_gold": row.total_gold,
            "payout_amount": estimate_payout_per_booster(
                row.total_gold, row.required_boosters, get_settings().booster_earnings_rate_bp
            ),
            "invitation_expires_at": state["invitation_expires_at"],
        },
    }, winner["discord_id"])
```

Es el mismo mensaje que arma `end_roll` en `backend/app/routers/orders/rolls.py:375-387`. Usa `estimate_payout_per_booster` (misma fórmula, devuelve 0 en vez de lanzar) porque se ejecuta en una tarea de fondo.

- [ ] **Step 5:** Tarea de fondo en `backend/app/main.py`, después de `expired_assignment_task` (`main.py:630-718`):

```python
async def close_expired_rolls(db) -> list[dict]:
    """Close every roll whose deadline has passed.

    Each order is closed in its own transaction and locked with SKIP LOCKED,
    so several workers never close the same roll twice. Returns the roll
    state of each order closed here.
    """
    from app.models.order import ActorType, Order, OrderStatus, _utc_now_naive
    from app.services.roll_service import close_roll, roll_state

    expired = await db.execute(
        select(Order.id)
        .where(
            Order.status == OrderStatus.ROLLING,
            Order.roll_ends_at.is_not(None),
            Order.roll_ends_at < _utc_now_naive(),
        )
        .order_by(Order.roll_ends_at.asc())
        .limit(50)
    )
    order_ids = list(expired.scalars().all())

    states: list[dict] = []
    for order_id in order_ids:
        try:
            locked = await db.execute(
                select(Order).where(Order.id == order_id).with_for_update(skip_locked=True)
            )
            order = locked.scalar_one_or_none()
            # Another worker holds the row, or someone closed the roll meanwhile.
            if (
                order is None
                or order.status != OrderStatus.ROLLING
                or order.roll_ends_at is None
                or order.roll_ends_at >= _utc_now_naive()
            ):
                await db.rollback()
                continue

            await close_roll(db, order, ActorType.SYSTEM, None)
            state = await roll_state(db, order)
            await db.commit()
            states.append(state)
        except Exception as e:
            await db.rollback()
            audit_logger.error("[ROLL] Could not close expired roll of order %s: %s", order_id, e, exc_info=True)
    return states


async def expired_roll_task():
    """Close rolls at their deadline: the backend, not the bot, owns roll_ends_at."""
    from app.database import async_session
    from app.routers.orders._helpers import announce_closed_roll, notify_bot_roll_state

    while True:
        try:
            await asyncio.sleep(2)

            async with async_session() as db:
                for state in await close_expired_rolls(db):
                    try:
                        await announce_closed_roll(db, state)
                        await notify_bot_roll_state(state)
                    except Exception as e:
                        audit_logger.error(
                            "[ROLL] Closed %s but could not announce it: %s",
                            state["order_number"], e, exc_info=True,
                        )
                    audit_logger.info("[ROLL] Closed expired roll of order %s", state["order_number"])

        except asyncio.CancelledError:
            raise
        except Exception as e:
            audit_logger.error("[ROLL] Error in roll expiry task: %s", e, exc_info=True)
```

Arranque, después de `main.py:1157-1159`:

```python
    # Start expired roll monitoring background task (2s interval)
    roll_expiry_task = asyncio.create_task(expired_roll_task())
    logger.info("Roll expiry monitor started")
```

Parada: añadir `roll_expiry_task.cancel()` después de `assignment_task.cancel()` (`main.py:1197`) y `roll_expiry_task` a la lista del bucle de espera (`main.py:1202`), que queda `[sla_task, sla_retry_task, stuck_task, assignment_task, roll_expiry_task, stale_payment_task, review_reminder_bg_task, tier_task, role_sync_task]`.

Efecto que no existía: un roll abierto sin ninguna tirada también se cierra al vencer `roll_ends_at` (60 minutos si lo abrió el bot, `bot/cogs/tickets.py:1385-1387`) y el pedido vuelve a `CONFIRMED`. Antes se quedaba en `ROLLING` rechazando tiradas con «Roll period has ended».

- [ ] **Step 6:** Ejecutar y comprobar que pasan.

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_expiry.py -q
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test -q
```

Resultado esperado: `7 passed` y la batería completa sin fallos (las pruebas de las tareas 4 y 5 más estas 7).

- [ ] **Step 7:** Pruebas del bot que fallan. Crear `bot/tests/test_roll_embed.py`:

```python
"""The roll message is rendered by one pure function from the backend's roll state."""
from datetime import datetime, timezone

import discord

from roll_embed import build_roll_embed, empty_roll_state, roll_lines, seconds_left

ORDER = {
    "order_number": "WOW-0042",
    "service_name": "Mythic+ 10",
    "region": "eu",
    "total_gold": 100000,
    "booster_earnings": 65000,
    "character_name": "Thrall",
    "character_realm": "Silvermoon",
    "required_boosters": 1,
    "roll_ends_at": None,
}
ROLLS = [
    {"discord_id": "222", "username": "Ana", "roll_value": 87},
    {"discord_id": "333", "username": "Luis", "roll_value": 12},
]


def _state(**overrides) -> dict:
    return {**empty_roll_state(ORDER), **overrides}


def _fields(embed: discord.Embed) -> dict:
    return {f.name: f.value for f in embed.fields}


def test_open_round_without_rolls():
    embed = build_roll_embed(ORDER, _state())

    assert embed.title == "Order Available: WOW-0042"
    assert _fields(embed) == {
        "Service": "Mythic+ 10", "Region": "EU", "Your Earnings": "65,000g", "Character": "Thrall-Silvermoon",
    }
    assert embed.footer.text == "Click the button below to roll for this order!"


def test_open_round_with_rolls_shows_them_and_the_deadline():
    embed = build_roll_embed(ORDER, _state(rolls=ROLLS, roll_ends_at="2026-12-26T10:00:10"))

    fields = _fields(embed)
    assert fields["🎲 Current Rolls"] == "🥇 Ana: **87**\n🎲 Luis: **12**"
    epoch = int(datetime(2026, 12, 26, 10, 0, 10, tzinfo=timezone.utc).timestamp())
    assert fields["Roll timer"] == f"⏱️ Roll closes <t:{epoch}:R>. Highest roll wins!"
    assert "No one yet" not in "".join(fields.values())


def test_closed_solo_round_is_pending_acceptance():
    state = _state(status="confirmed", closed=True, rolls=ROLLS, roll_ends_at=None, winner=ROLLS[0],
                   pending_acceptance=True, invitation_expires_at="2026-12-26T10:30:10")

    embed = build_roll_embed(ORDER, state)

    assert embed.title == "🎲 Roll Won: WOW-0042"
    assert embed.description == "**Ana** won the roll with **87**. Pending acceptance."
    assert embed.footer.text == "The winner has 30 minutes to accept."
    assert embed.color == discord.Color.blue()
    fields = _fields(embed)
    assert fields["Winner"] == "<@222> (🎲 87)"
    assert fields["All Rolls"] == "🏆 Ana: **87**\n🎲 Luis: **12**"


def test_closed_team_round_names_the_leader():
    order = {**ORDER, "required_boosters": 4}
    state = _state(status="confirmed", closed=True, required_boosters=4, rolls=ROLLS, winner=ROLLS[0])

    embed = build_roll_embed(order, state)

    assert embed.title == "🎉 Order Assigned: WOW-0042"
    assert embed.description == "**Ana** won with a roll of **87**!"
    assert embed.color == discord.Color.green()


def test_closed_round_without_rolls():
    embed = build_roll_embed(ORDER, _state(status="confirmed", closed=True))

    assert embed.title == "⏰ Roll Expired: WOW-0042"
    assert embed.description == "No boosters rolled for this order."


def test_roll_lines_and_seconds_left():
    assert roll_lines(_state()) == ""
    now = datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc)
    assert seconds_left("2026-12-26T10:00:10", now) == 10
    assert seconds_left("2026-12-26T09:59:00", now) == 0
    assert seconds_left(None, now) == 0
```

Crear `bot/tests/test_roll_state.py`:

```python
"""BoosterCog.apply_roll_state: Discord shows what the backend's roll state says."""
import asyncio
from types import SimpleNamespace

import pytest

from cogs import tickets
from config import Config

pytestmark = pytest.mark.asyncio

WINNER = {"discord_id": "222", "username": "Ana", "roll_value": 87}


class Member:
    def __init__(self, member_id: int, name: str):
        self.id = member_id
        self.display_name = name
        self.mention = f"<@{member_id}>"
        self.dms: list[dict] = []

    async def send(self, content=None, **kwargs):
        self.dms.append({"content": content, **kwargs})


def _closed(order: dict, **overrides) -> dict:
    return {
        "order_id": order["id"], "order_number": order["order_number"], "status": "confirmed", "closed": True,
        "required_boosters": order["required_boosters"], "roll_ends_at": None, "rolls": [WINNER],
        "winner": WINNER, "pending_acceptance": False, "invitation_expires_at": None, **overrides,
    }


@pytest.fixture
def ana(monkeypatch, fake_guild, orders_channel):
    member = Member(222, "Ana")
    monkeypatch.setattr(fake_guild, "get_member", lambda member_id: member if member_id == 222 else None)
    monkeypatch.setattr(Config, "ORDER_CHANNEL_ID", orders_channel.id)
    monkeypatch.setattr(tickets, "ROLL_CLEANUP_SECONDS", 0)
    return member


async def test_closed_solo_round_announces_pending_acceptance(
    booster_cog, make_order, make_roll_view, fake_api, ana, monkeypatch
):
    order = make_order(customer_discord_id="111")
    view = make_roll_view(order)
    tickets_opened = []

    async def no_ticket(*args, **kwargs):
        tickets_opened.append(args)

    monkeypatch.setattr(booster_cog, "create_order_ticket", no_ticket)
    state = _closed(order, pending_acceptance=True, invitation_expires_at="2026-12-26T10:30:10")

    await booster_cog.apply_roll_state(state)
    await booster_cog.apply_roll_state(state)
    await asyncio.gather(*booster_cog._cleanup_tasks)

    embed = view.message.edits[-1]["embed"]
    assert embed.title == f"🎲 Roll Won: {order['order_number']}"
    assert all(child.disabled for child in view.children)
    assert order["order_number"] not in booster_cog._active_roll_views
    assert len(ana.dms) == 1
    assert tickets_opened == []
    assert fake_api.called("end_roll") == []
    assert view.message.deleted is False


async def test_closed_team_round_opens_the_lead_ticket(
    booster_cog, make_order, make_roll_view, fake_api, ana, monkeypatch
):
    order = make_order(required_boosters=4, customer_discord_id="111")
    view = make_roll_view(order)
    ticket = SimpleNamespace(id=900, mention="<#900>")
    opened = []

    async def open_ticket(guild, ticket_order, booster, customer_id):
        opened.append((ticket_order["order_number"], booster.id, customer_id))
        return ticket

    monkeypatch.setattr(booster_cog, "create_order_ticket", open_ticket)

    await booster_cog.apply_roll_state(_closed(order))
    await asyncio.gather(*booster_cog._cleanup_tasks)

    assert opened == [(order["order_number"], 222, 111)]
    assert (
        (order["order_number"], {"discord_channel_id": "900"}),
        {},
    ) in fake_api.called("update_order")
    embed = view.message.edits[-1]["embed"]
    assert embed.title == f"🎉 Order Assigned: {order['order_number']}"
    assert {f.name: f.value for f in embed.fields}["Ticket"] == "<#900>"
    assert len(ana.dms) == 1
    assert view.message.deleted is True


async def test_closed_round_without_winner_is_posted_again(booster_cog, make_order, make_roll_view, ana):
    order = make_order()
    view = make_roll_view(order)
    booster_cog.posted_orders.add(order["order_number"])

    await booster_cog.apply_roll_state(_closed(order, rolls=[], winner=None))

    assert view.message.edits[-1]["embed"].title == f"⏰ Roll Expired: {order['order_number']}"
    assert order["order_number"] not in booster_cog.posted_orders
    assert order["order_number"] not in booster_cog._active_roll_views


async def test_open_state_updates_the_embed(booster_cog, make_order, make_roll_view, ana):
    order = make_order()
    view = make_roll_view(order)
    state = {**_closed(order), "status": "rolling", "closed": False, "winner": None,
             "roll_ends_at": "2026-12-26T10:00:10"}

    await booster_cog.apply_roll_state(state)

    fields = {f.name: f.value for f in view.message.edits[-1]["embed"].fields}
    assert fields["🎲 Current Rolls"] == "🥇 Ana: **87**"
    assert view.state == state


async def test_roll_state_webhook_reaches_the_cog(booster_cog, fake_bot, make_order, monkeypatch):
    import webhook_handlers

    received = []

    async def record(state):
        received.append(state)

    monkeypatch.setattr(booster_cog, "apply_roll_state", record)
    monkeypatch.setattr(webhook_handlers, "_bot", fake_bot)
    monkeypatch.setattr(webhook_handlers, "_verify_api_key", lambda key: key == "k")
    state = _closed(make_order())

    class Request:
        def __init__(self, body, key="k"):
            self.headers = {"X-Bot-Key": key}
            self._body = body

        async def json(self):
            return self._body

    ok = await webhook_handlers.handle_roll_state(Request(state))
    bad = await webhook_handlers.handle_roll_state(Request({"order_number": "WOW-0001"}))
    denied = await webhook_handlers.handle_roll_state(Request(state, key="wrong"))

    assert (ok.status, bad.status, denied.status) == (200, 400, 401)
    assert received == [state]
```

La tarea 3 configura `asyncio_mode = auto` en `bot/pytest.ini`, así que la línea `pytestmark` es redundante e inofensiva.

- [ ] **Step 8:** Ejecutarlas y comprobar que fallan.

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot tests/test_roll_embed.py tests/test_roll_state.py -q
```

Resultado esperado: error de recolección `ModuleNotFoundError: No module named 'roll_embed'` en el primer archivo y `AttributeError` (`ROLL_CLEANUP_SECONDS`, `apply_roll_state`, `handle_roll_state`) en el segundo.

- [ ] **Step 9:** Crear `bot/roll_embed.py`:

```python
"""Pure rendering of the roll message in the orders channel.

One function builds the embed for every moment of a round (open, open with
rolls, closed) from the order and the roll state the backend sends, so a roll
made on the web and one made in Discord look the same. No I/O, no cog imports.
"""
from datetime import datetime, timezone

import discord


def empty_roll_state(order: dict) -> dict:
    """State of a round nobody has rolled on yet, for the first render."""
    return {
        "order_number": order["order_number"],
        "status": "rolling",
        "closed": False,
        "required_boosters": order.get("required_boosters", 1),
        "roll_ends_at": order.get("roll_ends_at"),
        "rolls": [],
        "winner": None,
        "pending_acceptance": False,
        "invitation_expires_at": None,
    }


def _deadline(naive_utc_iso: str) -> datetime:
    return datetime.fromisoformat(naive_utc_iso).replace(tzinfo=timezone.utc)


def seconds_left(naive_utc_iso: str | None, now: datetime | None = None) -> int:
    """Whole seconds until the deadline the backend stored, never negative."""
    if not naive_utc_iso:
        return 0
    now = now or datetime.now(timezone.utc)
    return max(0, round((_deadline(naive_utc_iso) - now).total_seconds()))


def roll_lines(state: dict) -> str:
    """One line per roll, highest first. Open: medal for the leader. Closed: trophy for the winner."""
    winner_id = (state.get("winner") or {}).get("discord_id")
    lines = []
    for index, roll in enumerate(state.get("rolls") or []):
        if state.get("closed"):
            icon = "🏆" if winner_id and roll.get("discord_id") == winner_id else "🎲"
        else:
            icon = "🥇" if index == 0 else "🎲"
        lines.append(f"{icon} {roll.get('username') or 'Unknown'}: **{roll.get('roll_value', 0)}**")
    return "\n".join(lines)


def _open_embed(order: dict, state: dict) -> discord.Embed:
    required = order.get("required_boosters", 1)
    rolls = state.get("rolls") or []
    if rolls:
        description = "A new order is ready for boosters! Click the button to roll. **Highest roll wins!**"
    elif required > 1:
        description = (
            f"Highest roll leads a team of **{required}**. "
            "The leader chooses the rest of the group in My Orders or with /invite."
        )
    else:
        description = "A new order is ready for boosters! Click the button to roll."

    embed = discord.Embed(
        title=f"Order Available: {order['order_number']}",
        description=description,
        color=discord.Color.gold(),
    )
    embed.add_field(name="Service", value=order["service_name"], inline=True)
    embed.add_field(name="Region", value=order["region"].upper(), inline=True)
    if rolls:
        embed.add_field(name="Total", value=f"{order['total_gold']:,}g", inline=True)
    else:
        embed.add_field(name="Your Earnings", value=f"{order['booster_earnings']:,}g", inline=True)
    embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=True)

    if not rolls:
        embed.set_footer(text="Click the button below to roll for this order!")
        return embed

    if required > 1:
        embed.add_field(name="Leader roll", value=f"{required} boosters · {order['booster_earnings']:,}g each")
    embed.add_field(name="🎲 Current Rolls", value=roll_lines(state), inline=False)
    if state.get("roll_ends_at"):
        epoch = int(_deadline(state["roll_ends_at"]).timestamp())
        embed.add_field(
            name="Roll timer",
            value=f"⏱️ Roll closes <t:{epoch}:R>. Highest roll wins!",
            inline=False,
        )
    return embed


def build_roll_embed(order: dict, state: dict) -> discord.Embed:
    """The roll message for this order in this state."""
    if not state.get("closed"):
        return _open_embed(order, state)

    number = order["order_number"]
    winner = state.get("winner")
    if not winner:
        return discord.Embed(
            title=f"⏰ Roll Expired: {number}",
            description="No boosters rolled for this order.",
            color=discord.Color.orange(),
        )

    username = winner.get("username") or "Unknown"
    value = winner.get("roll_value", 0)
    if order.get("required_boosters", 1) > 1:
        embed = discord.Embed(
            title=f"🎉 Order Assigned: {number}",
            description=f"**{username}** won with a roll of **{value}**!",
            color=discord.Color.green(),
        )
    elif state.get("pending_acceptance"):
        embed = discord.Embed(
            title=f"🎲 Roll Won: {number}",
            description=f"**{username}** won the roll with **{value}**. Pending acceptance.",
            color=discord.Color.blue(),
        )
        embed.set_footer(text="The winner has 30 minutes to accept.")
    else:
        embed = discord.Embed(
            title=f"🎉 Order Assigned: {number}",
            description=f"**{username}** accepted the order.",
            color=discord.Color.green(),
        )

    mention = f"<@{winner['discord_id']}>" if winner.get("discord_id") else username
    embed.add_field(name="Service", value=order["service_name"], inline=True)
    embed.add_field(name="Region", value=order["region"].upper(), inline=True)
    embed.add_field(name="Winner", value=f"{mention} (🎲 {value})", inline=True)
    embed.add_field(name="All Rolls", value=roll_lines(state) or "No rolls", inline=False)
    return embed
```

Dos decisiones de pintado: (1) la frase del plazo va en un campo y no en el pie, porque Discord no convierte `<t:…:R>` en cuenta atrás dentro del pie de un embed; (2) se conserva la diferencia actual entre «Your Earnings» antes del primer roll y «Total» después (`bot/cogs/tickets.py:638,1403`), que es el hallazgo V16 y queda para el plan de vocabulario.

- [ ] **Step 10:** `bot/cogs/tickets.py`. Añadir la importación y la constante junto a las demás del módulo (`tickets.py:10-14`):

```python
from roll_embed import build_roll_embed, empty_roll_state, seconds_left

ROLL_CLEANUP_SECONDS = 20
```

Sustituye la clase `OrderRollView` completa (`tickets.py:513-849`, incluidos `arm_timer` y `finish_roll`) por:

```python
class OrderRollView(discord.ui.View):
    """Roll button of an order. The round lives in the backend; this view only renders its state."""

    def __init__(self, bot, order: dict, cog):
        super().__init__(timeout=None)  # Persistent view
        self.bot = bot
        self.order = order
        self.cog = cog
        self.api = bot.shared_api
        self.state: dict = empty_roll_state(order)  # Last roll state received from the backend
        self.rolled_discord_ids: set[str] = set()  # Track who has rolled locally for quick checks
        self.message = None
        self.roll_messages: list[discord.Message] = []  # Track roll announcement messages

    @property
    def rolls(self) -> list[dict]:
        return self.state.get("rolls") or []

    @discord.ui.button(label="🎲 Roll for Order", style=discord.ButtonStyle.success, custom_id="order_roll")
    async def roll_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Check if user has booster or admin role
        if Config.BOOSTER_ROLE_ID:
            member = interaction.user  # interaction.user is a Member in guild context with fresh roles
            allowed_roles = {Config.BOOSTER_ROLE_ID}
            if Config.ADMIN_ROLE_ID and self.order.get("required_boosters", 1) == 1:
                allowed_roles.add(Config.ADMIN_ROLE_ID)
            if not any(role.id in allowed_roles for role in member.roles):
                await interaction.response.send_message(
                    "Only boosters can roll for orders.",
                    ephemeral=True
                )
                return

        # Quick local check if already rolled
        if str(interaction.user.id) in self.rolled_discord_ids:
            await interaction.response.send_message(
                "You have already rolled for this order!",
                ephemeral=True
            )
            return

        # Show role selection modal
        modal = BoosterRollModal(self)
        await interaction.response.send_modal(modal)

    async def handle_roll(self, interaction: discord.Interaction, role: str):
        """Register the roll in the backend and announce it. The backend owns the deadline."""
        result = await self.api.roll_on_order(
            self.order["order_number"],
            str(interaction.user.id),
            metadata={"role": role}
        )

        if not result:
            await interaction.followup.send(
                "Failed to register roll. Please try again.",
                ephemeral=True
            )
            return

        if "error" in result:
            await interaction.followup.send(
                result["error"],
                ephemeral=True
            )
            return

        roll_value = result.get("your_roll", 0)
        self.rolled_discord_ids.add(str(interaction.user.id))
        self.order["roll_ends_at"] = result.get("roll_ends_at")
        self.state = {
            **self.state,
            "rolls": result.get("all_rolls", []),
            "roll_ends_at": result.get("roll_ends_at"),
        }

        await interaction.followup.send(f"You rolled {roll_value} as {role}!", ephemeral=True)

        if len(self.rolls) == 1:
            seconds = seconds_left(result.get("roll_ends_at"))
            text = (
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! "
                f"Timer started - {seconds} seconds remaining!"
            )
        else:
            text = (
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! "
                f"({len(self.rolls)} boosters in the roll)"
            )
        msg = await interaction.channel.send(text)
        self.roll_messages.append(msg)

        await self.update_embed()

    async def update_embed(self):
        """Render the last known state into the roll message."""
        if not self.message:
            return
        try:
            await self.message.edit(embed=build_roll_embed(self.order, self.state), view=self)
        except Exception:
            pass
```

En `BoosterCog.__init__` (`tickets.py:854-863`), añadir tras `self.posted_orders`:

```python
        self._closed_rounds: set[tuple] = set()  # (order, winner, invitation) closures already announced
        self._cleanup_tasks: set[asyncio.Task] = set()
```

Sustituye `cog_unload` (`tickets.py:865-872`) por:

```python
    def cog_unload(self):
        for view in self._active_roll_views.values():
            view.stop()
        for task in self._cleanup_tasks:
            task.cancel()
        self.check_stale_payout_tickets_task.cancel()
        self.check_orders_task.cancel()
        self.check_cancellations_task.cancel()
```

Sustituye el bloque de reenganche del principio de `check_orders_task` (el bucle sobre `list_orders(status="rolling")`, `tickets.py:878-884`) por:

```python
            # Reattach a round if the gateway restarted or the web opened it.
            for current in await self.api.list_orders(status="rolling"):
                number = current["order_number"]
                if number not in self._active_roll_views:
                    await self.sync_roll(number, current)
```

Sustituye `sync_roll` y `post_order_for_roll` completos (`tickets.py:1348-1432`) por los métodos siguientes y añade a continuación los nuevos:

```python
    async def sync_roll(self, number, order=None):
        """Re-read an open round from the API and render it (web rolls, restarts)."""
        latest = await self.api.get_order_rolls(number)
        if not latest or latest.get("status") != "rolling":
            return
        await self.apply_roll_state({
            "order_number": number,
            "status": "rolling",
            "closed": False,
            "required_boosters": (order or {}).get("required_boosters", 1),
            "roll_ends_at": latest["roll_ends_at"],
            "rolls": latest["rolls"],
            "winner": None,
            "pending_acceptance": False,
            "invitation_expires_at": None,
        })

    async def post_order_for_roll(self, guild: discord.Guild, order: dict):
        """Post an order in the orders channel for boosters to roll."""
        if not Config.ORDER_CHANNEL_ID:
            return None

        channel = guild.get_channel(Config.ORDER_CHANNEL_ID)
        if not channel:
            return None

        # Web-originated rolls are already open in the API.
        roll_result = order if order.get("status") == "rolling" else await self.api.start_roll(
            order["order_number"], duration_minutes=60
        )
        if not roll_result:
            logger.warning("[OrderRoll] Failed to start roll for %s", order["order_number"])
            return None

        order["booster_earnings"] = roll_result["booster_earnings"]
        order["roll_ends_at"] = roll_result.get("roll_ends_at")

        view = OrderRollView(self.bot, order, self)
        embed = build_roll_embed(order, view.state)

        # Ping booster role
        booster_ping = ""
        if Config.BOOSTER_ROLE_ID:
            booster_ping = f"<@&{Config.BOOSTER_ROLE_ID}>"

        message = None
        if order.get("status") == "rolling":
            async for previous in channel.history(limit=50):
                if previous.author == self.bot.user and previous.embeds and previous.embeds[0].title == embed.title:
                    message = await previous.edit(embed=embed, view=view)
                    break
        if not message:
            message = await channel.send(booster_ping, embed=embed, view=view)
        view.message = message

        # Track active view so it survives within this bot session
        self._active_roll_views[order['order_number']] = view

        return message

    async def apply_roll_state(self, state: dict) -> None:
        """Show in Discord the roll state the backend sent; on closure, run its side effects once."""
        number = state["order_number"]
        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild:
            return

        if state["closed"]:
            await self._close_round(guild, state)
            return

        async with self._publish_lock:
            view = self._active_roll_views.get(number)
            if not view:
                # The web opened the round, or the bot restarted: publish or re-attach the message.
                order = await self.api.get_order(number)
                if not order or order["status"] != "rolling":
                    return
                if not await self.post_order_for_roll(guild, order):
                    return
                view = self._active_roll_views[number]
            view.state = state
            view.order["roll_ends_at"] = state.get("roll_ends_at")
        await view.update_embed()

    async def _close_round(self, guild: discord.Guild, state: dict) -> None:
        number = state["order_number"]
        winner_data = state.get("winner")
        view = self._active_roll_views.pop(number, None)
        message = view.message if view and view.message else await self.find_roll_message(number)
        order = view.order if view else await self.api.get_order(number)

        if view:
            for child in view.children:
                child.disabled = True
            view.state = state
            view.stop()
        if not order:
            return

        key = (number, (winner_data or {}).get("discord_id"), state.get("invitation_expires_at"))
        first_time = winner_data is not None and key not in self._closed_rounds
        if winner_data:
            self._closed_rounds.add(key)

        is_team = order.get("required_boosters", 1) > 1
        winner = await self._guild_member(guild, winner_data.get("discord_id")) if first_time else None
        ticket_channel = None
        if winner and is_team:
            ticket_channel = await self._open_lead_ticket(guild, order, winner)

        embed = build_roll_embed(order, state)
        if ticket_channel:
            embed.add_field(name="Ticket", value=ticket_channel.mention, inline=False)
        if message:
            try:
                await message.edit(embed=embed, view=view)
            except Exception:
                pass

        if not winner_data:
            # Nobody rolled: let check_orders_task post the order again.
            self.posted_orders.discard(number)
            return
        if not first_time:
            return

        announcements = list(view.roll_messages) if view else []
        if is_team:
            if winner:
                await self._notify_team_leader(order, winner, ticket_channel)
            # Team rounds keep today's cleanup: the roll message goes away with the announcements.
            self._delete_later(announcements + ([message] if message else []))
        else:
            if winner and state.get("pending_acceptance"):
                await self.send_pending_acceptance_dm(winner, order)
            # The roll message stays as the "pending acceptance" announcement.
            self._delete_later(announcements)

    async def _guild_member(self, guild: discord.Guild, discord_id):
        if not discord_id:
            return None
        try:
            return guild.get_member(int(discord_id)) or await guild.fetch_member(int(discord_id))
        except (ValueError, discord.HTTPException):
            return None

    async def _open_lead_ticket(self, guild: discord.Guild, order: dict, winner):
        """Team round: the leader's ticket opens at once, as before."""
        ticket_channel = await self.create_order_ticket(
            guild, order, winner, int(order["customer_discord_id"])
        )
        if not ticket_channel:
            return None
        await self.api.update_order(order["order_number"], {
            "discord_channel_id": str(ticket_channel.id)
        })
        recruitment_cog = self.bot.get_cog("RecruitmentCog")
        if recruitment_cog:
            required_boosters = order.get("required_boosters", 1)
            await recruitment_cog.update_group_embed(order["order_number"], ticket_channel)
            await ticket_channel.send(
                f"{winner.mention} You are the lead booster for this group order. "
                f"This order requires **{required_boosters}** boosters. "
                f"Use `/invite @user1 @user2` to invite boosters to fill the remaining slots."
            )
        return ticket_channel

    async def _notify_team_leader(self, order: dict, winner, ticket_channel) -> None:
        """DMs of a team round: the leader and the customer."""
        required_boosters = order.get("required_boosters", 1)
        try:
            winner_embed = discord.Embed(
                title="🎉 You won the roll!",
                description=f"You have been assigned to order **{order['order_number']}**",
                color=discord.Color.green()
            )
            winner_embed.add_field(name="Service", value=order["service_name"], inline=True)
            winner_embed.add_field(name="Your Earnings", value=f"{order['booster_earnings']:,}g", inline=True)
            winner_embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=False)
            winner_embed.add_field(
                name="Group Order",
                value=(
                    f"This order requires **{required_boosters}** boosters. "
                    f"You are the lead. Use `/invite` in the ticket channel to recruit your team."
                ),
                inline=False,
            )
            if ticket_channel:
                winner_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
            await winner.send(embed=winner_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", winner.id)
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)

        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Booster Assigned!",
                    description=f"**{winner.display_name}** has been assigned to your order **{order['order_number']}**",
                    color=discord.Color.green()
                )
                customer_embed.add_field(
                    name="Track Your Order",
                    value=f"[View on website]({Config.FRONTEND_URL}/lookup?order={order['order_number']})",
                    inline=False,
                )
                if ticket_channel:
                    customer_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
                await customer.send(embed=customer_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM customer %s - DMs disabled", order.get("customer_discord_id"))
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Failed to DM customer: %s", e)

    def _delete_later(self, messages: list) -> None:
        """Clean the channel after ROLL_CLEANUP_SECONDS without holding the webhook open."""
        if not messages:
            return

        async def cleanup():
            await asyncio.sleep(ROLL_CLEANUP_SECONDS)
            for msg in messages:
                try:
                    await msg.delete()
                except (discord.NotFound, discord.Forbidden):
                    pass
                except discord.HTTPException as e:
                    logger.warning("[OrderRoll] Error deleting roll message: %s", e)

        task = asyncio.create_task(cleanup())
        self._cleanup_tasks.add(task)
        task.add_done_callback(self._cleanup_tasks.discard)
```

Los textos y el orden de los avisos de equipo son los que tenía `finish_roll` (`tickets.py:716-823`). La limpieza va en una tarea aparte porque el aviso llega por webhook y el backend espera la respuesta como mucho 10 segundos (`timeout=10.0` en `notify_bot_roll_state`); dormir 20 segundos dentro del manejador haría fallar el aviso. El aviso «Booster Assigned!» al cliente de un pedido individual lo manda `open_accepted_order` al aceptar (tarea 5), no el cierre.

- [ ] **Step 11:** Ruta del webhook. En `bot/webhook_handlers.py`, después de `handle_team_update` (`webhook_handlers.py:2005-2018`):

```python
async def handle_roll_state(request):
    """Render the roll state the backend sends: the database decides, Discord shows it."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        return web.json_response({"error": "Unauthorized"}, status=401)
    try:
        state = await request.json()
    except json.JSONDecodeError:
        return web.json_response({"error": "Invalid request payload"}, status=400)
    if (
        not isinstance(state, dict)
        or not state.get("order_number")
        or "closed" not in state
        or "rolls" not in state
    ):
        return web.json_response({"error": "Invalid request payload"}, status=400)

    booster_cog = _bot.get_cog("BoosterCog")
    if not booster_cog:
        logger.error("[Webhook] BoosterCog not found")
        return web.json_response({"error": "BoosterCog not found"}, status=500)
    try:
        await booster_cog.apply_roll_state(state)
    except Exception as e:
        logger.error("[Webhook] Roll state error for %s: %s", state.get("order_number"), e, exc_info=True)
        return web.json_response({"error": "Internal server error"}, status=500)
    return web.json_response({"success": True})
```

En `bot/webhook_server.py`, añadir `handle_roll_state` a la importación de la línea 20 (`handle_roll_winner, handle_team_update, handle_roll_state,`) y la ruta después de la línea 110:

```python
    app.router.add_post("/webhook/roll-state", handle_roll_state)
```

- [ ] **Step 12:** Pruebas fijadas que dejan de valer. `bot/tests/test_roll_view.py` probaba `update_embed` con el texto «No one yet», `arm_timer` y `finish_roll` (tareas 3, 4 y 5); esos métodos ya no existen y su comportamiento lo cubren `test_roll_embed.py` y `test_roll_state.py`. Sustituye el archivo completo por:

```python
"""OrderRollView after the backend took over the deadline: it rolls and renders, nothing else."""
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.asyncio


class Followup:
    def __init__(self):
        self.sent: list[tuple] = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


def _interaction(channel, user_id=222, name="Ana"):
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id, display_name=name),
        followup=Followup(),
        channel=channel,
        guild=None,
    )


async def test_view_keeps_no_timer(make_order, make_roll_view):
    view = make_roll_view(make_order())

    for gone in ("arm_timer", "finish_roll", "roll_task", "roll_started"):
        assert not hasattr(view, gone)


async def test_first_roll_is_announced_with_the_backend_deadline(
    make_order, make_roll_view, fake_api, orders_channel
):
    order = make_order()
    view = make_roll_view(order)
    fake_api.responses["roll_on_order"] = {
        "order_number": order["order_number"],
        "your_roll": 87,
        "all_rolls": [{"discord_id": "222", "username": "Ana", "roll_value": 87}],
        "roll_ends_at": "2099-01-01T00:00:00",
    }
    interaction = _interaction(orders_channel)

    await view.handle_roll(interaction, "Tank")

    assert interaction.followup.sent[0][0] == "You rolled 87 as Tank!"
    announcement = orders_channel.sent[-1].content
    assert announcement.startswith("🎲 **Ana** (Tank) rolled **87**! Timer started - ")
    assert announcement.endswith(" seconds remaining!")
    fields = {f.name: f.value for f in view.message.edits[-1]["embed"].fields}
    assert fields["🎲 Current Rolls"] == "🥇 Ana: **87**"
    assert fake_api.called("end_roll") == []


async def test_backend_error_is_shown_to_the_booster(make_order, make_roll_view, fake_api, orders_channel):
    view = make_roll_view(make_order())
    fake_api.responses["roll_on_order"] = {"error": "Roll period has ended"}
    interaction = _interaction(orders_channel)

    await view.handle_roll(interaction, "Tank")

    assert interaction.followup.sent == [("Roll period has ended", {"ephemeral": True})]
    assert view.message.edits == []
```

En `bot/tests/test_check_orders.py` no cambia nada. Comprobar que no queda código del temporizador:

```bash
grep -rn "arm_timer\|finish_roll\|roll_task\|roll_started\|\.end_roll(" bot --include=*.py
```

Resultado esperado: solo la definición `async def end_roll` de `bot/shared_api.py:355` (el cliente se conserva; ya nadie lo llama). Y `grep -n "Roll Won" bot/cogs/tickets.py` no devuelve nada: ese texto vive solo en `bot/roll_embed.py`. La tarea 5 dejó en `tickets.py` la función de módulo `build_roll_won_embed`, que solo usaba `finish_roll`: se borra con él. Se borran también las pruebas que llamaban a lo retirado: en `bot/tests/test_roll_close.py` (tarea 5) la función `test_solo_winner_is_announced_as_pending_acceptance` y la importación de `build_roll_won_embed`, y en `bot/tests/test_roll_timer.py` (tarea 4) las funciones `test_seconds_left_follows_the_deadline_of_a_solo_order`, `test_seconds_left_falls_back_to_ten_without_a_deadline` y `test_arm_timer_closes_a_solo_round_at_the_deadline`. Lo que cubrían pasa a `test_roll_state.py` y a `test_roll_lines_and_seconds_left`. `test_solo_round_is_reattached_like_a_team_round` se queda: `check_orders_task` sigue llamando a `sync_roll` hasta la tarea 7.

- [ ] **Step 13:** Ejecutar todo y comprobar que pasa.

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot -q
```

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test -q
```

Resultado esperado: la batería del bot sin fallos (incluye 6 pruebas de `test_roll_embed.py`, 5 de `test_roll_state.py` y 3 de `test_roll_view.py`) y la de backend sin fallos.

- [ ] **Step 14:** Commit y push.

```bash
git add bot/tests/test_roll_timer.py bot/tests/test_roll_close.py
git add backend/app/services/roll_service.py backend/app/routers/orders/_helpers.py backend/app/main.py backend/tests/test_roll_expiry.py bot/roll_embed.py bot/cogs/tickets.py bot/webhook_handlers.py bot/webhook_server.py bot/tests/test_roll_embed.py bot/tests/test_roll_state.py bot/tests/test_roll_view.py
git commit -m "feat: let the backend close expired rolls

A solo roll was closed by a timer kept in the bot's memory, so a roll made
on the web never closed and a bot restart lost the deadline. The backend now
closes every roll whose roll_ends_at has passed, tells the web over the
socket and sends the bot the whole roll state, which the bot renders with
one pure function instead of keeping its own timer.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
git push origin codex/entorno-local-aislado
```

### Task 7: Web → Discord con el estado completo

Hasta aquí el estado del roll llega al bot por tres caminos: la respuesta de su propia llamada (roll hecho en Discord), `team-update` → `sync_roll` (roll hecho en la web) y `roll-winner` (cierre manual en la web). Esta tarea deja uno solo: cada roll y cada cierre, venga de donde venga, manda `/webhook/roll-state` con el estado completo y el bot pinta desde ahí. Corrige S15 y S16 del [diseño](../specs/2026-12-26-coherencia-bot-design.md): un roll o un cierre hecho en la web se ve en Discord.

**Files:**
- Create: `backend/tests/test_roll_sync.py`, `bot/tests/test_roll_sync.py`
- Modify: `backend/app/routers/orders/rolls.py` (importaciones `rolls.py:12-33`, `roll_on_order` y `end_roll`), `backend/app/routers/bot.py` (importación `bot.py:4`, `bot_roll_on_order`, `bot_get_rolls`, `bot_end_roll`), `backend/app/routers/orders/_helpers.py` (borra `notify_bot_roll_winner`, `_helpers.py:387-403`), `bot/cogs/tickets.py` (`OrderRollView.handle_roll`, bloque de reenganche de `check_orders_task`, `sync_roll` → `publish_open_round`), `bot/webhook_handlers.py` (`handle_team_update`, borra `handle_roll_winner`, añade `handle_roll_started`), `bot/webhook_server.py:20,108-110`, `bot/tests/test_roll_view.py`

**Interfaces:**
- Consumes: `roll_service.add_roll`, `load_rolls`, `close_roll`, `roll_state`; `_helpers.notify_bot_roll_state`, `_helpers.announce_closed_roll`; `BoosterCog.apply_roll_state` (tareas 4 a 6).
- Produces:
  - `POST /orders/{id}/roll`, `POST /orders/{id}/end-roll`, `POST /bot/orders/{n}/roll` y `POST /bot/orders/{n}/end-roll` programan `notify_bot_roll_state(state)` exactamente una vez por llamada correcta. Sus respuestas no cambian.
  - `GET /bot/orders/{n}/rolls` conserva sus claves (`order_number, status, roll_ends_at, rolls[{discord_id, username, roll_value, rolled_at}], roll_count`) y gana las del estado: `order_id, closed, required_boosters, winner, pending_acceptance, invitation_expires_at`.
  - `BoosterCog.publish_open_round(number: str) -> None` sustituye a `sync_roll`.
  - `handle_roll_started(request)` en `/webhook/roll-started`. Desaparecen `/webhook/roll-winner`, `handle_roll_winner` y `notify_bot_roll_winner`.

- [ ] **Step 1:** Pruebas de backend que fallan. Crear `backend/tests/test_roll_sync.py`:

```python
"""Every roll and every closure, from the web or from the bot, sends the whole roll state to Discord."""
from __future__ import annotations

import pytest

from tests.test_roll_expiry import STATE_KEYS, _roll, _rolling_order

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def sent_states(monkeypatch):
    sent: list[dict] = []

    async def capture(state):
        sent.append(state)

    monkeypatch.setattr("app.routers.orders.rolls.notify_bot_roll_state", capture)
    monkeypatch.setattr("app.routers.bot.notify_bot_roll_state", capture)
    return sent


async def test_web_roll_on_a_solo_order_reaches_discord(
    booster_client, db_session, customer_user, booster_user, test_service, sent_states
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)

    resp = await booster_client.post(f"/orders/{order.id}/roll")

    assert resp.status_code == 200
    assert len(sent_states) == 1
    state = sent_states[0]
    assert set(state) == STATE_KEYS
    assert state["order_number"] == order.order_number
    assert state["closed"] is False and state["required_boosters"] == 1
    assert state["roll_ends_at"] is not None
    assert state["rolls"] == [{
        "discord_id": booster_user.discord_id,
        "username": booster_user.discord_username,
        "roll_value": resp.json()["roll_value"],
    }]


async def test_bot_roll_sends_the_same_state(
    bot_client, db_session, customer_user, booster_user, test_service, sent_states
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)

    resp = await bot_client.post(
        f"/bot/orders/{order.order_number}/roll", json={"discord_id": booster_user.discord_id}
    )

    assert resp.status_code == 200
    assert len(sent_states) == 1
    state = sent_states[0]
    assert set(state) == STATE_KEYS
    assert state["closed"] is False
    assert [r["discord_id"] for r in state["rolls"]] == [booster_user.discord_id]
    assert state["rolls"][0]["roll_value"] == resp.json()["your_roll"]


async def test_rejected_roll_sends_nothing(
    booster_client, db_session, customer_user, test_service, sent_states
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=-60)

    resp = await booster_client.post(f"/orders/{order.id}/roll")

    assert resp.status_code == 400
    assert sent_states == []


async def test_web_closure_sends_the_closed_state(
    admin_client, db_session, customer_user, booster_user, test_service, sent_states
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)
    await _roll(db_session, order, booster_user, 64)

    resp = await admin_client.post(f"/orders/{order.id}/end-roll")

    assert resp.status_code == 200
    assert resp.json()["winning_roll"] == 64
    assert len(sent_states) == 1
    state = sent_states[0]
    assert state["closed"] is True and state["status"] == "confirmed"
    assert state["pending_acceptance"] is True and state["invitation_expires_at"] is not None
    assert state["winner"] == {
        "discord_id": booster_user.discord_id, "username": booster_user.discord_username, "roll_value": 64,
    }


async def test_bot_closure_sends_the_closed_state(
    bot_client, db_session, customer_user, booster_user, test_service, sent_states
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)
    await _roll(db_session, order, booster_user, 64)

    resp = await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")

    assert resp.status_code == 200
    body = resp.json()
    assert body["winner"]["roll_value"] == 64 and body["pending_acceptance"] is True
    assert len(sent_states) == 1
    assert sent_states[0]["closed"] is True
    assert sent_states[0]["winner"] == body["winner"]


async def test_web_closure_without_rolls_also_reaches_discord(
    admin_client, db_session, customer_user, test_service, sent_states
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)

    resp = await admin_client.post(f"/orders/{order.id}/end-roll")

    assert resp.status_code == 200 and resp.json()["winner_id"] is None
    assert len(sent_states) == 1
    assert sent_states[0]["closed"] is True and sent_states[0]["winner"] is None


async def test_bot_rolls_listing_carries_the_state(
    bot_client, db_session, customer_user, booster_user, test_service
):
    order = await _rolling_order(db_session, customer_user.id, test_service.id, ends_in_seconds=300)
    await _roll(db_session, order, booster_user, 64)

    body = (await bot_client.get(f"/bot/orders/{order.order_number}/rolls")).json()

    assert STATE_KEYS <= set(body)
    assert body["closed"] is False and body["roll_count"] == 1
    assert body["rolls"][0]["roll_value"] == 64 and body["rolls"][0]["rolled_at"]


async def test_roll_winner_webhook_is_gone():
    from app.routers.orders import _helpers

    assert not hasattr(_helpers, "notify_bot_roll_winner")
```

- [ ] **Step 2:** Ejecutarlas y comprobar que fallan.

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_sync.py -q
```

Resultado esperado: 6 errores de preparación con `AttributeError: module 'app.routers.orders.rolls' has no attribute 'notify_bot_roll_state'` (la fixture `sent_states`) y 2 fallos: faltan las claves del estado en `GET /bot/orders/{n}/rolls` y `notify_bot_roll_winner` todavía existe.

- [ ] **Step 3:** `backend/app/routers/orders/rolls.py`. Las importaciones de ayudas y del servicio quedan así (sustituyen a las de `rolls.py:30-33` y a la línea del servicio que añadieron las tareas 4 y 5):

```python
from app.services.roll_service import add_roll, close_roll, load_rolls, roll_state

from app.routers.orders._helpers import (
    announce_closed_roll,
    notify_bot_roll_started,
    notify_bot_roll_state,
)
```

Sustituye la función `roll_on_order` completa por:

```python
@router.post("/{order_id}/roll", response_model=OrderRollResult)
async def roll_on_order(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Booster rolls on an order. Only during active roll period."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    new_roll = await add_roll(db, order, user)

    # Build response and state before the commit: attributes expire afterwards.
    rolls = await load_rolls(db, order.id)
    response = OrderRollResult(
        order_id=order.id,
        order_number=order.order_number,
        roll_value=new_roll.roll_value,
        current_rolls=[
            OrderRollResponse(
                id=r.id,
                booster_id=r.booster_id,
                booster_username=r.booster.discord_username if r.booster else None,
                roll_value=r.roll_value,
                rolled_at=r.rolled_at
            )
            for r in rolls
        ],
        roll_ends_at=order.roll_ends_at
    )
    state = await roll_state(db, order)

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {
            "order_id": state["order_id"],
            "order_number": state["order_number"],
        }
    })

    # Discord renders the round from this state, for solo and team orders alike.
    background_tasks.add_task(notify_bot_roll_state, state)

    return response
```

Sustituye la función `end_roll` completa por:

```python
@router.post("/{order_id}/end-roll", response_model=RollWinnerResponse)
async def end_roll(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db)
):
    """End roll period and determine winner (admin only). Highest roll wins."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    closure = await close_roll(db, order, ActorType.ADMIN, user.id)

    # Build response and state before the commit: attributes expire afterwards.
    response = RollWinnerResponse(
        order_id=closure.order_id,
        order_number=closure.order_number,
        winner_id=closure.winner.id if closure.winner else None,
        winner_username=closure.winner.discord_username if closure.winner else None,
        winning_roll=closure.winning_roll,
        all_rolls=[
            OrderRollResponse(
                id=r.id,
                booster_id=r.booster_id,
                booster_username=r.booster.discord_username if r.booster else None,
                roll_value=r.roll_value,
                rolled_at=r.rolled_at
            )
            for r in closure.rolls
        ]
    )
    state = await roll_state(db, order)

    await db.commit()

    # Same announcements as a roll closed by the backend at its deadline.
    await announce_closed_roll(db, state)
    background_tasks.add_task(notify_bot_roll_state, state)

    return response
```

`announce_closed_roll` manda el `rolling_update` y el `booster_assigned` personal que antes se armaban aquí (`rolls.py:366-387`): un solo camino para avisar de un cierre. Después, borrar de `rolls.py` las importaciones que quedan sin uso y comprobarlo:

```bash
grep -n "notify_team\|notify_bot_roll_winner\|calculate_payout_per_booster\|INVITATION_TIMEOUT_MINUTES\|get_settings\|selectinload" backend/app/routers/orders/rolls.py
```

Resultado esperado: solo usos reales (`selectinload` en `start_roll` y `get_active_rolls`); ninguna línea `import` de un nombre que ya no se usa en el archivo. `start_roll` no cambia y sigue llamando a `notify_bot_roll_started`.

- [ ] **Step 4:** `backend/app/routers/bot.py`. Añadir `BackgroundTasks` a la importación de la línea 4:

```python
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Header, Query, Request
```

y junto a las demás importaciones de `app.routers.orders` (`bot.py:15-19`):

```python
from app.routers.orders._helpers import notify_bot_roll_state
from app.services.roll_service import add_roll, close_roll, load_rolls, roll_state
```

(la segunda línea sustituye a la del servicio que añadieron las tareas 4 y 5). Sustituye `bot_roll_on_order`, `bot_get_rolls` y `bot_end_roll` completas por:

```python
@router.post("/orders/{order_number}/roll")
async def bot_roll_on_order(
    order_number: str,
    data: RollBotRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Booster rolls on an order via Discord bot."""
    user_result = await db.execute(
        select(User).where(User.discord_id == data.discord_id)
    )
    user = user_result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail="Only boosters can roll on orders")

    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    new_roll = await add_roll(db, order, user)

    # Build response and state before the commit: attributes expire afterwards.
    rolls = await load_rolls(db, order.id)
    response = {
        "order_number": order.order_number,
        "your_roll": new_roll.roll_value,
        "all_rolls": [
            {
                "discord_id": r.booster.discord_id if r.booster else None,
                "username": r.booster.discord_username if r.booster else "Unknown",
                "roll_value": r.roll_value,
                "rolled_at": r.rolled_at.isoformat(),
            }
            for r in rolls
        ],
        "roll_ends_at": order.roll_ends_at.isoformat() if order.roll_ends_at else None,
    }
    state = await roll_state(db, order)

    await db.commit()

    await manager.broadcast({
        "type": "rolling_update",
        "data": {"order_id": state["order_id"], "order_number": state["order_number"]},
    })
    background_tasks.add_task(notify_bot_roll_state, state)

    return response


@router.get("/orders/{order_number}/rolls")
async def bot_get_rolls(
    order_number: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Get the whole roll state of an order, plus each roll's timestamp."""
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper())
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    state = await roll_state(db, order)
    rolls = await load_rolls(db, order.id)

    return {
        **state,
        "rolls": [
            {
                "discord_id": r.booster.discord_id if r.booster else None,
                "username": r.booster.discord_username if r.booster else "Unknown",
                "roll_value": r.roll_value,
                "rolled_at": r.rolled_at.isoformat(),
            }
            for r in rolls
        ],
        "roll_count": len(rolls),
    }


@router.post("/orders/{order_number}/end-roll")
async def bot_end_roll(
    order_number: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """End roll period and determine winner."""
    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    await close_roll(db, order, ActorType.SYSTEM, None)

    # Read everything before the commit: attributes expire afterwards.
    state = await roll_state(db, order)
    order_id = str(order.id)
    customer_id = str(order.customer_id) if order.customer_id else None
    booster_id = str(order.booster_id) if order.booster_id else None
    response = {
        "order_number": order.order_number,
        "winner": state["winner"],
        "all_rolls": state["rolls"],
        "status": state["status"],
        "required_boosters": order.required_boosters,
        "assembly_status": order.assembly_status.value if order.assembly_status else None,
        "pending_acceptance": state["pending_acceptance"],
        "invitation_expires_at": state["invitation_expires_at"],
    }
    if not state["winner"]:
        response["message"] = "No boosters rolled. Order returned to confirmed status."

    await db.commit()

    await announce_closed_roll(db, state)
    background_tasks.add_task(notify_bot_roll_state, state)

    if state["winner"]:
        # Broadcast assignment to web clients (manager auto-resolves UUID → discord_id)
        try:
            await manager.notify_order_update(
                {"id": order_id, "order_number": state["order_number"], "status": state["status"]},
                customer_id,
                booster_id,
            )
        except Exception:
            pass

    return response
```

`announce_closed_roll` se importa en la misma línea que `notify_bot_roll_state`: `from app.routers.orders._helpers import announce_closed_roll, notify_bot_roll_state`. `state["winner"]` y `state["rolls"]` tienen exactamente las claves que la respuesta devolvía antes (`bot.py:1632-1659`); la respuesta sin tiradas gana `all_rolls`, `required_boosters` y `assembly_status`, no pierde ninguna.

- [ ] **Step 5:** Borrar `notify_bot_roll_winner` de `backend/app/routers/orders/_helpers.py` (`_helpers.py:387-403`). Comprobar que nada lo usa y que el backend ya no manda rolls por `team-update`:

```bash
grep -rn "notify_bot_roll_winner\|roll-winner" backend/app
grep -rn "notify_team(.*\"roll\"" backend/app
```

Resultado esperado: sin resultados en los dos.

Borrar también `notify_web_pending_acceptance` de `_helpers.py` (tarea 5) y sus importaciones: `announce_closed_roll` hace ya ese aviso para las dos rutas y para la tarea de fondo. `grep -rn "notify_web_pending_acceptance" backend` no debe devolver nada. La prueba de la tarea 5 que lo interceptaba, `test_bot_close_tells_the_winner_on_the_web` en `backend/tests/test_roll_close.py`, se sustituye entera por:

```python
async def test_bot_close_tells_the_winner_on_the_web(
    bot_client, db_session, customer_user, booster_user, test_service, monkeypatch,
):
    announced = []

    async def fake_announce(db, state):
        announced.append(state)

    monkeypatch.setattr("app.routers.bot.announce_closed_roll", fake_announce)
    order = await _rolling_order(db_session, customer_user.id, test_service.id)
    await _add_roll(db_session, order, booster_user, 90)

    resp = await bot_client.post(f"/bot/orders/{order.order_number}/end-roll")
    assert resp.status_code == 200, resp.text
    assert len(announced) == 1
    assert announced[0]["order_number"] == order.order_number
    assert announced[0]["pending_acceptance"] is True
    assert announced[0]["winner"]["discord_id"] == booster_user.discord_id
```

- [ ] **Step 6:** Ejecutar y comprobar que pasan.

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_roll_sync.py -q
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test -q
```

Resultado esperado: `8 passed` y la batería completa sin fallos. Si alguna prueba de las tareas 4 o 5 parcheaba `notify_team` o `notify_bot_roll_winner` en `rolls.py`, se cambia para parchear `notify_bot_roll_state`, que es lo que ahora se envía.

- [ ] **Step 7:** Pruebas del bot que fallan. Crear `bot/tests/test_roll_sync.py`:

```python
"""Discord renders a round only from the backend's roll state, whoever rolled."""
import pytest

from config import Config

pytestmark = pytest.mark.asyncio


def _open_state(order: dict, rolls: list[dict]) -> dict:
    return {
        "order_id": order["id"], "order_number": order["order_number"], "status": "rolling", "closed": False,
        "required_boosters": order["required_boosters"], "roll_ends_at": "2099-01-01T00:00:00", "rolls": rolls,
        "winner": None, "pending_acceptance": False, "invitation_expires_at": None,
    }


@pytest.fixture(autouse=True)
def _orders_channel(monkeypatch, orders_channel):
    monkeypatch.setattr(Config, "ORDER_CHANNEL_ID", orders_channel.id)


async def test_web_roll_arriving_by_webhook_updates_the_embed(booster_cog, make_order, make_roll_view):
    order = make_order()
    view = make_roll_view(order)

    await booster_cog.apply_roll_state(
        _open_state(order, [{"discord_id": "555", "username": "WebBooster", "roll_value": 91}])
    )

    embed = view.message.edits[-1]["embed"]
    fields = {f.name: f.value for f in embed.fields}
    assert fields["🎲 Current Rolls"] == "🥇 WebBooster: **91**"
    assert "No one yet" not in "".join(fields.values())


async def test_round_opened_on_the_web_is_published(booster_cog, make_order, fake_api, orders_channel):
    order = make_order(status="rolling")
    fake_api.responses["get_order_rolls"] = {**_open_state(order, []), "roll_count": 0}
    fake_api.responses["get_order"] = order

    await booster_cog.publish_open_round(order["order_number"])

    assert order["order_number"] in booster_cog._active_roll_views
    assert len(orders_channel.sent) == 1
    assert orders_channel.sent[0].embeds[0].title == f"Order Available: {order['order_number']}"
    assert fake_api.called("start_roll") == []


async def test_closed_round_is_not_published_again(booster_cog, make_order, fake_api, orders_channel):
    order = make_order(status="confirmed")
    closed = {**_open_state(order, []), "status": "confirmed", "closed": True, "roll_count": 0}
    fake_api.responses["get_order_rolls"] = closed

    await booster_cog.publish_open_round(order["order_number"])

    assert orders_channel.sent == []
    assert booster_cog._active_roll_views == {}


async def test_restart_reattaches_open_rounds_once(booster_cog, make_order, make_roll_view, fake_api, monkeypatch):
    attached = make_order(order_number="WOW-0001", status="rolling")
    orphan = make_order(order_number="WOW-0002", status="rolling")
    make_roll_view(attached)
    published = []

    async def record(number):
        published.append(number)

    monkeypatch.setattr(booster_cog, "publish_open_round", record)
    fake_api.responses["list_orders"] = lambda status=None, **kwargs: [attached, orphan] if status == "rolling" else []

    await booster_cog.check_orders_task.coro(booster_cog)

    assert published == ["WOW-0002"]


async def test_legacy_roll_paths_are_gone(booster_cog):
    import webhook_handlers

    assert not hasattr(webhook_handlers, "handle_roll_winner")
    assert not hasattr(booster_cog, "sync_roll")
```

`check_orders_task.coro(cog)` ejecuta una vuelta del bucle sin arrancarlo, igual que en `tests/test_check_orders.py` (tarea 3). `FakeMessage.embeds` contiene el embed con el que se envió el mensaje (contrato del arnés de la tarea 3).

En `bot/tests/test_roll_view.py`, sustituye `test_first_roll_is_announced_with_the_backend_deadline` completa por:

```python
async def test_first_roll_is_announced_and_rendering_waits_for_the_state(
    make_order, make_roll_view, fake_api, orders_channel
):
    order = make_order()
    view = make_roll_view(order)
    fake_api.responses["roll_on_order"] = {
        "order_number": order["order_number"],
        "your_roll": 87,
        "all_rolls": [{"discord_id": "222", "username": "Ana", "roll_value": 87}],
        "roll_ends_at": "2099-01-01T00:00:00",
    }
    interaction = _interaction(orders_channel)

    await view.handle_roll(interaction, "Tank")

    assert interaction.followup.sent[0][0] == "You rolled 87 as Tank!"
    announcement = orders_channel.sent[-1].content
    assert announcement.startswith("🎲 **Ana** (Tank) rolled **87**! Timer started - ")
    assert announcement.endswith(" seconds remaining!")
    # The embed is rendered when the backend's state arrives, not from the roll response.
    assert view.message.edits == []
    assert fake_api.called("end_roll") == []
```

- [ ] **Step 8:** Ejecutarlas y comprobar que fallan.

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot tests/test_roll_sync.py tests/test_roll_view.py -q
```

Resultado esperado: fallan `test_round_opened_on_the_web_is_published`, `test_closed_round_is_not_published_again` y `test_restart_reattaches_open_rounds_once` con `AttributeError: 'BoosterCog' object has no attribute 'publish_open_round'`, `test_legacy_roll_paths_are_gone` porque `handle_roll_winner` existe, y la prueba de `test_roll_view.py` porque `handle_roll` todavía edita el mensaje. `test_web_roll_arriving_by_webhook_updates_the_embed` pasa ya: `apply_roll_state` es de la tarea 6 y queda como prueba de regresión.

- [ ] **Step 9:** `bot/cogs/tickets.py`. Sustituye `OrderRollView.handle_roll` completa por:

```python
    async def handle_roll(self, interaction: discord.Interaction, role: str):
        """Register the roll in the backend and announce it. The embed follows the backend's roll state."""
        result = await self.api.roll_on_order(
            self.order["order_number"],
            str(interaction.user.id),
            metadata={"role": role}
        )

        if not result:
            await interaction.followup.send(
                "Failed to register roll. Please try again.",
                ephemeral=True
            )
            return

        if "error" in result:
            await interaction.followup.send(
                result["error"],
                ephemeral=True
            )
            return

        roll_value = result.get("your_roll", 0)
        roll_count = len(result.get("all_rolls", []))
        self.rolled_discord_ids.add(str(interaction.user.id))

        await interaction.followup.send(f"You rolled {roll_value} as {role}!", ephemeral=True)

        if roll_count == 1:
            seconds = seconds_left(result.get("roll_ends_at"))
            text = (
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! "
                f"Timer started - {seconds} seconds remaining!"
            )
        else:
            text = (
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! "
                f"({roll_count} boosters in the roll)"
            )
        msg = await interaction.channel.send(text)
        self.roll_messages.append(msg)
        # No local render: the backend sends /webhook/roll-state for this roll too,
        # and BoosterCog.apply_roll_state edits the embed from it.
```

Sustituye el bloque de reenganche del principio de `check_orders_task` (el bucle sobre `list_orders(status="rolling")` que dejó la tarea 6) por:

```python
            # After a restart, or if a webhook was lost, rounds still open in the API
            # have no view here: fetch their state once and publish them.
            for current in await self.api.list_orders(status="rolling"):
                number = current["order_number"]
                if number not in self._active_roll_views:
                    await self.publish_open_round(number)
```

Borra `sync_roll` completo y pon en su lugar:

```python
    async def publish_open_round(self, number: str) -> None:
        """Fetch the state of a round that is open in the API and render it.

        Used when the web opens a round and when the bot finds, after a
        restart, a rolling order it has no message for.
        """
        state = await self.api.get_order_rolls(number)
        if not state or state.get("closed") is not False:
            return
        await self.apply_roll_state(state)
```

- [ ] **Step 10:** `bot/webhook_handlers.py`. Sustituye `handle_team_update` completa (`webhook_handlers.py:2005-2018`) por estas dos funciones y borra `handle_roll_winner` completa (`webhook_handlers.py:2021-2125`, con los cambios de la tarea 5):

```python
async def handle_team_update(request):
    """Apply a committed web change to the matching Discord ticket."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        raise web.HTTPUnauthorized()
    data = await request.json()
    number = data.get("order_number")
    if not number:
        raise web.HTTPBadRequest()
    action = data.get("action", "roll")
    # Rolls no longer travel here: they arrive on /webhook/roll-state with the whole state.
    if action != "roll":
        await _bot.get_cog("RecruitmentCog").apply_web_change(number, action, data)
    return web.json_response({"success": True})


async def handle_roll_started(request):
    """The web opened a round: publish it in the orders channel."""
    if not _verify_api_key(request.headers.get("X-Bot-Key")):
        raise web.HTTPUnauthorized()
    data = await request.json()
    number = data.get("order_number")
    if not number:
        raise web.HTTPBadRequest()
    await _bot.get_cog("BoosterCog").publish_open_round(number)
    return web.json_response({"success": True})
```

En `bot/webhook_server.py`, la importación de la línea 20 pasa a `handle_team_update, handle_roll_state, handle_roll_started,` (sin `handle_roll_winner`) y las rutas de las líneas 108-110 quedan:

```python
    app.router.add_post("/webhook/team-update", handle_team_update)
    app.router.add_post("/webhook/roll-started", handle_roll_started)
    app.router.add_post("/webhook/roll-state", handle_roll_state)
```

Comprobar que no queda nada del camino antiguo:

```bash
grep -rn "sync_roll\|handle_roll_winner\|roll-winner" bot --include=*.py
```

Resultado esperado: sin resultados. `SharedAPI.get_order_rolls` (`bot/shared_api.py:339`) no cambia: devuelve el JSON tal cual, ahora con las claves del estado.

Pruebas anteriores del bot que dejan de valer con este paso: en `bot/tests/test_roll_close.py` (tarea 5) se borra `test_roll_winner_webhook_opens_no_ticket_for_a_pending_winner`, porque `handle_roll_winner` ya no existe, y se borra el archivo `bot/tests/test_roll_timer.py` (tarea 4): su última prueba interceptaba `sync_roll` y la sustituye `test_restart_reattaches_open_rounds_once`. Los borrados entran en el commit con `git add -A bot/tests backend/tests` antes del `git commit` del último paso.

- [ ] **Step 11:** Ejecutar todo y comprobar que pasa.

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot -q
```

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test -q
```

Resultado esperado: las dos baterías sin fallos (5 pruebas nuevas en `bot/tests/test_roll_sync.py`). El frontend no cambia: `rolling_update` ya invalida las consultas de rolls en `frontend/src/hooks/useWebSocket.ts:157-164`.

- [ ] **Step 12:** Commit y push.

```bash
git add backend/app/routers/orders/rolls.py backend/app/routers/bot.py backend/app/routers/orders/_helpers.py backend/tests/test_roll_sync.py bot/cogs/tickets.py bot/webhook_handlers.py bot/webhook_server.py bot/tests/test_roll_sync.py bot/tests/test_roll_view.py
git commit -m "feat: render Discord rolls from the backend's roll state

A solo roll made on the web never reached Discord and a roll closed on the
web left the Discord button active, because each side told the other through
a different, partial message. Every roll and every closure, from either
router, now sends the whole roll state once and the bot renders only from
it, so the legacy roll-winner webhook and the bot's re-fetch are removed.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
git push origin codex/entorno-local-aislado
```

### Task 8: Aceptar o rechazar desde los dos lados

Hasta aquí el ganador de un roll individual solo puede aceptar en la web. Esta tarea saca las reglas de aceptar, rechazar y caducar a un servicio, las expone al bot con rutas propias, pone los botones en el mensaje directo del ganador y hace que rechazo y caducidad se vean en Discord y devuelvan el pedido a un roll nuevo.

Dos cosas entran aquí aunque el encargo no las nombraba, porque D1 las vuelve alcanzables en cada rechazo (están en «Dudas y supuestos»):

- **S6.** `GET /bot/assembly/expired` (`backend/app/routers/bot.py:2403-2434`) lista todas las invitaciones caducadas, también las de pedidos individuales, y `POST /bot/assembly/expire/{id}` (`bot.py:2437-2494`) solo marca la plaza `DECLINED`: no limpia `order.booster_id` ni `roll_winner_id`. El bot lo recorre cada 30 s (`bot/cogs/recruitment.py:709-723`) y el backend cada 60 s (`backend/app/main.py:643`), así que casi siempre gana el bot y el pedido queda `CONFIRMED`, con booster y fuera de la cola. Desde la Task 5 todo ganador de Discord queda invitado, de modo que pasaría en cada caducidad.
- **S4, lo mínimo.** Al volver a abrir un roll siguen las tiradas de la ronda anterior (`backend/app/routers/orders/rolls.py:65-73`, `bot.py:1392-1394`): quien ya tiró recibe «You have already rolled on this order» y la tirada más alta antigua, la de quien rechazó, volvería a ganar.

**Files:**
- Create: `backend/app/services/assignment_service.py`, `backend/tests/test_assignment_sync.py`, `bot/tests/test_assignment_decision.py`
- Modify: `backend/app/routers/orders/booster.py:591-746` (los dos endpoints), `backend/app/routers/bot.py` (imports `:4`, `:15-35`; rutas nuevas tras `bot_end_roll`; `:1392-1394`; `:2403-2494`), `backend/app/main.py:630-718`, `backend/app/services/roll_service.py` (`reset_round`), `backend/app/routers/orders/rolls.py:65-73`, `bot/shared_api.py` (tras `end_roll`, `:355-370`), `bot/cogs/tickets.py` (vista nueva, `send_pending_acceptance_dm`, `on_assignment_update`, `release_assignment`, `cog_load`), `bot/roll_embed.py` (`build_released_embed`), `bot/tests/fakes.py` (`FakeAPI`)

**Interfaces:**
- Consumes: `notify_bot_assignment(order_number, action, booster_discord_id)` (Task 5), `close_roll` reutiliza la plaza anterior del mismo booster (Task 5), `BoosterCog.find_roll_message`, `build_pending_dm_embed`, `BoosterCog.accepted_orders` (Task 5), arnés del bot (Task 3).
- Produces:
  - `assignment_service.accept_assignment(db, order, user) -> None`, `decline_assignment(db, order, user) -> None`, `expire_assignment(db, order, order_booster) -> None`. El llamador bloquea la fila del pedido; lanzan `HTTPException` con los códigos y textos actuales de la web; hacen `flush`, no `commit`.
  - `roll_service.reset_round(db, order) -> None`.
  - `main.expire_assignments(db) -> list[tuple[str, str | None]]` (número de pedido e ID de Discord de cada plaza caducada).
  - `POST /bot/orders/{order_number}/assignment/accept|decline`, cuerpo `{"discord_id": "..."}`, respuesta `{"success": true, "order_number": "...", "status": "..."}`.
  - `SharedAPIClient.accept_assignment(order_number, discord_id) -> dict | None` y `decline_assignment(...)`, con `{"error": detail}` en 400, 403 y 404.
  - `AssignmentDecisionView(api)` (persistente, `assignment:accept` / `assignment:decline`), `order_number_from_dm(message) -> str | None`, `BoosterCog.release_assignment(order_number, action, booster_discord_id)`, `roll_embed.build_released_embed(order_number, username, action) -> discord.Embed`.

- [ ] **Step 1: pruebas de backend que fallan.** Crear `backend/tests/test_assignment_sync.py`:

```python
"""A roll-won assignment is accepted, declined and expired by one rule,
whether the booster acts on the web or in Discord."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models.order import (
    BoostStep,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderRoll,
    OrderStatus,
    _utc_now_naive,
)
from app.services.assembly_service import calculate_payout_per_booster
from tests.test_assignment import _create_confirmed_order, _roll_and_end

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def bot_notices(monkeypatch):
    """Record what the backend tells the bot instead of calling it."""
    sent: list[tuple[str, str, str | None]] = []

    async def record(order_number, action, booster_discord_id):
        sent.append((order_number, action, booster_discord_id))

    async def ignore(*args, **kwargs):
        return None

    monkeypatch.setattr("app.routers.orders._helpers.notify_bot_assignment", record)
    monkeypatch.setattr("app.routers.orders.booster.notify_bot_assignment", record, raising=False)
    monkeypatch.setattr("app.routers.bot.notify_bot_assignment", record, raising=False)
    for target in (
        "app.routers.orders.rolls.notify_bot_roll_state",
        "app.routers.orders.rolls.notify_bot_roll_started",
        "app.routers.bot.notify_bot_roll_state",
    ):
        monkeypatch.setattr(target, ignore, raising=False)
    return sent


async def _pending(admin_client, booster_client, test_service, db_session):
    """A solo order whose roll was won by TestBooster and is waiting for acceptance."""
    order_id = await _create_confirmed_order(admin_client, test_service)
    await _roll_and_end(admin_client, booster_client, order_id)
    order = (
        await db_session.execute(select(Order).where(Order.id == uuid.UUID(order_id)))
    ).scalar_one()
    slot = (
        await db_session.execute(select(OrderBooster).where(OrderBooster.order_id == order.id))
    ).scalar_one()
    assert slot.status == OrderBoosterStatus.INVITED
    return order, slot


async def _decide(via, decision, order, booster_client, bot_client, discord_id):
    if via == "web":
        return await booster_client.post(f"/orders/{order.id}/{decision}-assignment")
    return await bot_client.post(
        f"/bot/orders/{order.order_number}/assignment/{decision}",
        json={"discord_id": discord_id},
    )


async def _expire_now(db_session, slot):
    slot.invitation_expires_at = _utc_now_naive() - timedelta(minutes=1)
    await db_session.commit()


@pytest.mark.parametrize("via", ["web", "discord"])
async def test_accept_leaves_the_same_state_from_web_and_discord(
    via, admin_client, booster_client, bot_client, db_session, booster_user, test_service, bot_notices,
):
    order, slot = await _pending(admin_client, booster_client, test_service, db_session)

    resp = await _decide(via, "accept", order, booster_client, bot_client, booster_user.discord_id)

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "in_progress"
    await db_session.refresh(order)
    await db_session.refresh(slot)
    assert order.status == OrderStatus.IN_PROGRESS
    assert order.current_step == BoostStep.WAITING
    assert order.started_at is not None
    assert order.booster_id == booster_user.id
    assert slot.status == OrderBoosterStatus.ACTIVE
    assert slot.accepted_at is not None
    assert slot.payout_amount == calculate_payout_per_booster(
        order.total_gold, 1, get_settings().booster_earnings_rate_bp
    )
    assert bot_notices == [(order.order_number, "accepted", booster_user.discord_id)]


@pytest.mark.parametrize("via", ["web", "discord"])
async def test_decline_returns_the_order_to_the_queue_from_web_and_discord(
    via, admin_client, booster_client, bot_client, db_session, booster_user, test_service, bot_notices,
):
    order, slot = await _pending(admin_client, booster_client, test_service, db_session)

    resp = await _decide(via, "decline", order, booster_client, bot_client, booster_user.discord_id)

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "confirmed"
    await db_session.refresh(order)
    await db_session.refresh(slot)
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id is None
    assert order.roll_winner_id is None
    assert slot.status == OrderBoosterStatus.DECLINED
    queue = await booster_client.get("/orders/queue")
    assert str(order.id) in {item["id"] for item in queue.json()}
    assert bot_notices == [(order.order_number, "declined", booster_user.discord_id)]


async def test_discord_decisions_return_the_web_errors(
    admin_client, booster_client, bot_client, client, db_session,
    booster_user, booster2_user, customer_user, test_service, bot_notices,
):
    order, slot = await _pending(admin_client, booster_client, test_service, db_session)
    path = f"/bot/orders/{order.order_number}/assignment"

    for decision in ("accept", "decline"):
        cases = [
            (path, booster2_user.discord_id, 403, "You are not the assigned booster"),
            (path, "000000000000000000", 404, "User not found"),
            (path, customer_user.discord_id, 403, "Booster or admin access required"),
            ("/bot/orders/WOW-999999/assignment", booster_user.discord_id, 404, "Order not found"),
        ]
        for base, discord_id, status, detail in cases:
            resp = await bot_client.post(f"{base}/{decision}", json={"discord_id": discord_id})
            assert (resp.status_code, resp.json()["detail"]) == (status, detail)
        unsigned = await client.post(f"{path}/{decision}", json={"discord_id": booster_user.discord_id})
        assert unsigned.status_code == 401

    await _expire_now(db_session, slot)
    resp = await bot_client.post(f"{path}/accept", json={"discord_id": booster_user.discord_id})
    assert (resp.status_code, resp.json()["detail"]) == (400, "Assignment has expired")
    assert bot_notices == []


async def test_expiry_releases_the_order_and_tells_discord(
    admin_client, booster_client, db_session, booster_user, test_service, bot_notices,
):
    from app.main import expire_assignments

    order, slot = await _pending(admin_client, booster_client, test_service, db_session)
    await _expire_now(db_session, slot)

    expired = await expire_assignments(db_session)

    assert expired == [(order.order_number, booster_user.discord_id)]
    await db_session.refresh(order)
    await db_session.refresh(slot)
    assert slot.status == OrderBoosterStatus.DECLINED
    assert order.status == OrderStatus.CONFIRMED
    assert order.booster_id is None
    assert order.roll_winner_id is None
    assert bot_notices == [(order.order_number, "expired", booster_user.discord_id)]


async def test_discord_expiry_loop_applies_the_shared_rule_to_solo_orders(
    admin_client, booster_client, bot_client, db_session, booster_user, test_service, bot_notices,
):
    order, slot = await _pending(admin_client, booster_client, test_service, db_session)
    await _expire_now(db_session, slot)

    listed = await bot_client.get("/bot/assembly/expired")
    assert listed.status_code == 200
    assert order.order_number not in {item["order_number"] for item in listed.json()["expired"]}

    resp = await bot_client.post(f"/bot/assembly/expire/{slot.id}")
    assert resp.status_code == 200, resp.text
    await db_session.refresh(order)
    await db_session.refresh(slot)
    assert slot.status == OrderBoosterStatus.DECLINED
    assert order.booster_id is None
    assert order.roll_winner_id is None
    assert bot_notices == [(order.order_number, "expired", booster_user.discord_id)]


@pytest.mark.parametrize("via", ["web", "discord"])
async def test_a_new_round_after_a_decline_starts_clean(
    via, admin_client, booster_client, bot_client, db_session, test_service, bot_notices,
):
    order, slot = await _pending(admin_client, booster_client, test_service, db_session)
    declined = await booster_client.post(f"/orders/{order.id}/decline-assignment")
    assert declined.status_code == 200, declined.text

    if via == "web":
        opened = await admin_client.post(
            f"/orders/{order.id}/start-roll", json={"roll_duration_minutes": 5}
        )
    else:
        opened = await bot_client.post(
            f"/bot/orders/{order.order_number}/start-roll", json={"roll_duration_minutes": 5}
        )
    assert opened.status_code == 200, opened.text
    left = await db_session.scalar(
        select(func.count()).select_from(OrderRoll).where(OrderRoll.order_id == order.id)
    )
    assert left == 0

    again = await booster_client.post(f"/orders/{order.id}/roll")
    assert again.status_code == 200, again.text
    assert len(again.json()["current_rolls"]) == 1

    closed = await admin_client.post(f"/orders/{order.id}/end-roll")
    assert closed.status_code == 200, closed.text
    await db_session.refresh(slot)
    assert slot.status == OrderBoosterStatus.INVITED
    assert slot.invitation_expires_at > _utc_now_naive()
```

- [ ] **Step 2: verlas fallar.** Desde la raíz, en PowerShell:

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_assignment_sync.py -q
```

Esperado: `8 failed, 1 passed`. Pasa solo `test_accept_leaves_the_same_state_from_web_and_discord[web]` (la web ya acepta y ya avisa desde la Task 5). El resto falla por lo que falta: las variantes `discord` y `test_discord_decisions_return_the_web_errors` reciben 404 porque las rutas no existen; `decline[web]` porque nadie envía `declined`; `test_expiry_...` con `ImportError: cannot import name 'expire_assignments'`; `test_discord_expiry_loop_...` porque el pedido individual sí aparece en la lista; las dos de `test_a_new_round_...` porque queda 1 tirada antigua (`assert 1 == 0`).

- [ ] **Step 3: el servicio.** Crear `backend/app/services/assignment_service.py`. El cuerpo es el de `booster.py:605-654`, `booster.py:701-722` y `main.py:675-684`, sin cambios de regla:

```python
"""Accept, decline and expire a solo assignment.

One rule for the web endpoints, the bot endpoints and the expiry task.
The caller locks the order row and commits; these functions only flush.
"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.order import (
    ActorType,
    BoostStep,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderStatus,
    _utc_now_naive,
)
from app.models.user import User
from app.services.assembly_service import assembly_service, calculate_payout_per_booster
from app.services.state_machine import execute_status_transition, execute_step_transition


async def accept_assignment(db: AsyncSession, order: Order, user: User) -> None:
    """The assigned booster accepts: slot ACTIVE with its payout locked, order IN_PROGRESS."""
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="This order has been cancelled")
    if order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="You are not the assigned booster")

    # Reassignment resets the order to CONFIRMED but gives the new lead an
    # ACTIVE slot. Only solo orders can start here without a pending invitation.
    eligible = [OrderBoosterStatus.INVITED]
    if order.status == OrderStatus.CONFIRMED and order.required_boosters == 1:
        eligible.append(OrderBoosterStatus.ACTIVE)
    ob_result = await db.execute(
        select(OrderBooster).where(
            OrderBooster.order_id == order.id,
            OrderBooster.booster_id == user.id,
            OrderBooster.status.in_(eligible),
        ).with_for_update()
    )
    order_booster = ob_result.scalar_one_or_none()
    if not order_booster:
        raise HTTPException(status_code=400, detail="No pending assignment found")

    if (order_booster.status == OrderBoosterStatus.INVITED and order_booster.invitation_expires_at
            and order_booster.invitation_expires_at < _utc_now_naive()):
        raise HTTPException(status_code=400, detail="Assignment has expired")

    order_booster.status = OrderBoosterStatus.ACTIVE
    order_booster.accepted_at = _utc_now_naive()
    order_booster.payout_amount = calculate_payout_per_booster(
        order.total_gold, order.required_boosters, get_settings().booster_earnings_rate_bp
    )

    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.IN_PROGRESS,
        actor_type=ActorType.BOOSTER,
        actor_id=user.id,
    )
    # Auto-set initial tracking step to WAITING
    await execute_step_transition(
        db=db,
        order=order,
        new_step=BoostStep.WAITING,
        actor_type=ActorType.SYSTEM,
        actor_id=None,
    )
    await db.flush()


async def decline_assignment(db: AsyncSession, order: Order, user: User) -> None:
    """The invited booster declines: slot DECLINED, order stays CONFIRMED and unassigned."""
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="This order has been cancelled")
    if order.booster_id != user.id:
        raise HTTPException(status_code=403, detail="You are not the assigned booster")

    ob_result = await db.execute(
        select(OrderBooster).where(
            OrderBooster.order_id == order.id,
            OrderBooster.booster_id == user.id,
            OrderBooster.status == OrderBoosterStatus.INVITED,
        ).with_for_update()
    )
    order_booster = ob_result.scalar_one_or_none()
    if not order_booster:
        raise HTTPException(status_code=400, detail="No pending assignment found")

    order_booster.status = OrderBoosterStatus.DECLINED
    order.booster_id = None
    order.roll_winner_id = None
    await db.flush()


async def expire_assignment(db: AsyncSession, order: Order, order_booster: OrderBooster) -> None:
    """The 30 minutes passed: same outcome as a decline.

    Raises ValueError when the slot is no longer INVITED.
    """
    await assembly_service.expire_invitation(db, order_booster)
    order.booster_id = None
    order.roll_winner_id = None
    await db.flush()
```

- [ ] **Step 4: los endpoints de la web usan el servicio.** En `backend/app/routers/orders/booster.py`, añadir `from app.services import assignment_service` bajo la línea 34 y comprobar que la Task 5 dejó `BackgroundTasks` en el import de `fastapi` (línea 4) y `notify_bot_assignment` en el import de `app.routers.orders._helpers` (líneas 36-40); si falta alguno, añadirlo. Sustituir las dos funciones (`booster.py:591-746`) por:

```python
@router.post("/{order_id}/accept-assignment", response_model=OrderResponse)
async def accept_assignment(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Accept an assigned order (booster only)."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    await assignment_service.accept_assignment(db, order, user)

    # Save fields before commit to avoid MissingGreenlet
    booster_username = user.discord_username
    booster_discord_id = user.discord_id
    order_id_str = str(order.id)
    order_number = order.order_number

    await db.commit()

    # Eagerly reload order with service for response
    reload_result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id)
    )
    order = reload_result.scalar_one()

    # Notify customer that booster accepted
    await notify_booster_assigned(db, order, booster_username)

    await manager.broadcast({
        "type": "order_update",
        "data": {
            "order_id": order_id_str,
            "order_number": order_number,
            "status": order.status.value,
        }
    })

    # Discord opens the order ticket when it hears the acceptance
    background_tasks.add_task(notify_bot_assignment, order_number, "accepted", booster_discord_id)

    return OrderResponse.model_validate(order)


@router.post("/{order_id}/decline-assignment", response_model=OrderResponse)
async def decline_assignment(
    order_id: UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_booster_or_admin),
    db: AsyncSession = Depends(get_db)
):
    """Decline an assigned order (booster only). Returns order to queue."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    await assignment_service.decline_assignment(db, order, user)

    order_id_str = str(order.id)
    order_number = order.order_number
    booster_discord_id = user.discord_id

    await db.commit()

    reload_result = await db.execute(
        select(Order)
        .options(selectinload(Order.service))
        .where(Order.id == order_id)
    )
    order = reload_result.scalar_one()

    # Broadcast order update so queue refreshes
    await manager.broadcast({
        "type": "order_update",
        "data": {
            "order_id": order_id_str,
            "order_number": order_number,
            "status": order.status.value,
        }
    })

    # Discord updates the roll message and posts the order again
    background_tasks.add_task(notify_bot_assignment, order_number, "declined", booster_discord_id)

    return OrderResponse.model_validate(order)
```

Después, `grep -n "execute_status_transition\|execute_step_transition\|calculate_payout_per_booster\|BoostStep\|ActorType\|_utc_now_naive" backend/app/routers/orders/booster.py` y quitar de las líneas de import (16-19 y 34) los nombres que solo aparezcan en su propio import.

- [ ] **Step 5: las rutas del bot.** En `backend/app/routers/bot.py`: el import de la línea 4 incluye `BackgroundTasks` (`from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Header, Query, Request`; la Task 7 puede haberlo añadido ya), y bajo la línea 19 se añaden:

```python
from app.routers.orders._helpers import notify_bot_assignment
from app.services import assignment_service
```

Tras `bot_end_roll` (termina en `bot.py:1663` antes de este plan) añadir:

```python
# ==================== ASSIGNMENT (ACCEPT / DECLINE) BOT ENDPOINTS ====================

class AssignmentBotRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    discord_id: str = Field(..., max_length=50)


async def _assignment_actor(db: AsyncSession, order_number: str, discord_id: str) -> tuple[Order, User]:
    """Resolve who is deciding and lock the order, with the checks the web session applies."""
    user_result = await db.execute(select(User).where(User.discord_id == discord_id))
    user = user_result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail="Booster or admin access required")

    result = await db.execute(
        select(Order).where(Order.order_number == order_number.upper()).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order, user


@router.post("/orders/{order_number}/assignment/accept")
async def bot_accept_assignment(
    order_number: str,
    data: AssignmentBotRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """The roll winner accepts from Discord. Same rule as the web endpoint."""
    order, user = await _assignment_actor(db, order_number, data.discord_id)
    await assignment_service.accept_assignment(db, order, user)

    order_id = order.id
    saved_order_number = order.order_number
    booster_username = user.discord_username
    booster_discord_id = user.discord_id

    await db.commit()

    reload_result = await db.execute(
        select(Order).options(selectinload(Order.service)).where(Order.id == order_id)
    )
    order = reload_result.scalar_one()
    status = order.status.value

    await notify_booster_assigned(db, order, booster_username)
    await manager.broadcast({
        "type": "order_update",
        "data": {"order_id": str(order_id), "order_number": saved_order_number, "status": status},
    })
    background_tasks.add_task(notify_bot_assignment, saved_order_number, "accepted", booster_discord_id)

    return {"success": True, "order_number": saved_order_number, "status": status}


@router.post("/orders/{order_number}/assignment/decline")
async def bot_decline_assignment(
    order_number: str,
    data: AssignmentBotRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """The roll winner declines from Discord. The order goes back to the queue."""
    order, user = await _assignment_actor(db, order_number, data.discord_id)
    await assignment_service.decline_assignment(db, order, user)

    order_id = str(order.id)
    saved_order_number = order.order_number
    status = order.status.value
    booster_discord_id = user.discord_id

    await db.commit()

    await manager.broadcast({
        "type": "order_update",
        "data": {"order_id": order_id, "order_number": saved_order_number, "status": status},
    })
    background_tasks.add_task(notify_bot_assignment, saved_order_number, "declined", booster_discord_id)

    return {"success": True, "order_number": saved_order_number, "status": status}
```

- [ ] **Step 6: la tarea de caducidad usa el servicio.** En `backend/app/main.py`, sustituir `expired_assignment_task` entera (`main.py:630-718`) por:

```python
async def expire_assignments(db) -> list[tuple[str, str | None]]:
    """Expire every solo assignment past its 30 minutes.

    Returns (order_number, booster_discord_id) for each one, after telling
    the web and the bot. Team invitations are handled by assembly.
    """
    from app.services import assignment_service
    from app.services.assembly_service import assembly_service
    from app.models.order import Order, OrderBooster, OrderBoosterStatus
    from app.models.user import User
    from app.routers.orders._helpers import notify_bot_assignment
    from sqlalchemy import select

    expired: list[tuple[str, str | None]] = []
    for ob in await assembly_service.get_expired_invitations(db):
        # Re-lock the OrderBooster and Order rows to prevent a race with a
        # concurrent accept (which also uses FOR UPDATE).
        ob_check = await db.execute(
            select(OrderBooster).where(OrderBooster.id == ob.id).with_for_update()
        )
        locked_ob = ob_check.scalar_one_or_none()
        if not locked_ob or locked_ob.status != OrderBoosterStatus.INVITED:
            await db.rollback()
            continue

        order_result = await db.execute(
            select(Order).where(Order.id == locked_ob.order_id).with_for_update()
        )
        order = order_result.scalar_one_or_none()
        if not order or order.required_boosters != 1:
            await db.rollback()
            continue

        booster_result = await db.execute(select(User).where(User.id == locked_ob.booster_id))
        booster_user = booster_result.scalar_one_or_none()
        booster_discord_id = booster_user.discord_id if booster_user else None
        booster_id_str = str(locked_ob.booster_id)
        order_id_str = str(order.id)
        order_number = order.order_number
        order_status = order.status.value

        await assignment_service.expire_assignment(db, order, locked_ob)
        await db.commit()

        if booster_discord_id:
            await manager.send_personal({
                "type": "notification",
                "data": {
                    "notification_type": "assignment_expired",
                    "title": "Assignment Expired",
                    "message": f"Your assignment for order {order_number} has expired.",
                    "order_id": order_id_str,
                }
            }, booster_discord_id)

        # Broadcast order update so it reappears in queue
        await manager.broadcast({
            "type": "order_update",
            "data": {
                "order_id": order_id_str,
                "order_number": order_number,
                "status": order_status,
            }
        })
        await notify_bot_assignment(order_number, "expired", booster_discord_id)

        audit_logger.info(
            "[ASSIGNMENT] Expired assignment for order %s, booster %s",
            order_number, booster_id_str
        )
        expired.append((order_number, booster_discord_id))
    return expired


async def expired_assignment_task():
    """Expire single-booster assignments that have timed out (30 min)."""
    from app.database import async_session

    while True:
        try:
            await asyncio.sleep(60)  # Check every 60 seconds

            async with async_session() as db:
                await expire_assignments(db)

        except asyncio.CancelledError:
            raise
        except Exception as e:
            audit_logger.error("[ASSIGNMENT] Error in expiry task: %s", e, exc_info=True)
```

- [ ] **Step 7: el bucle de caducidad del bot deja de romper los pedidos individuales (S6).** En `backend/app/routers/bot.py`, en `bot_get_expired_invitations`, la consulta de `bot.py:2410-2420` ya excluye los pedidos individuales desde la Task 5 (Step 8b) y queda así:

```python
    result = await db.execute(
        select(OrderBooster)
        .join(Order, OrderBooster.order_id == Order.id)
        .where(
            OrderBooster.status == OrderBoosterStatus.INVITED,
            OrderBooster.invitation_expires_at < now,
            # Solo assignments are expired by the backend task with the shared rule.
            Order.required_boosters > 1,
        )
        .options(
            joinedload(OrderBooster.order),
            joinedload(OrderBooster.booster),
        )
    )
```

y sustituir `bot_expire_invitation` entera (`bot.py:2437-2494`) por:

```python
@router.post("/assembly/expire/{order_booster_id}")
async def bot_expire_invitation(
    order_booster_id: UUID,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Expire a stale invitation (set to DECLINED to free the slot)."""
    # Lock the row first (no eager loading to avoid FOR UPDATE + JOIN conflict)
    ob_result = await db.execute(
        select(OrderBooster)
        .where(OrderBooster.id == order_booster_id)
        .with_for_update()
    )
    ob = ob_result.scalar_one_or_none()
    if not ob:
        raise HTTPException(status_code=404, detail="OrderBooster not found")

    order_result = await db.execute(
        select(Order).where(Order.id == ob.order_id).with_for_update()
    )
    order = order_result.scalar_one()

    booster_result = await db.execute(
        select(User).where(User.id == ob.booster_id)
    )
    booster = booster_result.scalar_one_or_none()

    is_solo = order.required_boosters == 1
    try:
        if is_solo:
            # A solo invitation is a roll-won assignment: the order goes back to the queue too.
            await assignment_service.expire_assignment(db, order, ob)
        else:
            await assembly_service.expire_invitation(db, ob)
    except ValueError as exc:
        logger.warning("Expire invitation %s failed: %s", order_booster_id, exc)
        raise HTTPException(status_code=400, detail="Cannot expire invitation")

    # Save IDs before commit to avoid MissingGreenlet on lazy-load
    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)
    ws_booster_id = str(ob.booster_id)
    ob_id = str(ob.id)
    booster_discord_id = booster.discord_id if booster else None

    await db.commit()

    # Fire-and-forget WebSocket notification
    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
            ws_booster_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    if is_solo:
        background_tasks.add_task(notify_bot_assignment, ws_order_number, "expired", booster_discord_id)

    return {
        "order_booster_id": ob_id,
        "status": "declined",
        "order_number": ws_order_number,
        "booster_discord_id": booster_discord_id,
    }
```

- [ ] **Step 8: una ronda nueva empieza limpia.** En `backend/app/services/roll_service.py` añadir `delete` al import de `sqlalchemy` y, al final del módulo:

```python
async def reset_round(db: AsyncSession, order: Order) -> None:
    """A new round starts clean: rolls of an earlier round must not block or win it."""
    await db.execute(delete(OrderRoll).where(OrderRoll.order_id == order.id))
    # The collection may be loaded in this session; the next query reloads it.
    db.expire(order, ["rolls"])
```

En `backend/app/routers/orders/rolls.py`, importar `reset_round` junto a los demás nombres de `app.services.roll_service` y, justo antes del comentario `# Set roll end time and change status via state machine` (`rolls.py:65`), añadir:

```python
    await reset_round(db, order)
```

En `backend/app/routers/bot.py`, importar `reset_round` de `app.services.roll_service` y, justo antes del comentario `# Set roll end time and change status` (`bot.py:1392`), añadir la misma línea:

```python
    await reset_round(db, order)
```

- [ ] **Step 9: verlas pasar.**

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test tests/test_assignment_sync.py tests/test_assignment.py tests/test_roll_web.py tests/test_group_workflow.py -q
```

Esperado: todo pasa, con `9 passed` del archivo nuevo. Después la batería completa, `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test -q`: 0 fallos, y el total es el de la Task 7 más 9.

- [ ] **Step 10: pruebas del bot que fallan.** Añadir a la clase `FakeAPI` de `bot/tests/fakes.py`:

```python
    async def accept_assignment(self, order_number: str, discord_id: str):
        self.calls.append(("accept_assignment", (order_number, discord_id), {}))
        response = self.responses.get("accept_assignment")
        return response(order_number, discord_id) if callable(response) else response

    async def decline_assignment(self, order_number: str, discord_id: str):
        self.calls.append(("decline_assignment", (order_number, discord_id), {}))
        response = self.responses.get("decline_assignment")
        return response(order_number, discord_id) if callable(response) else response
```

Crear `bot/tests/test_assignment_decision.py`:

```python
"""The roll winner accepts or declines from the DM, and Discord shows a decline or an expiry."""
import asyncio

import pytest

import cogs.tickets as tickets
from cogs.tickets import AssignmentDecisionView, build_pending_dm_embed, order_number_from_dm
from shared_api import SharedAPIClient
from tests.fakes import FakeMember, FakeMessage

pytestmark = pytest.mark.asyncio


class FakeResponse:
    def __init__(self):
        self.deferred = False

    async def defer(self, **kwargs):
        self.deferred = True


class FakeFollowup:
    def __init__(self):
        self.sent = []

    async def send(self, content=None, **kwargs):
        self.sent.append({"content": content, **kwargs})


class FakeInteraction:
    def __init__(self, user, message):
        self.user = user
        self.message = message
        self.response = FakeResponse()
        self.followup = FakeFollowup()


def _dm(make_order):
    order = make_order(order_number="WOW-0042")
    return order, FakeMessage(embed=build_pending_dm_embed(order))


async def test_dm_footer_names_the_order(make_order):
    _, message = _dm(make_order)

    assert order_number_from_dm(message) == "WOW-0042"
    assert order_number_from_dm(FakeMessage()) is None


async def test_view_survives_a_restart(fake_api):
    view = AssignmentDecisionView(fake_api)

    assert view.is_persistent()
    assert {child.custom_id for child in view.children} == {"assignment:accept", "assignment:decline"}


@pytest.mark.parametrize(
    "decision, method, said",
    [
        ("accept", "accept_assignment", "✅ You accepted order **WOW-0042**. Your ticket is being created."),
        ("decline", "decline_assignment", "↩️ You declined order **WOW-0042**. It goes back to the queue."),
    ],
)
async def test_button_sends_the_decision_and_removes_the_buttons(decision, method, said, fake_api, make_order):
    _, message = _dm(make_order)
    fake_api.responses[method] = {"success": True, "order_number": "WOW-0042", "status": "x"}
    interaction = FakeInteraction(FakeMember(42), message)

    await AssignmentDecisionView(fake_api).decide(interaction, decision)

    assert interaction.response.deferred
    assert fake_api.called(method) == [(("WOW-0042", "42"), {})]
    assert message.edits[-1]["view"] is None
    assert message.edits[-1]["content"] == said


async def test_api_error_is_shown_and_buttons_stay(fake_api, make_order):
    _, message = _dm(make_order)
    fake_api.responses["accept_assignment"] = {"error": "Assignment has expired"}
    interaction = FakeInteraction(FakeMember(42), message)

    await AssignmentDecisionView(fake_api).decide(interaction, "accept")

    assert interaction.followup.sent[-1]["content"] == "Assignment has expired"
    assert message.edits == []


async def test_unreachable_api_is_reported(fake_api, make_order):
    _, message = _dm(make_order)
    interaction = FakeInteraction(FakeMember(42), message)

    await AssignmentDecisionView(fake_api).decide(interaction, "decline")

    assert interaction.followup.sent[-1]["content"] == (
        "Could not reach the server. Try again or use the website."
    )
    assert message.edits == []


async def test_winner_dm_carries_the_buttons(booster_cog, make_order):
    order = make_order(order_number="WOW-0042")
    member = FakeMember(42)

    assert await booster_cog.send_pending_acceptance_dm(member, order) is True

    assert isinstance(member.dms[-1]["view"], AssignmentDecisionView)
    assert member.dms[-1]["embed"].footer.text == "Order WOW-0042"


@pytest.mark.parametrize(
    "action, text",
    [
        ("declined", "**Ana** declined the order."),
        ("expired", "**Ana** did not accept in time."),
    ],
)
async def test_decline_and_expiry_put_the_order_back(
    action, text, booster_cog, fake_guild, make_order, make_roll_view, monkeypatch,
):
    monkeypatch.setattr(tickets, "RELEASED_NOTICE_SECONDS", 0)
    monkeypatch.setattr(fake_guild, "get_member", lambda _id: FakeMember(42, name="Ana"))
    view = make_roll_view(make_order(order_number="WOW-0042"))
    booster_cog.posted_orders.add("WOW-0042")
    booster_cog.accepted_orders.add("WOW-0042")

    await booster_cog.on_assignment_update("WOW-0042", action, "42")

    embed = view.message.edits[-1]["embed"]
    assert embed.title == "↩️ Back in the Queue: WOW-0042"
    assert embed.description == text
    assert embed.footer.text == "The order will be posted again for a new roll."
    assert view.message.edits[-1]["view"] is None
    assert "WOW-0042" not in booster_cog.posted_orders
    assert "WOW-0042" not in booster_cog.accepted_orders
    await asyncio.sleep(0.05)
    assert view.message.deleted


async def test_decision_view_is_registered_on_load(booster_cog, fake_bot):
    await booster_cog.cog_load()

    assert any(isinstance(view, AssignmentDecisionView) for view in fake_bot.views)


class _Reply:
    def __init__(self, status, payload):
        self.status = status
        self._payload = payload

    async def json(self):
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Session:
    def __init__(self, reply):
        self.reply = reply
        self.posts = []

    def post(self, url, json=None):
        self.posts.append((url, json))
        return self.reply


async def test_client_posts_the_decision_and_surfaces_the_reason():
    api = object.__new__(SharedAPIClient)
    api._session = _Session(_Reply(200, {"success": True}))
    assert await api.accept_assignment("WOW-0042", "42") == {"success": True}
    assert api._session.posts == [("/bot/orders/WOW-0042/assignment/accept", {"discord_id": "42"})]

    api._session = _Session(_Reply(403, {"detail": "You are not the assigned booster"}))
    assert await api.decline_assignment("WOW-0042", "7") == {"error": "You are not the assigned booster"}
    assert api._session.posts == [("/bot/orders/WOW-0042/assignment/decline", {"discord_id": "7"})]

    api._session = _Session(_Reply(500, {}))
    assert await api.accept_assignment("WOW-0042", "42") is None
```

- [ ] **Step 11: verlas fallar.** `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot tests/test_assignment_decision.py -q`. Esperado: error de colección, `ImportError: cannot import name 'AssignmentDecisionView' from 'cogs.tickets'`.

- [ ] **Step 12: el cliente del bot.** En `bot/shared_api.py`, tras `end_roll` (`shared_api.py:355-370`), añadir a `SharedAPIClient`:

```python
    async def _assignment_decision(
        self, order_number: str, discord_id: str, decision: str
    ) -> dict | None:
        """POST /bot/orders/{order_number}/assignment/{accept|decline}"""
        try:
            async with self._session.post(
                f"/bot/orders/{order_number}/assignment/{decision}",
                json={"discord_id": discord_id},
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                if resp.status in (400, 403, 404):
                    data = await resp.json()
                    return {"error": data.get("detail", "Request failed")}
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error (assignment %s): %s", decision, e)
            return None
        except Exception as e:
            logger.error("API connection error (assignment %s): %s", decision, e)
            return None

    async def accept_assignment(self, order_number: str, discord_id: str) -> dict | None:
        """The roll winner accepts from Discord."""
        return await self._assignment_decision(order_number, discord_id, "accept")

    async def decline_assignment(self, order_number: str, discord_id: str) -> dict | None:
        """The roll winner declines from Discord."""
        return await self._assignment_decision(order_number, discord_id, "decline")
```

- [ ] **Step 13: el embed de «vuelve a la cola».** En `bot/roll_embed.py` añadir:

```python
def build_released_embed(order_number: str, username: str, action: str) -> discord.Embed:
    """The winner declined or let the 30 minutes pass: the order is free again."""
    outcome = "declined the order." if action == "declined" else "did not accept in time."
    embed = discord.Embed(
        title=f"↩️ Back in the Queue: {order_number}",
        description=f"**{username}** {outcome}",
        color=discord.Color.orange(),
    )
    embed.set_footer(text="The order will be posted again for a new roll.")
    return embed
```

- [ ] **Step 14: la vista y el cog.** En `bot/cogs/tickets.py`:

Añadir `from roll_embed import build_released_embed` a los imports (si la Task 6 ya importa de `roll_embed`, sumar el nombre a esa línea). Justo encima de `class BoosterCog` añadir:

```python
RELEASED_NOTICE_SECONDS = 20


def order_number_from_dm(message) -> str | None:
    """The winner DM names its order in the footer: 'Order WOW-0001'."""
    for embed in getattr(message, "embeds", None) or []:
        text = embed.footer.text if embed.footer else None
        if text and text.startswith("Order "):
            return validate_order_number(text[len("Order "):])
    return None


class AssignmentDecisionView(discord.ui.View):
    """Accept / Decline buttons on the roll winner's DM.

    Persistent: fixed custom ids and no state of its own, so a click works after
    a restart. The order comes from the message and the rule from the backend.
    """

    def __init__(self, api):
        super().__init__(timeout=None)
        self.api = api

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success, custom_id="assignment:accept")
    async def accept_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.decide(interaction, "accept")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger, custom_id="assignment:decline")
    async def decline_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.decide(interaction, "decline")

    async def decide(self, interaction: discord.Interaction, decision: str) -> None:
        await interaction.response.defer()
        order_number = order_number_from_dm(interaction.message)
        if not order_number:
            await interaction.followup.send("This message is no longer linked to an order.", ephemeral=True)
            return

        send = self.api.accept_assignment if decision == "accept" else self.api.decline_assignment
        result = await send(order_number, str(interaction.user.id))
        if not result:
            await interaction.followup.send(
                "Could not reach the server. Try again or use the website.", ephemeral=True
            )
            return
        if "error" in result:
            await interaction.followup.send(result["error"], ephemeral=True)
            return

        said = (
            f"✅ You accepted order **{order_number}**. Your ticket is being created."
            if decision == "accept"
            else f"↩️ You declined order **{order_number}**. It goes back to the queue."
        )
        await interaction.message.edit(content=said, view=None)
```

En `BoosterCog`, sustituir el método completo `send_pending_acceptance_dm` de la Task 5 por:

```python
    async def send_pending_acceptance_dm(self, member, order: dict) -> bool:
        """DM the solo winner with Accept / Decline; the website link stays in the embed."""
        try:
            await member.send(
                embed=build_pending_dm_embed(order),
                view=AssignmentDecisionView(self.api),
            )
            return True
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", member.id)
            return False
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)
            return False
```

Añadir a `BoosterCog` estos dos métodos:

```python
    async def release_assignment(self, order_number: str, action: str, booster_discord_id: str | None) -> None:
        """Declined or expired: say so on the roll message and let the order be posted again."""
        self.accepted_orders.discard(order_number)

        username = "The winner"
        guild = self.bot.get_guild(Config.GUILD_ID)
        if guild and booster_discord_id and str(booster_discord_id).isdigit():
            member = guild.get_member(int(booster_discord_id))
            if member:
                username = member.display_name

        message = await self.find_roll_message(order_number)
        if message:
            try:
                await message.edit(embed=build_released_embed(order_number, username, action), view=None)
                asyncio.create_task(self._delete_after(message, RELEASED_NOTICE_SECONDS))
            except discord.HTTPException as e:
                logger.warning("[OrderRoll] Could not update the roll message for %s: %s", order_number, e)

        # check_orders_task posts every confirmed order without booster that is not in this set.
        self.posted_orders.discard(order_number)

    async def _delete_after(self, message, delay: float) -> None:
        await asyncio.sleep(delay)
        try:
            await message.delete()
        except (discord.NotFound, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Error deleting roll message: %s", e)
```

En `on_assignment_update` (Task 5), añadir esta rama como primeras líneas del cuerpo, antes de la rama `accepted`, que no cambia:

```python
        if action in ("declined", "expired"):
            await self.release_assignment(order_number, action, booster_discord_id)
            return
```

Registrar la vista. Si `BoosterCog` no tiene `cog_load`, añadirlo; si ya lo tiene, sumar la línea al final:

```python
    async def cog_load(self):
        """Winner DMs sent before a restart keep working."""
        self.bot.add_view(AssignmentDecisionView(self.api))
```

Por último, en `bot/webhook_handlers.py` la constante de la Task 5 pasa de `ASSIGNMENT_ACTIONS = ("accepted",)` a `ASSIGNMENT_ACTIONS = ("accepted", "declined", "expired")`.

- [ ] **Step 15: verlas pasar.** `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot tests/test_assignment_decision.py -q`: `11 passed`. Después `wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot -q`: 0 fallos. Si la prueba de la Task 5 sobre `send_pending_acceptance_dm` comparaba los argumentos exactos de `send`, se actualiza para aceptar el `view` nuevo.

- [ ] **Step 16: commit y push.**

```
git add backend/app/services/assignment_service.py backend/app/services/roll_service.py backend/app/routers/orders/booster.py backend/app/routers/orders/rolls.py backend/app/routers/bot.py backend/app/main.py backend/tests/test_assignment_sync.py bot/shared_api.py bot/roll_embed.py bot/cogs/tickets.py bot/webhook_handlers.py bot/tests/fakes.py bot/tests/test_assignment_decision.py
git commit -m "feat: accept or decline a roll-won order from Discord with the web's rules" -m "The winner of a solo roll could only accept on the website, and a decline or an expiry never reached Discord. Accept, decline and expiry now live in one service used by the web endpoints, new bot endpoints and the expiry task; the winner's DM carries Accept and Decline buttons; a released order shows as back in the queue and is posted for a new round that starts without the old rolls. The bot's team-invitation expiry no longer touches solo assignments, which left orders confirmed with a declined booster and out of every queue." -m "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>"
git push origin codex/entorno-local-aislado
```

### Task 9: Verificación

**Files:**
- Modify: `docs/superpowers/plans/2026-12-26-sincronizacion-3a-roll.md` (sección «Resultado de la verificación», al final)

- [ ] **Step 1:** Batería completa de backend, desde la raíz en PowerShell:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test -q
```

Resultado esperado: ningún fallo. El total es 890 más las pruebas nuevas de las tareas 1 a 8. Anotar la cifra.

- [ ] **Step 2:** Batería completa del bot:

```
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh test-bot -q
```

Resultado esperado: ningún fallo. Anotar la cifra.

- [ ] **Step 3:** Web, desde `frontend/` en Git Bash. El plan no cambia código de la web, así que las cifras son las de hoy:

```bash
npx tsc --noEmit -p .
npx playwright test --config playwright.mock.config.ts --workers=7 --reporter=line
```

Resultado esperado: 0 errores de tipos y `236 passed` (más las pruebas que hayan añadido las tareas 1 y 2).

- [ ] **Step 4:** Comprobar que no queda una segunda copia de las reglas ni un temporizador en el bot. Desde la raíz en Git Bash:

```bash
grep -rn "random.randint" backend/app/routers
grep -rn "arm_timer\|finish_roll\|roll_task\|sync_roll\|roll-winner\|handle_roll_winner" bot/cogs bot/webhook_handlers.py bot/webhook_server.py
grep -rn "notify_bot_roll_winner\|notify_web_pending_acceptance" backend/app
grep -n "\"status\": \"in_progress\"" bot/cogs/tickets.py
```

Resultado esperado: las tres primeras no devuelven nada (hoy la primera devuelve `rolls.py:144` y `bot.py:1476`). La cuarta devuelve una sola línea, la de los pedidos preasignados sin invitación pendiente (hoy `tickets.py:944`). Las pruebas del bot nombran esos métodos retirados a propósito, por eso la búsqueda no incluye `bot/tests`.

- [ ] **Step 5:** Comprobar el CI del último commit subido. El repo es público, así que basta con:

```bash
curl -s "https://api.github.com/repos/MaleSyrupOG/InfinityBoostAPP/actions/runs?branch=codex/entorno-local-aislado&per_page=1" | grep -E '"(status|conclusion|head_sha)"'
```

Resultado esperado: `"status": "completed"` y `"conclusion": "success"` para el SHA del commit de la tarea 8, con el trabajo nuevo de pruebas del bot incluido. Si falla, leer el registro con `gh run view --log-failed` y corregir antes de seguir.

- [ ] **Step 6:** Aplicar el código a la demo local sin tocar sus datos, desde la raíz en PowerShell:

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec /bin/sh local/engine.sh up
```

Resultado esperado: los contenedores arrancan con el código nuevo, sin migraciones pendientes (la cabeza sigue siendo `051_backfill_total_completed`) y con los mismos pedidos y usuarios que antes. No se ejecuta `local/manage.py check` ni se define `IB_DISPOSABLE_DEMO`.

- [x] **Step 7:** Sustituido por `frontend/local-tests/roll-sync.spec.ts`, que recorre lo esencial de los puntos 1 a 5 con dos boosters: la ronda la abre el bot local, y quien ve la tirada sin recargar es el otro booster, no el administrador. No comprueba la cuenta atrás que se ve en la página (punto 2), los 30 minutos para aceptar (punto 3) ni la página `/booster/queue` (punto 4), porque el bot vuelve a abrir la ronda en unos segundos. El punto 6 lo cubren las pruebas de backend. Texto original: recorrido manual, mitad web. Añade un pedido de prueba a la demo, así que se hace con el visto bueno del usuario. Con dos sesiones de navegador abiertas en la demo (un administrador con `MANAGE_ORDERS` y un booster):

  1. Administrador: crear y confirmar el pago de un pedido individual, y abrir el roll desde Active Orders.
  2. Booster: en la página de rolls, tirar. Comprobar que la cuenta atrás pasa a unos 10 segundos y que la sesión del administrador ve la tirada sin recargar (mensaje `rolling_update`).
  3. No pulsar nada más. En menos de 15 segundos el roll se cierra solo: el pedido sale de la lista de rolls en las dos sesiones y aparece en `/booster/assigned` del booster como pendiente de aceptar, con 30 minutos de plazo.
  4. Booster: rechazar. El pedido vuelve a la cola (`/booster/queue`) y deja de estar asignado.
  5. Administrador: abrir otro roll para el mismo pedido. El booster puede volver a tirar (las tiradas de la ronda anterior ya no cuentan), gana, y esta vez acepta: el pedido pasa a «In Progress» con el paso «Waiting».
  6. En la base de la demo, comprobar el rastro con una consulta de solo lectura (sustituir el número de pedido):

```powershell
wsl.exe --distribution InfinityBoost-Local --user root --exec docker exec infinityboost-local-db-1 psql -U ib_owner -d ib_local -c "select ob.status, ob.invitation_expires_at, o.status, o.roll_ends_at from order_boosters ob join orders o on o.id = ob.order_id where o.order_number = 'WOW-XXXX';"
```

  Resultado esperado: una sola fila, `ACTIVE`, pedido `IN_PROGRESS`, `roll_ends_at` vacío. El servicio `db`, el usuario `ib_owner` y la base `ib_local` salen de `local/compose.yaml:17-26`; el nombre del contenedor es el que Compose da al proyecto `infinityboost-local` (`local/manage.py:22`). La consulta es de solo lectura y no necesita ningún archivo `.env`.

- [ ] **Step 8:** **No verificado con el Discord real.** `local/bot_check.py` recorre lo esencial de los puntos 1 a 4 con objetos de Discord simulados y la API real, y acepta desde el mensaje directo. Del punto 1 queda fuera que el bot publique el pedido por sí mismo: la ronda la abre `local/offline_bot.py`, y el mensaje sale cuando la prueba entrega la ronda. Rechazar desde Discord, aceptar en la web, caducar y reiniciar el bot (puntos 5 a 8) solo tienen pruebas de cada lado por separado. Texto original: recorrido manual, mitad Discord. Lo ejecuta el usuario, o el agente solo si el usuario lo pide de forma expresa, porque conecta el bot real: el agente no lanza `Probar-InfinityBOT.cmd`. Con el bot conectado a la demo:

  1. Confirmar el pago de un pedido individual. El bot lo publica en el canal de pedidos con el botón «🎲 Roll for Order».
  2. Tirar desde la web con un booster. El embed de Discord muestra la tirada en «🎲 Current Rolls» y la cuenta atrás en el campo «Roll timer», sin que nadie pulse nada en Discord.
  3. Tirar desde Discord con otro booster. La web muestra las dos tiradas.
  4. Esperar. El embed pasa a «🎲 Roll Won: WOW-XXXX … Pending acceptance.», el botón queda desactivado, no se crea canal de ticket y el ganador recibe un mensaje directo con los botones «Accept» y «Decline» y el enlace a `/booster/assigned`.
  5. Ganador: pulsar «Decline» en el mensaje directo. El embed pasa a «↩️ Back in the Queue», la web muestra el pedido otra vez en la cola y, en el siguiente ciclo del bot (15 s), el pedido se publica de nuevo para tirar.
  6. Repetir la tirada y, esta vez, aceptar desde la web. En Discord se crea el canal `order-wow-xxxx` con el booster y el cliente, el embed pasa a «🎉 Order Assigned» y el cliente recibe «Booster Assigned!».
  7. Repetir una tercera vez sin aceptar ni rechazar y esperar 30 minutos (o adelantar `invitation_expires_at` en la base de la demo con el visto bueno del usuario). El embed pasa a «↩️ Back in the Queue … did not accept in time.» y el pedido se publica de nuevo.
  8. Reiniciar el bot con un roll abierto y una tirada hecha. Al volver, el embed se reengancha con sus tiradas y el roll se cierra igualmente a su hora, porque lo cierra el backend.

- [ ] **Step 9:** Escribir «Resultado de la verificación» al final de este documento con las cifras de los pasos 1 a 3, el estado del CI, lo observado en los pasos 7 y 8 y cualquier cambio respecto al plan. Commit `docs: record the roll synchronisation verification` con las dos líneas finales obligatorias y `git push origin codex/entorno-local-aislado`.

## Fuera de alcance

- El pulido de la interfaz web para la cuenta atrás y el estado «pendiente de aceptar». La web ya recibe los datos y se refresca con `rolling_update`.
- El plazo de pago (decisión D3, hallazgo S12).
- `/admin assign` de Discord y la asignación desde la web (S2, S3, S18, R1). Un pedido con booster y sin invitación pendiente se sigue tratando como hoy.
- Precios, comisiones y cualquier regla de dinero (plan 2C, R2, R5, R6).
- Permisos de administración en Discord (R10).
- Las invitaciones de equipo y su caducidad, salvo la protección mínima que la tarea 8 necesita para que la caducidad del bot no toque invitaciones de pedidos individuales (S6).
- El resto de la auditoría: S4 más allá del mínimo descrito en «Dudas y supuestos», S5 en lo que no sea el roll, S7 a S12, S19 a S29, todo el bloque de vocabulario (V1 a V30), R3 a R18 y W1 a W3.


## Dudas y supuestos

**Estado de la revisión (2026-12-26).** El plan lo redactó un agente leyendo el código y parte de las tareas se escribieron en paralelo. Comprobado de forma mecánica: toda función de `roll_service`, `assignment_service`, `roll_embed` y del cliente del bot que el plan usa está definida en el plan o existe en el repo. No está leído línea a línea: al ejecutar cada tarea, su bloque de código se contrasta con el archivo real antes de aplicarlo, y manda lo que digan las pruebas.

**Respondido por el dueño (ver «Correcciones tras la revisión»).** Las decisiones 1, 2, 3, 5, 6 y 8 de la lista siguiente cambian comportamientos que D1 y D2 no nombran, y el recorrido manual de la tarea 9 añade un pedido de prueba a la demo. Se le enseñan antes de empezar.

Nada de este plan se ha ejecutado: las tareas se escribieron leyendo el código. Los recuentos esperados («7 failed, 5 passed» y similares) salen de esa lectura y la primera ejecución de cada paso es la que los confirma. Las tareas 3, 5, 6, 7 y 8 se redactaron en paralelo contra un mismo contrato de nombres; si una prueba del bot no encaja con el arnés de la tarea 3 (por ejemplo, qué guarda `FakeMember.dms`), se corrige la prueba y no el código de producción.

### Decisiones que D1 y D2 no cubren

En todas se eligió la opción que cambia menos. Cada una puede revertirse sin tocar el resto.

1. **Lo mínimo de S4 entra en el plan.** Comprobado: las rutas que abren un roll no borran las tiradas anteriores (`backend/app/routers/orders/rolls.py:65-73`, `backend/app/routers/bot.py:1392-1394`) y existe la restricción `uq_order_booster` (`backend/app/models/order.py:340`). Con D1, rechazar o dejar caducar pasa a ser normal en Discord. Sin tocar nada, la segunda ronda rechazaría a quien ya tiró, y la tirada más alta antigua, la de quien rechazó, volvería a ganar y chocaría con la restricción cada vez que la tarea de fondo intentase cerrar. Por eso la tarea 5 reutiliza la plaza anterior del ganador y la tarea 8 borra las tiradas viejas al abrir una ronda (`reset_round`). La alternativa es dejarlo para el plan 3B y aceptar que un pedido rechazado no pueda volver a sortearse bien.
2. **La protección de S6 entra en el plan.** Comprobado: `GET /bot/assembly/expired` lista también invitaciones de pedidos individuales (`bot.py:2403-2434`), `POST /bot/assembly/expire/{id}` marca la plaza `DECLINED` sin soltar el pedido (`bot.py:2437-2494`), y el bot lo recorre cada 30 s (`bot/cogs/recruitment.py:709-723`) frente a los 60 s del backend (`backend/app/main.py:643`). Desde la tarea 5 todo ganador de Discord queda invitado, así que la tarea 5 saca los pedidos individuales de esa lista y la tarea 8 hace que la ruta de caducidad use la regla compartida. Las invitaciones de equipo no cambian.
3. **Un roll sin tiradas ahora se cierra al vencer.** Comprobado: el bot abre los rolls con 60 minutos (`bot/cogs/tickets.py:1385-1387`) y la web con los minutos que elija el administrador (`rolls.py:73`). Hoy, pasado ese plazo sin tiradas, un roll individual se queda en `ROLLING` y nadie puede tirar («Roll period has ended», `rolls.py:132-133`); en los de equipo el bot ya lo cerraba y lo volvía a publicar (`tickets.py:1369-1373`). Desde la tarea 4 pasa lo mismo con los individuales: vuelve a `CONFIRMED` y el bot lo publica otra vez, con una mención nueva al rol de boosters cada hora mientras nadie tire. Si esa mención horaria molesta, hay que decidir otra regla.
4. **Qué es «pendiente de aceptar».** Solo un pedido individual `CONFIRMED` cuyo booster tiene la plaza `INVITED`. El encargo pedía que `check_orders_task` dejase de pasar a `in_progress` los pedidos confirmados con booster, pero esa misma rama (`tickets.py:895-947`) es la única que arranca los pedidos preasignados con `/admin assign` antes del pago (`bot/cogs/admin.py:213-216`, `bot.py:588`, sin fila `OrderBooster`) y los reasignados en la web (plaza `ACTIVE` en pedido `CONFIRMED`, `backend/app/routers/orders/booster.py:610-614`). Esos dos casos se quedan como hoy porque son S3 y S18, fuera de alcance.
5. **El backend cierra también los rolls de equipo.** El temporizador del bot cerraba los dos tipos (`tickets.py:659-674`). Al retirarlo, la apertura del ticket del líder y el embed del grupo pasan a hacerse cuando llega el estado cerrado por webhook. El administrador puede seguir cerrando a mano en la web antes del plazo. La ruta `/bot/orders/{n}/end-roll` se conserva, pero el bot ya no la llama.
6. **El mensaje del roll ya no se borra a los 20 s si hay un ganador pendiente.** Se queda como anuncio hasta que acepte (pasa a «Order Assigned» y se borra a los 20 s) o hasta que rechace o caduque (pasa a «Back in the Queue» y se borra a los 20 s; el pedido se publica de nuevo en el siguiente ciclo de 15 s).
7. **Las rutas nuevas del bot para aceptar y rechazar** devuelven además 403 «Booster or admin access required» a quien no sea booster ni administrador, igual que hace la web con `get_booster_or_admin` (`backend/app/services/auth.py:222-225`).
8. **La demo local no cambia de configuración.** `local/compose.yaml:13` fija `GROUP_ROLL_SECONDS: "600"` y no hay `SOLO_ROLL_SECONDS`, así que en la demo un roll individual se cerrará 10 s después de la primera tirada. Si se quiere más margen para enseñarla cambiando de perfil, basta con añadir esa variable; el plan no lo hace.
9. **La cuenta atrás del embed va en un campo «Roll timer», no en el pie.** Supuesto sin comprobar en la documentación de Discord: los pies de embed no convierten las marcas `<t:…:R>` en tiempo relativo.
10. **Se conserva V16** («Your Earnings» antes de la primera tirada y «Total» después, `tickets.py:638,1403`): es vocabulario, plan 3E.
11. **Infraestructura de pruebas del bot.** La tarea 3 añade la acción `test-bot` a `local/manage.py` y un servicio a `local/checks.yaml`, y mete `pytest` en la imagen del bot, como ya ocurre en el backend (`backend/requirements.in:26-27`). `test` y `test-bot` no pueden ejecutarse a la vez: las dos terminan con `compose down` sobre el mismo proyecto desechable.

### Límites conocidos

- `with_for_update(skip_locked=True)` no lo ejercita ninguna prueba automática: todas comparten una sesión con SAVEPOINT (`backend/tests/conftest.py:316-345`). Se comprueba en el recorrido manual de la tarea 9.
- `solo_roll_seconds` no admite menos de 10, igual que `group_roll_seconds`. Las pruebas del cierre automático adelantan `roll_ends_at` en vez de esperar.
- Tras la tarea 7 el bot no pinta su propia tirada: espera el webhook. Si ese aviso se pierde, el embed se actualiza con el siguiente estado que llegue. En las pruebas de backend `BOT_WEBHOOK_URL` está vacío (`local/checks.yaml:41`), por eso los avisos se interceptan con `monkeypatch`.
- Si el ganador tiene cerrados los mensajes directos no recibe los botones. Puede aceptar en `/booster/assigned` y el canal anuncia igualmente que hay un ganador pendiente. La mención que recibe en el canal se queda hasta que vence su plazo, aunque responda antes.
- Tras una respuesta, el mensaje directo pierde los botones y dice qué pasó, pero conserva debajo el texto original («Accept it before…»).
- Si el bot está caído cuando el ganador acepta y arranca después de los tres intentos del backend, nadie abre el ticket: el proceso nuevo no vio ese pedido pendiente, y solo cierra su mensaje del canal. Se arregla a mano: un administrador repite `/admin assign` con el mismo booster, que crea el ticket.
- Supuestos del recorrido manual: el contenedor de la base se llama `infinityboost-local-db-1` (nombre que Compose da al servicio `db` del proyecto `infinityboost-local`, `local/manage.py:22`, `local/compose.yaml:17-26`) y `psql` entra sin contraseña desde dentro del contenedor.
- La prueba de navegador con API real `frontend/local-tests/team.spec.ts:56-70` cierra un roll de equipo a mano con «End Roll» dentro de los 600 s de la demo. Por lectura sigue siendo válida; la ejecuta el CI.

### Lo que el encargo daba por cierto y el código matiza

- El temporizador del bot no es solo del roll individual: `arm_timer` y `finish_roll` cierran también los de equipo al llegar `roll_ends_at` (`tickets.py:659-674`). Por eso la tarea 6 mueve los dos cierres al backend.
- El roll individual sí tiene `roll_ends_at` desde que se abre (60 minutos, `tickets.py:1385-1387`, `rolls.py:73`); lo que no tenía era el plazo corto tras la primera tirada. De ahí sale la decisión 3.
- `check_orders_task` no se puede dejar sin el paso a `in_progress` sin más: ver la decisión 4.
- `local/engine.sh` solo reenvía a `local/manage.py` (`engine.sh:21`), que acepta `up`, `status`, `logs`, `check`, `test`, `down` y `config` (`manage.py:68`). No había forma de lanzar pruebas del bot; la crea la tarea 3.
- El plan 2A que sirve de modelo describe los pasos sin código y trabajaba sin push. Este usa sus mismos apartados, pero con el código completo y con push tras cada tarea, como pide el encargo.
- El resto de lo que el encargo daba como comprobado coincide con el código: los dos cierres distintos (`rolls.py:319-337`, `bot.py:1609-1626`), el aviso solo para equipos (`rolls.py:168-169`), el ticket inmediato en `handle_roll_winner` (`bot/webhook_handlers.py:2069-2107`) y la duplicación entre `rolls.py` y `bot.py`.

