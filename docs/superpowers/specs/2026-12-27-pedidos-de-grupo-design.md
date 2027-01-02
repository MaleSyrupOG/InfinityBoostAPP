# Pedidos de grupo: diseño y estado

Un pedido de grupo es el que necesita dos o más boosters. Este documento guarda las decisiones del dueño y el estado de cada hallazgo de la revisión del 2026-12-27. El trabajo va en cuatro partes: preparar el equipo, invitar, recuperarse y pagar.

Los hallazgos pendientes aparecen solo con su número, porque el repositorio es público. Se describen aquí cuando se corrigen.

## Decisiones del dueño (2026-12-27)

- Un servicio puede fijar los roles que necesita. Es opcional. El líder ocupa una plaza, con el rol de su tirada.
- Invita el líder, y también los administradores, desde la web y desde Discord. Una invitación es un mensaje privado con Accept y Decline, y al aceptar se entra en el ticket del pedido. Los boosters tienen que estar en el servidor de Discord.
- Hasta 40 boosters.
- Si el líder no puede seguir, un administrador elige a otro, del equipo o de fuera.
- Quien se va a mitad no cobra. Su sustituto recibe la parte entera, como en un pedido individual.
- Si el equipo no está completo a los 60 minutos, se avisa al líder y a los administradores. Un administrador puede dar más tiempo, cambiar al líder o dejar que empiecen con menos.
- Si empiezan con menos, el oro se reparte entre los que juegan.
- La reseña del cliente cuenta para todo el equipo.
- Las etapas las avanzan el líder y los administradores. Las capturas las sube cualquiera del equipo.
- El reparto es a partes iguales, sin extra para el líder. Un pack usa el equipo más grande de sus servicios.

## Cómo queda la preparación del equipo

- **El servicio decide y el pedido lo guarda.** `team_for` (`backend/app/services/order_service.py`) da el número y los roles a cada pedido nuevo, venga de donde venga. Una prueba falla si una vía nueva no la usa. Desde ese momento solo cuenta lo que dice el pedido: cambiar el servicio no cambia los pedidos abiertos.
- **Una sola regla** (`backend/app/schemas/team.py`): de 1 a 40 boosters. Los roles son `tank`, `healer`, `mdps` y `rdps`, en números enteros, y suman el total con el líder incluido. Sin roles vale cualquier combinación, y un solo booster no lleva roles: juega con el que quiera. La usan los servicios, los pedidos que crea un administrador, la corrección de un pedido y la importación.
- **La base de datos** también limita el número (migración `056_team_size_limits`). La migración lleva al valor válido más cercano los números fuera de rango y quita los roles de un servicio que no llenan su equipo o que son para un solo booster.
- **Corregir un pedido:** `PUT /admin/orders/{id}/team`, botón «Boosters Needed» en la página del pedido. Vale en `pending` y `confirmed` mientras nadie tenga el pedido, y queda en el registro de auditoría. En un pedido sin servicio del catálogo se pide también al registrar el pago, que es donde la web pone el precio. El equipo se guarda antes que el pago, porque el pago puede confirmar el pedido y abrir su roll. Al confirmar un pago que el cliente ya marcó como enviado, la pregunta dice para cuántos boosters es un pedido sin servicio del catálogo. Al abrir el roll, la API dice al bot el número de ese momento: el bot pudo leer el pedido antes de la corrección.

## Cómo quedan las invitaciones

