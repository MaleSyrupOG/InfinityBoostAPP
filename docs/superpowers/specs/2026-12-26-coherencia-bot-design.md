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
| S3 | **Hecho (2026-12-26)**: deja la misma plaza que la web. Antes: `/admin assign` de Discord solo fija `order.booster_id`: no crea la fila `OrderBooster`. Ese booster no aparece en Booster Pays ni en sus ganancias | `bot.py:588` frente a `admin/orders.py:243-251` |
| S4 | Los rolls antiguos no se borran. Un segundo roll del mismo pedido rechaza a quienes ya tiraron y el ganador anterior choca con `uq_order_booster` | `rolls.py:40-102,136-138`, `bot.py:1362-1416,1461-1468` |
| S6 | Dos tareas caducan la misma invitación de forma distinta (backend cada 60 s, bot cada 30 s). Si gana el bot, el pedido queda `CONFIRMED` con booster rechazado y fuera de toda cola | `main.py:655-684`, `bot/cogs/recruitment.py:709-723`, `bot.py:2410-2477` |
| S12 | **Hecho (2026-12-26)**: el plazo se guarda en el pedido (`payment_due_at`) y lo aplica el backend, con el bot conectado o sin él. Antes: el plazo de pago solo existe en el bot: cancela pedidos pendientes aunque el cliente ya haya marcado el pago en la web | `bot/cogs/utilities.py:418-431` |
| S15 ✓ | Un roll de pedido individual hecho en la web no llega a Discord (`if order.required_boosters > 1`). El embed muestra «No one yet». La web cuenta 60 min y Discord cierra 10 s después del primer roll de Discord; ese temporizador vive en la memoria del bot | `rolls.py:168-169`, `bot/cogs/tickets.py:595-603,658` |
| S17 | Al reiniciar el bot se pierde el estado de los rolls individuales (`_active_roll_views`, `posted_orders`). Los botones viejos no responden y un pedido con ganador invitado pasa a `in_progress` saltándose la aceptación | `tickets.py:493-510,857-947` |
| S32 | **Hecho (2026-12-27)**: el rol del roll se elige con un clic en los dos lados (Tank, Healer, Melee DPS, Ranged DPS), es obligatorio, se guarda con la tirada y sale junto a cada nombre, en el cierre y en el ticket. Antes: Discord lo pedía en un formulario, que hacía perder tiempo frente a la web, y la API lo descartaba; la web ni lo pedía ni lo mostraba | `order_rolls.role`, `roll_service.py`, `bot/cogs/tickets.py`, `bot/roll_embed.py`, `OrderDetailPanel.tsx` |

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
| S30 | **Hecho (2026-12-26)**: todas las formas de crear un pedido avisan igual a los administradores, con una sola función (`announce_new_order`) y después de guardarlo. Antes: solo avisaban los pedidos creados desde Discord; los de la web, favoritos, anunciantes y API de socios no avisaban, y el creado por un administrador enviaba otro mensaje que no lo mostraba | `bot.py:287`, `orders/crud.py:521`, `customer_experience.py:347`, `advertiser.py:688`, `partner.py:208`, `admin/orders.py:169` |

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
| S31 | **Hecho (2026-12-26)**: cada alerta de retraso (SLA) sale una vez cada 4 horas por pedido, tipo y nivel, y un nivel peor sale en el acto. El plazo para asignar booster cuenta desde el pago (`when_paid`), también si un booster rechaza, y un pedido reservado no va tarde antes de su hora. La tarea y el panel usan la misma lista. Lo que el bot no recibe se le vuelve a enviar durante esas 4 horas, una vez y solo si sigue siendo cierto, y ningún pedido queda bloqueado mientras el bot contesta. Antes: el filtro de 4 horas nunca encontraba la alerta anterior y se repetía cada 5 minutos, los reintentos al bot no encontraban ninguna, y solo se medían los pedidos sin pagar, desde su creación | `main.py:267-553`, `operations_service.py:30-53,980-1046`, `routers/operations.py:1335-1360` |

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

