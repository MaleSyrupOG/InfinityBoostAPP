# Coherencia entre el bot de Discord y la web

**Fecha:** 26 de diciembre de 2026
**Estado:** hallazgos de una lectura estática, pendientes de que el usuario los revise. Ningún comportamiento se cambia hasta entonces. Cada corrección se reproducirá con una prueba antes de aplicarse
**Rama:** `codex/entorno-local-aislado`

Amplía la [coherencia funcional](2026-12-25-coherencia-funcional-design.md). El usuario pidió el 26 de diciembre que el bot forme parte de la coherencia de la app y que web y bot estén sincronizados a nivel de estado: lo que se hace en un lado (un roll desde el embed del canal del pedido, aceptar, cambiar de paso, completar, cancelar, pagar) debe verse en el otro, con el mismo estado y las mismas reglas.

✓ indica que el hallazgo se confirmó en el código una segunda vez. El resto procede del informe de la revisión y se comprobará al escribir su prueba.

## Principios

1. La base de datos es la única fuente de verdad. Ni el bot ni la web guardan estado propio que pueda desviarse.
2. Una acción sigue las mismas reglas y deja los mismos registros se haga desde Discord o desde la web.
3. Todo cambio de estado avisa a los dos lados: mensaje o edición en Discord y actualización en vivo en la web.
4. Un mismo concepto tiene un solo nombre, formato y color en los dos lados. La referencia es la web ya unificada (`status.ts`, `format.ts`, `boostSteps.ts`).

## A. Sincronización de estado

### A1. Reglas distintas según el lado

| N.º | Problema | Dónde |
|---|---|---|
| S1 ✓ | Cerrar un roll desde la web deja al ganador `INVITED` y el pedido `CONFIRMED` (debe aceptar en 30 min). Cerrarlo desde Discord lo deja `ACTIVE` y el pedido `IN_PROGRESS`, sin paso inicial. Tras un cierre web, Discord abre el ticket y dice «You won the roll!» aunque nadie ha aceptado | `orders/rolls.py:319-337`, `routers/bot.py:1609-1626`, `bot/webhook_handlers.py:2074-2107` |
| S2 | Asignar un booster con un roll abierto no cierra el roll. Al terminar, el ganador sustituye al asignado y quedan dos filas pagables en un pedido de una plaza | `admin/orders.py:243-272`, `bot/cogs/admin.py:215`, `rolls.py:293`, `bot.py:1604`, `_settlement.py:27-59` |
| S3 | `/admin assign` de Discord solo fija `order.booster_id`: no crea la fila `OrderBooster`. Ese booster no aparece en Booster Pays ni en sus ganancias | `bot.py:588` frente a `admin/orders.py:243-251` |
| S4 | Los rolls antiguos no se borran. Un segundo roll del mismo pedido rechaza a quienes ya tiraron y el ganador anterior choca con `uq_order_booster` | `rolls.py:40-102,136-138`, `bot.py:1362-1416,1461-1468` |
| S6 | Dos tareas caducan la misma invitación de forma distinta (backend cada 60 s, bot cada 30 s). Si gana el bot, el pedido queda `CONFIRMED` con booster rechazado y fuera de toda cola | `main.py:655-684`, `bot/cogs/recruitment.py:709-723`, `bot.py:2410-2477` |
| S12 | El plazo de pago solo existe en el bot: cancela pedidos pendientes aunque el cliente ya haya marcado el pago en la web | `bot/cogs/utilities.py:418-431` |
| S15 ✓ | Un roll de pedido individual hecho en la web no llega a Discord (`if order.required_boosters > 1`). El embed muestra «No one yet». La web cuenta 60 min y Discord cierra 10 s después del primer roll de Discord; ese temporizador vive en la memoria del bot | `rolls.py:168-169`, `bot/cogs/tickets.py:595-603,658` |
| S17 | Al reiniciar el bot se pierde el estado de los rolls individuales (`_active_roll_views`, `posted_orders`). Los botones viejos no responden y un pedido con ganador invitado pasa a `in_progress` saltándose la aceptación | `tickets.py:493-510,857-947` |

### A2. Cambios que no llegan al otro lado