- **Una plaza, un rol.** `OrderBooster.plays` (`backend/app/models/order.py`) dice qué juega cada uno. El líder juega el rol de su tirada (`game_role`), y los demás el de su invitación. `free_roles` (`assembly_service.py`) es la única cuenta de lo que falta: la usan la API, el panel, `/invite` y el mensaje del equipo. Si el pedido pide roles, solo se tira con uno de ellos: con otro, el equipo completo tendría un rol sin cubrir.
- **Quién forma el equipo.** El líder y los administradores con permiso de pedidos, con la misma regla (`may_build`) en la web y en Discord. La invitación guarda quién la envía. Quitar a alguien se hace por una sola ruta, `POST /orders/{id}/team/{plaza}/remove`, y en Discord con `/remove`. La página del pedido usa el mismo panel que el líder mientras el pedido está confirmado. Después solo enseña el equipo.
- **Quien sale deja su plaza como `REASSIGNED`.** Queda libre para otro, no cuenta para nada y no se paga. Discord sabe así a quién quitarle el ticket aunque se entere más tarde. Quien vuelve a ser invitado tampoco lo lee hasta que acepta. Una invitación que la API rechaza deja la plaza anterior como estaba.
- **La web avisa** con tres mensajes: `team_invitation` a quien se invita, `team_lead` a quien gana el roll de un equipo, y `ended_invitation` dentro de `team_update` cuando una invitación termina. Los dos primeros quedan también en la campana y salen como notificación push (`team_sync.py`). El push va aparte: aunque su servicio tarde, ni la respuesta a `/invite` ni el cierre de los rolls lo esperan.
- **Discord pinta el equipo tal como está en la API.** `sync_team` (`bot/cogs/recruitment.py`) lee `GET /bot/orders/{n}/group` y ajusta los mensajes privados, el acceso al ticket y el mensaje del equipo. La usan los avisos de la web, los botones, los comandos y un repaso cada 15 segundos (`GET /bot/assembly/teams`). Un aviso perdido se arregla en ese repaso. El repaso no vuelve a publicar el mensaje de un equipo que ya juega.
- **El resultado de cada mensaje** lo cuenta el bot a `POST /bot/assembly/delivery/{plaza}`: `sent`, `dm_closed`, `not_mentioned`, `not_in_server` o `failed`. Hay un solo camino para las invitaciones de la web, las de `/invite` y las del repaso, así que la respuesta del webhook no lo repite. `dm_closed` quiere decir que se le mencionó en el canal de pedidos, y `not_mentioned` que tampoco se pudo. `failed` se vuelve a intentar, y `not_in_server` se envía cuando la persona entra en el servidor.
- **El tiempo lo cuenta el backend**, como en los rolls individuales. El bot ya no caduca invitaciones. Una invitación vencida no ocupa plaza aunque la tarea no haya pasado todavía. La plaza guarda en `expiry_untold` que falta decírselo al líder, hasta que el bot confirma que lo hizo (`POST /bot/assembly/expiry-told/{plaza}`). Así se entera una sola vez, aunque el bot estuviera apagado.

## Cómo se recupera un equipo