Los que repiten un hallazgo anterior se citan junto a él: `/admin assign` (S3), caducidad de invitaciones (S6), arranque automático tras reiniciar (S17), plazo de pago (S12), rangos de `/profile` (V1), instrucciones de pago (V2), rutas sin destino (S10, S11), cierre del roll (S1), cifras de administración (V23) y guía del anunciante (V21).

| N.º | Problema | Dónde |
|---|---|---|
| R1 | **En parte hecho con S3**: el anterior queda reasignado y no cobra, y se rechaza al cliente del pedido. Antes: `/admin assign` no aplica las reglas de la web: no rechaza si ya hay booster, no marca al anterior como reasignado (acaba cobrando él), da el rol de booster a cualquier miembro, permite asignar al cliente a su propio pedido y lo registra como `SYSTEM` | `bot/cogs/admin.py:213-216`, `bot.py:552,584-588`, `admin/orders.py:212-296,440-441` |
| R2 | **En parte hecho con S3**: ya no incluye plazas rechazadas o reasignadas. Antes: `/payout-export` calcula el pago con su propia tarifa y divisor en vez de `payout_amount`, e incluye plazas rechazadas o reasignadas y pedidos sin terminar o ya pagados | `bot/cogs/payout_export.py:119-134,206`, `bot.py:392-407`, `booster_payments.py:998-1010` |
| R3 | **Hecho (2026-12-27)**: el botón «Custom Order» de Discord crea el pedido sin precio, como la web, con la petición entera, y pide al administrador que ponga el precio. El catálogo, `/schedule` y los pedidos de anunciante siguen necesitando uno. El primer precio (`/admin setprice`) inicia el plazo de pago. Mientras un pedido a medida no tenga precio, ninguna ruta de la web, del bot o de administración lo da por pagado ni lo confirma (`refuse_without_price`). Antes: el botón nunca creaba el pedido, porque envía `total_gold = 0` y el backend exigía mayor que 0 (422). En la web funcionaba | `bot/cogs/orders.py:895-916`, `bot.py:94`, `crud.py:348` |
| R4 | **En parte hecho con S12**: la cancelación automática ya no toca las notas y guarda el motivo en el historial. Falta `/admin cancel`. Antes: `/admin cancel` y la cancelación automática sobrescriben las notas del pedido (se pierden la petición del cliente y la marca del anunciante) y no registran quién ni por qué | `admin.py:479-480`, `bot.py:552-554,620-621` |
| R5 | **En parte hecho (2026-12-27)**: el precio lo calcula el backend, con la oferta, y un servicio inactivo o con opciones obligatorias no se vende. Falta el descuento de fidelidad (decisión 6). Antes: los pedidos de Discord no pasan por el cálculo de precio de la web: sin descuento de fidelidad, sin opciones, sin comprobar que el servicio siga activo, con un precio en caché | `orders.py:1124-1142`, `bot.py:228-259`, `crud.py:335-426` |
| R6 | `/book-order` muestra siempre un 25 % de comisión (la respuesta no trae `current_rate`) y `/my-ad-orders` muestra siempre «Your cut: 0g» (no trae `advertiser_cut`) | `advertiser.py:142-143,271-275`, `bot.py:1775-1780,1858-1863` |
| R7 | `/applications` nunca lista nada: llama a un endpoint que exige sesión de administrador y el bot solo envía su clave | `bot/shared_api.py:632-635`, `booster_applications.py:180` |
| R8 | `/referral` y `/apply-referral` fallan para quien solo usa Discord («Invalid referral code» antes del primer pedido, «only for new customers» después) | `orders.py:568,611-612`, `bot.py:811-821` |
| R9 | `/admin complete` no fija el paso `COMPLETED` ni la versión, y queda registrado como `SYSTEM` | `admin.py:584-592`, `bot.py:548-555`, `completion.py:65-71` |
| R10 | Un rol de Discord da todos los permisos de administración; la web los separa (`MANAGE_ORDERS`, `MANAGE_PAYMENTS`). Un administrador limitado en la web puede hacer lo mismo desde Discord | `admin.py:20-25`, `permissions.py:67-69` |
| R11 | Las exportaciones enseñan el personaje y reino del cliente de cualquier pedido a cualquier miembro del equipo | `order_export.py:38-42,130-146` |
| R12 | Seguimiento de pasos: en la web también pueden los miembros activos del equipo, en Discord solo el líder; lo que hace un administrador desde Discord se atribuye al booster | `tickets.py:1567-1573`, `bot.py:725,1087-1088`, `customer_experience.py:432-466` |
| R13 | Los pedidos creados por el bot no guardan `game_id`, ni transición inicial, ni auditoría, ni validan el nombre; la facción es siempre Horde | `bot.py:250-267`, `orders.py:906,1140`, `crud.py:453-492` |
| R14 | `/book-order` valida distinto que el formulario web (nombres con acentos, KR/TW, facción) | `advertiser.py:111-127`, `routers/advertiser.py:116-121` |
| R15 | `docs/discord-bot-commands.md` sitúa `/invite` y `/start` como comandos de administración (son del líder) y omite los grupos `/admin` y `/booster`, `/recruit`, `/help` y `/ping` | `docs/discord-bot-commands.md:72-73` |
| R16 | Código sin uso o inalcanzable: `GET /bot/orders/rolling` queda tapado por otra ruta, `POST /bot/users/get-or-create` sin llamadas, `OrderModal` sin instanciar | `bot.py:304,656,1691`, `orders.py:1216` |
| R17 (sospecha) | La recompensa de 50.000g por referido se promete en bot y web, pero no se ha encontrado código que la pague | `orders.py:569,604`, `customer.py:1279`, `bot.py:837` |
| R18 (sospecha) | `/booster available` describe efectos que la web no aplica; la invitación de equipo por el bot podría no comprobar baneos ni pedidos propios | `tickets.py:1478-1479`, `bot.py:1883-2030`, `team.py:102-105` |