| N.º | Problema | Dónde |
|---|---|---|
| S13 ✓ | `manager.broadcast()` no llega a nadie: solo recorre conexiones sin usuario y `main.py:1594` siempre pasa uno. Rolls, asignaciones, aceptaciones y pedidos nuevos no se ven en vivo; `RollingPage` lo disimula consultando cada 5-10 s | `websocket.py:56-61,94-102`; 12 llamadas en `rolls.py`, `bot.py`, `booster.py`, `admin/orders.py`, `main.py` |
| S14 | `send_personal` se llama con el UUID interno y las conexiones se guardan por ID de Discord. El aviso «acepta en 30 minutos» nunca aparece | `notification_service.py:111-125,201-215,281-295,443-458,525-539`, `rolls.py:376-387` |
| S5 | Rechazar en la web una asignación ganada por roll no avisa a Discord: el ticket sigue abierto con el ex-booster y el pedido no se vuelve a publicar hasta reiniciar el bot | `orders/booster.py:719-744`, `tickets.py:1008` |
| S10 ✓ | Confirmar o rechazar un pago desde la web llama a rutas que el bot no tiene (404). El cliente no recibe nada en Discord | `admin/_helpers.py:25,49`, `bot/webhook_server.py:93-122` |
| S11 | Sin destino: subida de rango de anunciante y cliente, hito de cliente y tarjeta regalo. Sin origen: `advertiser-payout` y `advertiser-payment-confirmed` | `orders/_helpers.py:90,151,244`, `notification_service.py:480`, `webhook_handlers.py:1895,1947` |
| S16 | Cerrar un roll desde la web no actualiza el embed de Discord: el botón sigue activo o sale «Roll Failed». El aviso «Booster Assigned!» al cliente solo existe por Discord | `rolls.py:258-286,390-396`, `webhook_handlers.py:2021-2125`, `tickets.py:677-688,805-819` |
| S18 | Asignar o reasignar desde la web no crea ticket en Discord ni cambia quién lo ve | `admin/orders.py:253-330,527-550` |
| S19 | Cambios de estado silenciosos en Discord y en la app: `PATCH /orders/{id}`, anulación de estado, quitar booster | `crud.py:711-720`, `admin/orders.py:834-838,1066-1070` |
| S23 | Las acciones de equipo hechas en la web no se anuncian en el canal; las de Discord sí | `bot/cogs/recruitment.py:168-253,575-588,1149-1229` |
| S7 | El mensaje de pago al booster sale antes de enviar el oro y no se actualiza al cancelar o renovar el código: el botón responde «Invalid request». Confirmar desde Discord no refresca la web | `booster_payments.py:361-362,423-545,1138-1205`, `webhook_handlers.py:1553-1576` |
| S29 | Un cambio de paso desde la web no escribe en el ticket; `/booster progress` no avisa a la web; el frontend espera `progress_update` y `order_completed`, que nadie emite | `tickets.py:1611-1624`, `bot.py:736`, `useWebSocket.ts:173,195` |

### A3. Mensajes erróneos, duplicados o que fallan

| N.º | Problema | Dónde |
|---|---|---|
| S9 | Las solicitudes de booster enviadas por la web no llegan al canal de revisión: el manejador importa `APIClient`, que no existe | `webhook_handlers.py:448-470` |
| S20 | `/admin complete` borra el ticket a los 60 s mientras el backend escribe «This ticket will remain open». Sin ticket no hay botón de confirmar pago | `bot/cogs/admin.py:591-650`, `webhook_handlers.py:156` |
| S21 | Avisos enviados antes del `commit`: si falla, el cliente ya recibió el mensaje | `completion.py:88`, `crud.py:610`, `admin/orders.py:527`, `operations.py:863` |
| S22 | Mensajes directos duplicados o triplicados al cancelar, asignar, confirmar y poner precio | `notification_service.py:167-174`, `tickets.py:1138`, `admin.py:264-275,363-373,538,743-758` |
| S24 | El aviso de captura nunca adjunta la imagen: se envía `image_url` y se lee `image_path` | `customer_experience.py:747`, `webhook_handlers.py:953,983` |
| S25 | `all_payouts_complete` se lee y nunca se envía | `webhook_handlers.py:1623`, `booster_payments.py:840-845` |
| S26 | El bot espera `order_confirmed` y recibe `confirmed`: todos los avisos de estado salen con el icono y color por defecto | `notification_service.py:172`, `webhook_handlers.py:335-356` |
| S27 | Los fallos de webhook no se registran (sin `raise_for_status`). Ejemplo: cliente fuera del servidor, 400, y el pedido web se queda sin ticket | emisores de `backend/app`, `webhook_handlers.py:219-221` |
| S8 | La resolución de disputa no muestra el importe en reembolsos completos | `operations.py:871`, `webhook_handlers.py:1428,1491` |
| S28 | Enlaces e instrucciones sin respaldo: `/orders` en avisos push, «Cancel and re-initiate» cuando ya no se puede cancelar | `notification_service.py:135,225,305`, `webhook_handlers.py:1876` |

## B. Vocabulario y presentación