- **El equipo sigue a su pedido.** `follow_order` (`assembly_service.py`) se llama desde `execute_status_transition`, así que da igual quién cambie el estado y por dónde. Un pedido cancelado cierra su equipo: retira las invitaciones y quita el tiempo y el estado de montaje. Uno que vuelve a `pending` conserva a su gente, pero nadie construye y no corre ningún tiempo hasta que se paga otra vez. Uno que vuelve a `confirmed` queda listo para empezar si no falta nadie, y si falta alguien tiene una hora entera. `announce_status` (`team_sync.py`) lo cuenta: al equipo que su pedido espera el pago, y al líder que sigue adelante. La llaman todas las rutas que confirman un pedido, también las que registran un pago.
- **Después de empezar, cualquier cambio de personas devuelve el pedido a su equipo.** Es la misma regla para cambiar al líder y para sustituir a un miembro. Quien sale queda como `REASSIGNED`, sin parte y sin pedido completado. Los demás conservan su plaza. Las partes se borran y se vuelven a calcular cuando el líder pulsa Start, que empieza por la primera etapa. Mientras tanto el pedido no se puede completar.
- **Cambiar al líder** lo hace un administrador con permiso de pedidos: **Change Leader** en el panel del equipo o `/leader` en el ticket. La regla está en `roll_service.change_leader`. Alguien del equipo, o invitado, sigue con su rol y queda libre el del líder anterior. Alguien de fuera ocupa la plaza que deja el líder, con su rol o con otro que esté libre. Si un administrador había dado más de una hora, el equipo la conserva. Un pedido de un solo booster no tiene equipo: la web y Discord lo rechazan aquí, y su booster se cambia con Reassign Booster o `/admin assign`, que miran lo que ya se pagó.
- **Sustituir después de empezar** lo hace solo un administrador, con el mismo botón **Remove** y con `/remove`. Antes de empezar también lo hace el líder.
- **La hora.** `tell_late_teams` (`team_sync.py`) avisa en la web al líder y a los administradores que pueden hacer algo, y el bot les llama en el ticket o, si no hay, en su canal de avisos. Cada lado guarda que ya avisó (`timeout_told_at` y `timeout_notified_at`, migración `059_team_recovery`), así que se dice una vez en cada uno aunque el bot esté apagado. El aviso solo nombra lo que se puede hacer en ese momento. Dar más tiempo suma al que queda, y si se da mientras el bot avisa, el aviso siguiente no se pierde. Un equipo completo que pierde a alguien tiene otra hora.
- **Empezar con menos** exige dos boosters como mínimo. Con uno ya no es un equipo sino un pedido individual, que se asigna de otra manera. El pedido pasa a necesitar a los que hay, con los roles que juegan, y se retiran las invitaciones sin responder. Si no se sabe el rol de alguno, el pedido se queda sin roles. Lo empieza el líder.
- **Quien ya no puede jugar** (cuenta suspendida o sin el rol de booster) conserva su plaza, el panel lo dice y el equipo no empieza con él. Lo saca el líder o un administrador. Si es el líder, un administrador elige a otro.
- **Quién se entera.** En la web, `announce_team` es la única función que lo dice, venga el cambio de la web, de Discord o de una tarea. En Discord, `sync_team` compara el equipo con la última vez que lo leyó y dice en el ticket lo que ha cambiado (`_news`). Por eso se dice una vez, con las mismas palabras, aunque el aviso se repita o se pierda. Si el repaso ve una salida antes que el aviso, le quita el ticket en el momento y espera una vuelta para decirla, porque el aviso trae quién lo hizo. Solo un cambio hecho con el bot apagado no se cuenta en el ticket: el mensaje del equipo sí lo enseña.
- **Un pedido que termina** pasa siempre por `finish_order` y `announce_end` (`_settlement.py`), con cualquiera de los botones y también si es individual.

## Cómo se paga, se valora y se reclama

- **Lo que se debe está en un solo sitio.** `OWED` (`booster_payouts.py`) es la parte guardada de cada booster que terminó un pedido y todavía no ha confirmado su pago. La usan la cola de Booster Pays, cada pago que se abre y `/payout-export`. Las reservas se leen antes que las plazas: si alguien confirma un pago entre las dos lecturas, no aparece otra vez como pendiente.
- **`/payout-export`** pide a la API lo que falta por enviar (`payouts_to_send`). Lo exportado, lo reservado y lo pagado suman siempre lo que se debe, y una prueba lo comprueba con transacciones reales. Lo que queda fuera se nombra con su motivo. Desde el 30 de diciembre el comando abre los pagos, con la función de Booster Pays, cuando el administrador dice que sí, y entonces da la lista para el addon: abrirlos es lo que reserva sus pedidos, así que va antes de enviar el oro. Está en «Con el addon» de [su diseño](2026-12-29-cobro-del-anunciante-design.md).
- **El pago de cada uno es privado.** En el ticket de un equipo no se escriben ni el importe ni el código, ni al empezar ni al confirmar. El ticket tiene el botón **Show My Payout**, que solo enseña el pago a quien lo recibe, también con los mensajes privados cerrados. El identificador del botón no lleva el código, porque lo recibe todo el que está en el canal. Si el oro ya se envió y el código ha caducado, el botón y `/my-earnings` dicen que hay que pedir otro. En un pedido de un solo booster el ticket sigue como antes: a esas alturas solo están él y los administradores.
- **Una reseña es de quien terminó el pedido.** `review_credits` y `review_of_place` (`booster_stats.py`) dicen para quién cuenta cada una: la media, el perfil público, Performance, las tendencias, la clasificación y el aviso en Discord salen de ahí. `reviews.booster_id` sigue siendo el líder, que es a quien se nombra. La de un pedido de un solo booster es siempre de quien nombra: Discord dejaba su plaza a quien había sido sustituido. Dos reseñas a la vez se esperan, así que ninguna media olvida la otra. La migración `060_team_reviews` aplica la misma regla una vez a las reseñas de antes.
- **Una disputa la lee quien tiene el pedido** (`takes_part`, `operations_service.py`): el cliente, el booster por el que se abrió (en un equipo, quien lo lideraba entonces) y todo el equipo, en la web y en su canal de Discord. Quien entra en el equipo con la disputa abierta también entra en el canal. A quien salió del equipo no se le abre, pero si ya estaba dentro nadie le echa: lo decide un administrador. Los administradores ven el equipo entero con sus roles, y quién salió, también si se le invitó otra vez y no aceptó (`had_left`, en la plaza nueva). Un aviso o una suspensión sigue siendo para una sola cuenta, y el panel dice cuál.
- **Las cifras** cuentan a cada uno por lo suyo. La clasificación de `/admin summary` sale de las partes guardadas. La carga de trabajo cuenta también los equipos. El tiempo de respuesta (`minutes_to_answer`) solo cuenta respuestas: liderar un equipo, o que un administrador te dé un pedido, no es una, aunque después lo empieces tú. Quien nunca ha tenido que responder no tiene puesto en esa clasificación.