Comprobado y coherente: confirmación de reembolso, confirmación de pago al booster (comando, botón y web comparten función), registro de pagos de `/admin confirm`, reglas de elegibilidad del roll y cierre de rolls de equipo, invitar, aceptar, rechazar, salir e iniciar equipo, solicitudes, listados de ganancias y pedidos del booster, y todos los enlaces del bot a páginas de la web.

Se suman al orden propuesto: R1, R9, R10 y R12 al plan 3C; R2, R6 y R17 al plan de dinero; R3, R5, R8, R13 y R14 a un plan 3F de creación de pedidos; R4, R7, R11, R15 y R16 al plan 3D.

## Hallazgos de la web vistos en el plan 2A

| N.º | Problema | Dónde |
|---|---|---|
| W1 | La tarjeta «Pending» de la barra de administración muestra la tendencia del total de pedidos con los colores invertidos, no la de pendientes | `AdminStatsBar.tsx` |
| W2 | Otras pestañas de administración con `useQuery` siguen sin estado de error propio (Orders, Users, Applications, Reviews, Services, Webhooks, Partners, Operations, Analytics) | `pages/admin/tabs/*.tsx` |
| W3 | «Recent completions» de Performance lista plazas `COMPLETED` sin mirar el estado del pedido; el total usa el contador | `orders/booster.py:296-306` |
| D10 (auditoría de pedidos de grupo) | **Hecho (2026-12-27)**: el detalle de un pedido da a cada uno lo suyo, con un esquema por persona: el administrador lo ve todo; el cliente, sus datos y el código de pago; el booster y el anunciante, nombres y avatares, y cada booster solo su propio pago. Tampoco enseñan ya los pagos de los demás `/orders/{id}/boosters` ni `/transactions/order/{número}`. El booster y el anunciante siguen recibiendo los descuentos, el motivo de un pago rechazado y el reembolso, como datos del pedido y no de la persona: **pendiente de que el dueño lo confirme**. Antes: cualquiera con plaza, también solo invitado, leía el correo y el código de pago del cliente, y el cliente, los pagos y el correo del líder | `schemas/order.py` (`OrderMemberDetail`, `OrderCustomerDetail`), `orders/crud.py` (`get_order`, `lookup_order`), `orders/assembly.py`, `transactions.py` |
| A14 (auditoría de pedidos de grupo) | **Hecho en la web (2026-12-27)**: la oferta y las opciones se calculan una vez en el backend (`calculate_order_total`), la ventana de pedido pide ese precio (`POST /services/{id}/price`) y un pedido a otro precio se rechaza (409). La oferta rebaja el servicio y no las opciones que suman; una opción que multiplica se aplica al precio rebajado, así que con ×1,5 una oferta de 300g quita 450g. Respeta sus límites y cuenta cada uso en la transacción del pedido. La fidelidad y los saldos van después, también en las tarjetas y en la página del servicio. Los favoritos cobran lo mismo que la ventana, sin saldos. Discord, los socios y el formulario de ofertas: ver más abajo | `order_service.py`, `marketing_service.py` (`use_flash_sale`), `OrderModal.tsx`, `utils/price.ts` |
| C9 (auditoría de pedidos de grupo) | **Hecho (2026-12-27)**: las horas de la API que se comparan o cuentan se leen como UTC (`deadline`): montaje de equipo, ofertas, cuentas atrás, avisos, cola, panel y filtros de pagos. Antes: en España un montaje salía caducado desde el primer minuto y una oferta acababa una o dos horas antes | `RollCountdown.tsx` y las páginas que lo usan |
| A13 (auditoría de pedidos de grupo) | **Hecho (2026-12-27)**: los boosters cobran sobre el precio completo aunque el cliente pague con saldo de afiliado o de hitos, solos y en equipo, y la web, Discord y `/payout-export` enseñan el importe que da la API. Una parte ya fijada o un pedido terminado no cambian. Un pedido que el saldo cubre entero se confirma solo al crearlo, sin ticket de pago, y se lee «Paid with balance» en vez de «Price TBD»; lo dice la API (`paid_with_balance`), porque un pedido también puede costar 0 por una oferta. Los que ya estaban atascados se confirman con «Confirm Payment» en su detalle o en el panel de la lista; se encuentran con `status = 'PENDING' AND total_gold = 0 AND affiliate_balance_used + loyalty_balance_used > 0`. Dos compras a la vez ya no gastan dos veces el saldo de hitos. **Pendiente**: comisiones, niveles, gasto del cliente y oro neto de la plataforma siguen calculándose sobre `total_gold`, sin el saldo. Una disputa de un pedido cubierto entero no se puede resolver con reembolso total sin escribir un importe, y ese importe no tiene límite (ya era así; solo se apunta, no mueve oro): el saldo vuelve al cancelar el pedido | `models/order.py` (`booster_pay_base`), `assembly_service.py` (`booster_share`), `payment_confirmation.py`, `orders/crud.py`, `utils/format.ts` |
| Revisión de seguridad de `b54fd40` (precios y ofertas) | **Hecho (2026-12-27)**: una cantidad es un número entero desde 0 aunque el servicio no ponga límites, hasta su máximo o, si no lo tiene, hasta 1.000.000. Una elección u opción que no existe se rechaza en el precio, el pedido, los favoritos y el pedido creado por un administrador, y una obligatoria que falta, en el pedido y los favoritos; un pack o un pedido a medida no admiten opciones, ni un pack un servicio que no incluye. Un servicio no se guarda ni se importa con límites imposibles, la importación dice qué corregir y los guardados antes, también con las opciones en una lista simple, se siguen viendo y vendiendo. El pedido recuerda su oferta (`flash_sale_id`, migración 055) y cancelarlo devuelve el uso una vez, por cualquier vía; un pedido cancelado no se puede reabrir, así que el uso nunca se vuelve a tomar. Un cliente solo tiene un pedido sin pago confirmado por oferta limitada: el siguiente se rechaza con el número del primero. Comprar y cancelar a la vez ya no se bloquean entre sí por el saldo del cliente. Repetir un favorito comparte el límite de peticiones de la ventana de pedido; el anunciante tiene el suyo (10 por minuto), porque cada pedido abre un ticket de pago. Los pedidos anteriores a la migración no devuelven su uso. **Pendiente**: guardar un favorito desde la web siempre falla (422) | `order_service.py`, `marketing_service.py`, `_settlement.py`, `schemas/service.py`, `services.py`, `customer_experience.py`, `crud.py`, `advertiser.py`, `OrderModal.tsx` |
| Ofertas desde el panel | **Hecho (2026-12-27)**: un administrador crea y edita ofertas en su hora local, y el formulario dice cuál es. La API acepta fechas con zona y las guarda en UTC (`UtcDateTime`), también en packs, eventos y turnos, que fallaban igual. Guardar sin tocar las fechas no las mueve, ni con el cambio de hora de marzo y octubre. Los motivos de la API salen en el formulario, también cuando un nombre o un número no cabe, y una oferta tiene que acabar después de empezar; una guardada antes que no cumpla las reglas se puede desactivar igual. Editar ya no borra el puesto en la portada ni enseña un límite de 0, y 0 usos es sin límite, como dice el formulario. La tabla de turnos y la fecha límite en la página de un pack leen las horas como UTC. Packs, eventos y turnos no tienen fechas en ningún formulario de la web | `FlashSaleForm.tsx`, `useServicesTabMutations.ts`, `routers/marketing.py`, `operations.py`, `validation.py` |
| Ofertas en Discord y en la API de socios | **Hecho (2026-12-27)**: `/services`, `/order`, `/schedule`, `/macro-export` y `/announce-prices` leen el precio de `GET /bot/services`, y el pedido lo calcula el backend con la función de la web, con los mismos límites y la misma cuenta de usos. El bot envía el precio que enseñó y, si ya no es ese, no se crea nada (409) y el cliente lee el nuevo en un menú que ya lo tiene. El menú y `/services` enseñan el precio anterior, el nuevo y hasta cuándo; las dos exportaciones dicen en privado cuándo acaban las ofertas de lo que exportan. Los pedidos a medida y los de anunciante conservan su precio. Los socios leen y pagan el precio con oferta en los mismos campos. Donde un servicio no tiene precio en una región no se vende por ninguna vía: en la web y en los favoritos la API creaba un pedido de 0g. **Pendiente**: el descuento de fidelidad no se aplica en Discord ni a los socios (decisión 6), y un pedido importado por CSV sin precio toma el de catálogo, sin la oferta | `routers/bot.py`, `partner.py`, `marketing_service.py`, `bot/service_prices.py`, `bot/cogs/orders.py`, `services.py`, `macro_export.py` |
| Descuento de fidelidad con saldo | **Hecho (2026-12-27)**: el orden es precio del servicio, oferta, opciones, descuento de fidelidad sobre todo eso y, al final, el saldo. Con un 5 % y 100.000: 95.000 sin saldo y 55.000 con 40.000 de saldo, y los boosters cobran sobre 95.000 en los dos casos. Los pedidos ya hechos no cambian | `orders/crud.py`, `order_service.py`, `OrderModal.tsx`, `OrderPricingSection.tsx` |
| Opciones obligatorias en Discord y en la API de socios | **Hecho (2026-12-27)**: ninguno de los dos puede enviarlas, así que no venden ese servicio a su precio base: dicen qué opciones hay que elegir y enlazan a su página de la web. La web ya las exigía en el pedido, al repetirlo y en los favoritos (`693ba91`) | `order_service.py` (`refuse_options_to_choose`), `bot/service_prices.py`, `bot/cogs/orders.py` |