| N.º | Problema | Dónde |
|---|---|---|
| V1 ✓ | `/profile` calcula rangos propios por oro gastado (hasta 15 %). La web usa pedidos completados (0/3/5/8/12 %) | `bot/cogs/orders.py:471-515`, `models/marketing.py:120-151` |
| V2 ✓ | Las instrucciones de pago piden captura en el canal; la web pide susurrar el código y marcar el pago. Una respuesta rápida envía `[Character Name]` literal | `orders.py:202-207`, `admin.py:720-725`, `tickets.py:332-334`, `OrderConfirmation.tsx:138-145` |
| V3 | Un pedido sin precio sale como «0g» o «To Be Discussed»; la web dice «TBD» | `orders.py:178,451,725,933` |
| V4 ✓ | Al cliente se le dice «Rolling» en vez de «Finding Booster», y el paso lleva el icono de otro paso | `orders.py:16-17,93-97,724` |
| V5 | El aviso de pago confirmado usa la etiqueta interna («Confirmed») | `bot/cogs/admin.py:372` |
| V6 ✓ | Colores de estado distintos: en Discord verde es `confirmed` y azul `in_progress`; `completed` sale dorado o verde según el camino; `rolling` no tiene color | `orders.py:709-713`, `webhook_handlers.py:337-339`, `admin.py:600-602` |
| V7 | El campo «Status» del aviso de seguimiento contiene la descripción del paso, con dos redacciones según el origen; `total_steps` por defecto 6 (son 7) | `webhook_handlers.py:1034-1065`, `bot.py:1039`, `customer_experience.py:134` |
| V8 | Precios compactos «150Kg», «1.5Mg», «1.2M»; la web muestra «150K gold» | `services.py:90-96,259`, `orders.py:1038`, `macro_export.py:28,91` |
| V9 | Tres nombres por categoría («Mythic+ Dungeons», «Mythic Plus», «M+»); faltan Achievements, Gold y Gift Cards | `services.py:26-30,198-202`, `orders.py:1043`, `macro_export.py:44-48` |
| V10 | Los formularios no preguntan la facción (siempre Horde) y `/book-order` convierte KR/TW en EU sin avisar | `orders.py:868-1297`, `advertiser.py:89-120` |
| V11 | Línea de equipo «2/5 boosters · Assembling» frente a las frases de la web | `orders.py:746-752`, `OrderLookup.tsx:349-356` |
| V12 | La bienvenida cita un botón «Create Order» que no existe | `utilities.py:138` |
| V13 | El código de pago al booster se llama «Verification Code», el nombre del código del cliente | `webhook_handlers.py:1553`, `payments.py:19` |
| V14 | «Payout» y «Payment» se alternan para el mismo hecho y reutilizan el título del pago del cliente | `webhook_handlers.py:1548-1684`, `payments.py:17-41`, `views.py:45-97` |
| V15 | Cinco nombres para lo que cobra el booster («Your Earnings», «Your share», «Estimated Payout», «Booster Earnings», «65% cut»); la web dice «Your Payout» | `tickets.py:784,960,1403,1525`, `recruitment.py:420`, `admin.py:824` |
| V16 ✓ | El embed del roll cambia «Your Earnings» por «Total» tras el primer roll | `tickets.py:638,1403` |
| V17 | Único mensaje con «8,125 gold» en vez de «8,125g» | `recruitment.py:421,427` |
| V18 | Roles «Mdps», «MDPS» y «Melee DPS» | `recruitment.py:121,621,829`, `tickets.py:482` |
| V19 | Team, group y party; Lead, Leader, lead booster y group leader | `recruitment.py:137-990`, `tickets.py:741-1409` |
| V20 | Colores de montaje distintos y «Invited (pending)» | `recruitment.py:603-629` |
| V21 ✓ | La guía de bienvenida depende de dónde se aprobó la solicitud, y la de anunciante cita `/advertiser earnings` (el comando es `/ad-earnings`) | `webhook_handlers.py:549-559,798`, `applications.py:299-316,799` |
| V22 | «Earnings» son dos comandos en Discord y la página «Payments» en la web; `/my-earnings` promete pagos confirmados y no los muestra | `orders.py:624-686`, `tickets.py:1743-1762` |
| V23 ✓ | «Total Gold Earned» en Discord es el bruto; «Platform Earnings» en la web es el neto. Se resuelve con la decisión 17 | `admin.py:426-444,895`, `order_service.py:105-139` |
| V24 ✓ | Los filtros y resúmenes de administración omiten `Rolling`: los grupos no suman el total | `admin.py:143-147,859-892`, `utilities.py:266-300,491-494` |
| V25 | Valores internos en pantalla: «Orders (in_progress)», «stuck in **in_progress**», «PENDING» | `admin.py:159,410`, `applications.py:447,501,927`, `webhook_handlers.py:2325-2329` |
| V26 | Siete juegos de iconos para los estados: ✅ es confirmado, completado o esperando cierre según el mensaje | `orders.py:16-17`, `admin.py:164-168,436-437,888-892`, `tickets.py:1513-1515`, `advertiser.py:263-268`, `webhook_handlers.py:348-352` |
| V27 | Fechas escritas a mano (`2026-12-26`), sin la hora local de quien las lee | `orders.py:668,759`, `applications.py:449,929`, `admin.py:408,882` |
| V28 | Dominio de producción y una segunda invitación de Discord escritos en el código | `webhook_handlers.py:1591,1800`, `utilities.py:527-546`, `services.py:236`, `macro_export.py:92` |
| V29 | «admin panel», «admin dashboard» y «Command Center»; «Payment Alt» y «payout character» | `admin.py:796`, `recruitment.py:840`, `webhook_handlers.py:1876,2402`, `characters.py:320,527` |
| V30 | «65%» fijo en etiquetas aunque la tarifa es configurable | `payout_export.py:206`, `utilities.py:523` |