## Estado de los hallazgos

### Parte 1, preparar el equipo: hecha

- **A1.** Hecho. La importación de servicios comprueba cada fila con las reglas de la API, dice cuáles están mal y por qué, y sigue con las demás. Una fila sin nombre no se toma por ningún servicio. La plantilla se importa sin errores e incluye un servicio de equipo.
- **A2.** Hecho. Un anunciante y un favorito crean el pedido con el equipo de su servicio. Si el anunciante vende un pack, el formulario envía cuál es y el pedido lleva el equipo del pack. El favorito guarda además el juego y abre el ticket de pago, como la ventana de pedido.
- **A3.** Hecho. Crear un servicio guarda sus roles y el tiempo de invitación. Una edición parcial se comprueba junto con lo que ya estaba guardado.
- **A4.** Hecho. En «Create Order», elegir un servicio rellena su número y sus roles, que se pueden cambiar. Sin el campo, la API usa los del servicio.
- **A5.** Hecho. El máximo es 40 en el formulario, la API, la importación y la base de datos.
- **A6.** Hecho. Un administrador corrige los boosters de un pedido que nadie tiene, y en uno a medida lo hace junto con el precio.
- **A8.** Hecho. Un pack usa el equipo más grande de sus servicios, con los roles de ese servicio. La API lo dice en `required_boosters` y `role_template`.
- **A9.** Hecho. El cliente lee que lo hace un equipo, y que el precio es para todo el equipo, en el catálogo, la página del servicio, la ventana de pedido, la confirmación, los packs, los favoritos y Discord (menú, confirmación, `/services`, ticket de pago y aviso del precio). Donde no se vende no se dice nada del precio. El catálogo de los colaboradores lleva `required_boosters`.
- **A10.** Hecho. Los 60 minutos empiezan cuando hay líder, también en los pedidos que crea un administrador, y un aviso anterior no tapa el siguiente.
- **A11.** Hecho. Lo que escribe el anunciante queda en las notas como `Custom Request: ...`, igual que en Discord. Es el nombre del pedido para los administradores, en la cola, en los rolls abiertos, en las asignaciones, en las páginas del anunciante y en Discord.
- **A12.** Hecho. Un servicio no se borra mientras se tira por uno de sus pedidos.
- **A15.** Hecho. Los pedidos de los colaboradores llevan los roles. La cola y las recomendaciones solo miran el pedido.
- **A16.** Hecho. Exportar e importar conserva los roles, el tiempo de invitación y el juego, este por su nombre corto (`slug`).

### Parte 2, invitar: hecha

