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

### Hechos antes, en otros encargos

- **A13:** pago con saldo.
- **A14:** precio de las ofertas.
- **A17:** importación de pedidos por CSV.
- **C9:** hora del aviso de los 60 minutos.
- **D10:** datos privados de un pedido.

### Pendientes

- **Parte 3, recuperarse:** C1, C4, C7, D2, C10, C11, C13, C15, D1, D9.
- **Parte 4, pagar:** D4, D7, D8, D13, D14, D15, D16, D17.
- **Fuera de los pedidos de grupo:** C19.

Los números que no aparecen repiten otro hallazgo.