Sin diferencias: idioma (todo en inglés), nombres e iconos de los siete pasos, «Pending Payment» y «Payment Confirmed», amarillo para pendiente y rojo para cancelado, formato `8,125g` en 83 lugares, nombre «Order Number», etiquetas de disputas, solicitudes y reembolsos.

Comprobado y coherente en sincronización: no se puede tirar dos veces por el mismo pedido usando los dos lados, el rango del roll (1-100) y el criterio de ganador coinciden, iniciar un roll en la web publica o edita el embed, los rolls de equipo se resincronizan cada 15 s, los cambios de paso usan la misma máquina de estados y el mismo aviso, y la confirmación de reembolso comparte función.

## C. Comandos y reglas

Pendiente del tercer informe (comandos del bot frente a las acciones equivalentes de la web y `docs/discord-bot-commands.md`). Se añadirá aquí.

## Hallazgos de la web vistos en el plan 2A

| N.º | Problema | Dónde |
|---|---|---|
| W1 | La tarjeta «Pending» de la barra de administración muestra la tendencia del total de pedidos con los colores invertidos, no la de pendientes | `AdminStatsBar.tsx` |
| W2 | Otras pestañas de administración con `useQuery` siguen sin estado de error propio (Orders, Users, Applications, Reviews, Services, Webhooks, Partners, Operations, Analytics) | `pages/admin/tabs/*.tsx` |
| W3 | «Recent completions» de Performance lista plazas `COMPLETED` sin mirar el estado del pedido; el total usa el contador | `orders/booster.py:296-306` |

## Orden propuesto

1. Plan 3A, que la web se entere: S13 y S14 (avisos en vivo que hoy no llegan) y S10, S11, S27 (rutas sin destino y fallos silenciosos). Son la base de todo lo demás.
2. Plan 3B, un solo roll: S1, S15, S16, S4, S2, S17. Decisión pendiente del usuario: qué flujo manda al cerrar un roll.
3. Plan 3C, asignación, aceptación y equipo: S3, S5, S6, S18, S19, S23.
4. Plan 3D, pagos y mensajes: S7, S9, S12, S20, S21, S22, S24, S25, S26, S8, S28, S29, junto con el plan 2C de dinero.
5. Plan 3E, vocabulario: un módulo compartido en el bot para etiquetas, colores, iconos y formato de oro (V3-V9, V13-V20, V24-V27), textos (V2, V11, V12, V21, V22, V28-V30) y reglas (V1, V10).

Cada plan incluye pruebas de backend, pruebas del bot y, donde aplique, una prueba real bot ↔ web en la copia desechable.

## Decisiones que necesita el usuario

1. **Cierre del roll (S1).** Recomendación: que mande el flujo de la web. El ganador queda invitado y debe aceptar en 30 minutos desde cualquiera de los dos lados; Discord lo anuncia como «ganó el roll, pendiente de aceptar» y abre el ticket al aceptar.
2. **Duración del roll individual (S15).** Recomendación: una sola regla guardada en el pedido (`roll_ends_at`), igual que en los de equipo, y que la cierre el backend.
3. **Plazo de pago (S12).** Recomendación: moverlo al backend y no cancelar pedidos con pago ya marcado por el cliente.
4. **Rangos de fidelidad (V1).** Recomendación: que `/profile` muestre el rango que calcula el backend.
5. **`/admin complete` (S20).** Recomendación: no borrar el ticket; se archiva cuando termina el pago, como en el flujo web.