- **B1.** Hecho. Quien recibe una invitación ve un aviso emergente con quién le invita, el rol, el tiempo que queda y un botón, y tiene una entrada en la campana y una notificación push. El aviso se cierra cuando esa invitación se responde, se retira o caduca, no con las respuestas de los demás.
- **B2.** Hecho. El panel dice si el mensaje llegó y qué hacer si no. Con los privados cerrados, el bot menciona a la persona en el canal de pedidos. Si tampoco puede, el panel y `/invite` lo dicen.
- **B3.** Hecho. Al arrancar y cada 15 segundos, el bot envía las invitaciones que faltan, cierra las que terminaron, dice al líder cuáles caducaron y ajusta el acceso al ticket. No toca al líder, al cliente, a los administradores ni a quien un administrador añadió a mano sin invitarle.
- **B4.** Hecho. Quitar a alguien desde el panel de administración avisa a Discord, y esa persona pierde el ticket.
- **B5.** Hecho. El botón enseña el motivo real de la API. Si la API no responde, lo dice y los botones siguen.
- **B7.** Hecho. Al aceptar se comprueba que la cuenta no está suspendida y que sigue teniendo el rol de booster.
- **B8.** Hecho. El mensaje pierde los botones y dice qué pasó, también después de reiniciar el bot: lo busca en el historial por el número de la invitación, si es del último día.
- **B10.** Hecho. La sincronización de roles crea la cuenta de quien tiene el rol de booster en el servidor y no la tiene. Es lo más sencillo porque ya descarga la lista completa cada cinco minutos, y arregla a la vez la lista de la web y `/invite`. Mientras tanto, `/invite` explica qué hacer.
- **B11.** Hecho. La lista de candidatos y la respuesta de `/invite` dicen en cuántos pedidos está cada uno. Es un aviso: se le puede invitar.
- **B12.** Hecho. El backend termina las invitaciones vencidas, con o sin el bot.
- **B13.** Hecho. Una invitación que no llegó y nadie respondió no cuenta en la tasa de aceptación, en ninguno de los cuatro sitios que la calculan. Tampoco la de un pedido cancelado, caduque o la rechacen.
- **B14.** Hecho. El mensaje dice quién invita, enlaza con la web y es igual venga de donde venga. Los rechazos dicen el motivo.
- **B15.** Hecho. Las pruebas del bot usan el webhook, el cog, los botones y el cliente reales, y las del backend el gestor de WebSocket real. `local/bot_check.py` recorre el camino entero con la API real: invitar en la web, recibir y aceptar en Discord, reparar, privados cerrados y quitar.
- **C6.** Hecho. El rol del líder cuenta en las plazas, los roles libres, el selector, `/invite`, el mensaje del equipo y `/roster-export`.
- **C12.** Hecho. Quien gana el roll de un equipo lee en la web que lo lidera y que tiene que formarlo.
- **C16.** Hecho. `/remove` retira una invitación o quita a alguien, para el líder y los administradores. El mensaje del equipo nombra los roles que faltan y cabe con 40 boosters.
- **C20.** Hecho. La guía de comandos pone `/invite`, `/remove`, `/start` y `/leave` con los de los boosters y dice quién puede usarlos y dónde.

### Parte 3, recuperarse: hecha