## Orden propuesto

1. Plan 3A, que la web se entere: S13 y S14 (avisos en vivo que hoy no llegan) y S10, S11, S27 (rutas sin destino y fallos silenciosos). Son la base de todo lo demás.
2. Plan 3B, un solo roll: S1, S15, S16, S4, S2, S17. Decisión pendiente del usuario: qué flujo manda al cerrar un roll.
3. Plan 3C, asignación, aceptación y equipo: S3, S5, S6, S18, S19, S23.
4. Plan 3D, pagos y mensajes: S7, S9, S12, S20, S21, S22, S24, S25, S26, S8, S28, S29, junto con el plan 2C de dinero.
5. Plan 3E, vocabulario: un módulo compartido en el bot para etiquetas, colores, iconos y formato de oro (V3-V9, V13-V20, V24-V27), textos (V2, V11, V12, V21, V22, V28-V30) y reglas (V1, V10).

Cada plan incluye pruebas de backend, pruebas del bot y, donde aplique, una prueba real bot ↔ web en la copia desechable.

## Decisiones

### Aceptadas por el usuario (2026-12-26)

El usuario aceptó las recomendaciones de las tres primeras, que son las que condicionan la sincronización:

- **D1. Cierre del roll (S1).** Manda el flujo de la web. El ganador queda invitado y debe aceptar en 30 minutos desde la web o desde Discord. Discord lo anuncia como «ganó el roll, pendiente de aceptar» y el ticket se abre al aceptar.
- **D2. Duración del roll individual (S15).** Una sola regla guardada en el pedido (`roll_ends_at`), igual que en los de equipo, y lo cierra el backend. El bot deja de llevar su propio temporizador.
- **D3. Plazo de pago (S12). Hecha (2026-12-26).** Pasa al backend. No se cancelan pedidos con el pago marcado por el cliente, pagados en parte o pendientes de presupuesto. Las 24 horas (`PAYMENT_DEADLINE_HOURS`, ahora del backend) cuentan desde que el cliente puede pagar y vuelven a empezar con el primer precio, un pago rechazado o devuelto y la vuelta a `pending`. La web y el ticket de pago dicen la fecha límite, también cuando `/admin setprice` pone el primer precio, y el cliente recibe un solo mensaje directo con el motivo. El ticket no se edita después: enlaza a la página del pedido, que es donde se marca el pago como enviado y donde está la fecha si el plazo vuelve a empezar. Un pago rechazado no llega a Discord hasta que se haga S10. Los pedidos programados para una fecha futura (`/schedule`) se pueden pagar hasta la hora reservada, aprobado por el usuario el 2026-12-26: si llega sin pago, ni entero ni en parte, y sin marcarlo como enviado, se cancelan entonces y el cliente recibe el mismo mensaje. Si falta menos de un día para esa hora, o ya pasó, tienen las 24 horas de siempre. `/schedule` admite fechas hasta 60 días por delante (`SCHEDULE_MAX_DAYS`, del backend), aprobado por el usuario el 2026-12-26: el formulario lo dice, una fecha posterior se rechaza con el motivo y sin crear nada, y un pedido anterior con una fecha más lejana se puede pagar como mucho hasta ese límite. La fecha se calcula en una sola función, `payment_deadline.full_period()`, y quién se cancela lo decide `payment_deadline.overdue()`.

### Pendientes

4. **Rangos de fidelidad (V1).** Recomendación: que `/profile` muestre el rango que calcula el backend.
5. **`/admin complete` (S20).** Recomendación: no borrar el ticket; se archiva cuando termina el pago, como en el flujo web.
6. **Precio de los pedidos de Discord (R5).** Recomendación: que lo calcule el backend con la misma función que la web, descuentos incluidos.
7. **Permisos de administración en Discord (R10).** Recomendación: que el backend compruebe los permisos del administrador que ejecuta el comando, no solo el rol de Discord.
8. **Recompensa por referido (R17).** Si no se paga de verdad, retirar la promesa o implementarla.