- **C1.** Hecho. Un administrador da el equipo a otro líder, del equipo o de fuera, antes o después de empezar, desde la web y con `/leader`. El anterior queda fuera, el ticket cambia de manos y se enteran el nuevo, el anterior, el equipo y el cliente. Si no había ticket porque el primer líder no estaba en el servidor, se abre, también si el cambio se hizo con el bot apagado o si Discord falló. Quien entra en el servidor más tarde lee el ticket desde entonces.
- **C4.** Hecho. El ticket dice lo mismo si se hace en la web o en Discord: invitaciones, respuestas, salidas, inicio, cambio de líder, más tiempo y empezar con menos. El líder se entera de cada respuesta y de cada salida en la web y por mensaje privado, menos de lo que hace él. A quien sacan se le dice.
- **C7.** Hecho. Cancelar cierra el equipo por cualquiera de las cinco vías. Los mensajes pierden los botones en el momento, y también si el bot estaba apagado. Se avisa a todos los miembros en la web y en Discord. Rechazar una invitación retirada ya no hace que el bot pida un sustituto. El bot lee antes los pedidos cancelados en la última semana que nadie ha contado todavía, así que uno antiguo no se queda detrás de los más nuevos. `/admin cancel` ya no escribe por su cuenta: lo dice todo ese repaso, una vez a cada uno. La migración cierra los equipos de los pedidos cancelados antes.
- **C10.** Hecho. Al acabar la hora se avisa al líder y a los administradores una vez en cada lado. El panel del equipo y el mensaje del ticket enseñan el tiempo que queda, y un administrador puede dar más, cambiar al líder o dejar que empiecen con menos.
- **C11.** Hecho. El cliente recibe el aviso de que su equipo empieza, igual desde la web y desde Discord.
- **C13.** Hecho. Complete, Override Status, Review Partial, el cambio de estado y `/admin complete` hacen lo mismo: última etapa, pago, aviso al cliente con el botón para opinar, y equipo. `/admin complete` ya no manda otro mensaje ni borra el ticket, que queda abierto para los pagos.
- **C15.** Hecho. Override Status no ofrece a un equipo los estados que la API rechaza, y un rechazo enseña el motivo real. Review Partial no ofrece reasignar un equipo y dice dónde se hace.
- **D1.** Hecho. Un administrador sustituye a alguien después de empezar. Quien sale no cobra ni suma el pedido, y su sustituto cobra una parte entera.
- **D2.** Hecho. Un pedido empezado que vuelve a Confirmed tiene un equipo que puede empezar otra vez. La migración libera los que ya se habían quedado parados.
- **D9.** Hecho. Las etapas las mueven el líder y los administradores, en la web y en Discord. Un administrador lo hace en la página del pedido, con **Advance to**. El resto del equipo ve las etapas, sube capturas y escribe notas con `/booster progress`. `is_in_order` (`assignment_service.py`) es la única cuenta de quién está en un pedido.

### Parte 4, pagar: hecha

- **D4.** Hecho. `/payout-export` exporta lo que Booster Pays debe y nadie ha pagado ni reservado, con las partes guardadas. Nombra los pedidos y los boosters que deja fuera y dice por qué, también cuando a un booster le falta el personaje o no se ha podido leer. Un pedido escrito dos veces se paga una. La lista de un equipo grande cabe en el mensaje o va en un archivo.
- **D7.** Hecho. La reseña cuenta para todos los que terminaron el pedido, y para nadie que saliera antes. A cada uno le llega el aviso. Al cliente se le pregunta por el equipo, en la web y en Discord. Las reseñas de antes se recalculan una vez en la migración `060_team_reviews`.
- **D8.** Hecho. Los administradores ven el equipo entero, con nombres, roles y quién salió. Todo el equipo lee la disputa, responde y entra en su canal. En la disputa, el cliente y el equipo leen el nombre del líder y el de quien responde en ella. La lista del equipo y los motivos de lo que se guardó del pedido al abrirla, que nombran a quien salió, son para los administradores.
- **D13.** Hecho. La clasificación da a cada uno su pedido y su parte.
- **D14.** Hecho. La carga de trabajo cuenta los equipos en los que está cada uno, en el selector de booster, en su puntuación y en el límite de pedidos.
- **D15.** Hecho. El ticket del equipo no dice ni el importe ni el código de nadie.
- **D16.** Hecho. El tiempo de respuesta solo cuenta respuestas, en los ocho sitios que lo calculan.
- **D17.** Hecho. La vista previa dice «65% split between 5».

### Hechos antes, en otros encargos

- **A13:** pago con saldo.
- **A14:** precio de las ofertas.
- **A17:** importación de pedidos por CSV.
- **C9:** hora del aviso de los 60 minutos.
- **D10:** datos privados de un pedido.

### Pendientes

- **Fuera de los pedidos de grupo:** C19.

Los números que no aparecen repiten otro hallazgo.
