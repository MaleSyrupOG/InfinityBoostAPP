# Runs de raid: diseño

**Fecha:** 27 de diciembre de 2026
**Estado:** aprobado por el dueño y construido entero. La parte 1, precios y calendario, el 29 de diciembre de 2026. La parte 2, los boosters, la parte 3, las plazas, la parte 4, la noche y el oro, y la parte 5, lo de alrededor, el 30 de diciembre de 2026. Ese día se añadió también [la facción de una run](#alianza-y-horda). La venta está abierta en los dos lados. Falta probarlo en el servidor real de Discord y en el juego.
**La primera parte** se lee sin saber programar. Desde «La forma del diseño» es para quien lo construye.

Una run de raid es una salida con fecha en la que van varios clientes a la vez. En este documento, **plaza** es siempre el sitio de un cliente. El sitio de un booster se llama **puesto**.

## Qué va a existir y cómo se usa

- **El administrador** escribe una vez la lista de precios de cada raid: «VIP» vale tanto, «Loot compartido» vale otro tanto, y tal objeto tiene un plus de tanto. Después programa runs: raid, región, fecha, plazas, boosters, tipo de armadura, facción, líder y qué se vende en ella.
- **El cliente** ve las runs en la web y en Discord, con la fecha en su hora y las plazas que quedan. Compra una y su plaza queda reservada cuando se confirma el pago.
- **El booster** se apunta con su clase y su especialización, por ejemplo Mago Fire. El rol y la armadura salen solos de ahí.
- **El líder** acepta a quien necesita. Ve en una tabla lo que tiene y lo que falta: «Healers 3 de 4, 11 de 20 llevan placas».
- **La noche de la raid** el líder pulsa **Start**. Al acabar cuenta cómo fue, y un administrador la cierra. Entonces se guarda lo que cobra cada uno, y se paga en Booster Payouts como siempre.

### La run RUN-12, de principio a fin

Raid en heroico, sábado a las 20:00, 8 plazas y 20 boosters (2 tanques, 4 healers, 6 melee y 8 a distancia).

| Cuándo | Administrador | Líder | Booster | Cliente |
|---|---|---|---|---|
| Una semana antes | La programa y nombra al líder | Recibe el aviso. Ya tiene su puesto | Lee qué hace falta y cuánto cobraría, y se apunta | Lee fecha, precios y reglas del loot |
| Hasta el viernes | Confirma los pagos. Cada uno ocupa una plaza | Acepta, cambia y ve lo que falta | Lee si entra o no. Puede retirarse | Paga, lee «Seat reserved» y entra en el canal `raid-12` |
| Viernes, 20:00 | Lee «8/8 plazas, 19/20 boosters»: sigue, la mueve o la cancela | Cubre el hueco | | Desde esta hora ya no recupera el oro si cancela. Se le recordó 12 horas antes |
| Sábado, 19:00 | | Comprueba quién está | Recordatorio, con un botón para decir que no puede | Recordatorio, con su personaje y el nombre del líder |
| Sábado, 20:00 | | **Start**: marca quién ha venido | Juega | Juega |
| Al acabar | Revisa y pulsa **Close run** | **Report**: jefes, ausentes y si cayó el objeto pagado | Lee qué se ha dicho de él y puede avisar si está mal. Después se le paga en Booster Payouts | Lo mismo. Después recupera lo que le toque y opina |

### Ejemplo con números

Los precios son inventados.

| Se vende | Precio | Total |
|---|---|---|
| 2 plazas VIP | 1.200.000 | 2.400.000 |
| 5 plazas con loot compartido | 400.000 | 2.000.000 |
| 1 plaza con loot compartido y un plus por un objeto | 400.000 + 200.000 | 600.000 |
| **Pagan los clientes** | | **5.000.000** |

El reparto, según cómo acabe la noche:

| | Todo va bien, terminan 20 | No cae el objeto y falta un booster: terminan 19 | Se queda en 6 de 8 jefes, el objeto sí cayó, terminan 20 |
|---|---|---|---|
| Se devuelve a los clientes | 0 | 200.000 (el plus) | 1.200.000 (el 25 % de cada plaza, sin el plus) |
| Queda para repartir | 5.000.000 | 4.800.000 | 3.800.000 |
| **Parte de los boosters**, el 65 % | **3.250.000** | **3.120.000** | **2.470.000** |
| Plataforma, el resto | 1.750.000 | 1.680.000 | 1.330.000 |

La primera columna suma: 3.250.000 + 1.750.000 = 5.000.000. De la parte de los boosters sale primero lo que un administrador pone para el líder, y el resto se reparte a partes iguales entre los que terminaron, el líder incluido. Lo que no sale exacto al repartir se queda en la plataforma, como en los pedidos de hoy.

En el ejemplo todos pagan con oro. Lo que un cliente paga con su saldo lo pone la plataforma de su parte, como en cualquier pedido: los boosters cobran sobre el precio completo.

### Qué pasa si…

| Problema | Resultado |
|---|---|
| Dos personas pagan la última plaza | Es de quien se confirma primero. El otro recupera todo su oro |
| Un cliente cancela a tiempo | Recupera todo, y la plaza queda libre |
| Un cliente cancela tarde o no viene | No recupera nada. Su plaza también se reparte |
| Un booster se retira el sábado | Se avisa al líder, que acepta a otro de los que esperan |
| Un booster no viene o se va a mitad | No cobra. Su sustituto cobra una parte entera |
| No cae el objeto que se pagó | Se devuelve el plus |
| No se llena de clientes | Decide el administrador: ir así, moverla o cancelarla |
| La raid se queda a medias | Se cierra así y se devuelve la parte de los jefes que faltaron |
| Dos clientes quieren lo mismo | Hay un orden escrito, que todos leen antes de pagar |
| Un cliente es de la otra facción que el líder | Lee antes de pagar cómo entra en la raid, y otra vez una hora antes |
| El líder desaparece | Un administrador nombra a otro de los que juegan, que se lleva el extra |

### Una cosa que conviene saber del loot

Según las guías que se han consultado, lo que suelta un jefe no depende de las clases que van a la raid. Una raid llena de boosters de placas no hace que caigan solo placas. Lo que sube la cantidad es que los boosters no hayan matado ya a esos jefes esa semana.

La idea de las runs de una sola armadura sigue valiendo: quien lleva la misma armadura puede pasar esos objetos al cliente. Pero el texto que lee el cliente dice **«todas las placas que caigan son para los clientes»**, y nunca «todo lo que caiga serán placas».

## Decisiones del dueño (2026-12-27)

- Una run nace cuando un administrador la programa, con fecha y plazas. Los clientes compran una plaza.
- El administrador fija cuántos boosters van. Son 40 como máximo.
- Los precios se configuran por raid y por tipo de run.
- Los boosters se apuntan con rol, clase y especialización, y el líder los acepta según lo que hace falta.
- Todos cobran lo mismo, y el líder algo más por organizarla.
- Si la run no se llena de clientes, decide el administrador.
- La plaza se reserva cuando se confirma el pago.
- Quien cancela recupera el oro hasta un límite, por ejemplo 24 horas antes. Después, o si no viene, no.
- Puede haber runs enteras de un tipo de armadura, donde el líder acepta sobre todo a boosters que la llevan. Y clientes que pagan un plus por un objeto concreto.
- El extra del líder sale de la parte de los boosters. Lo pone un administrador, y se puede cambiar en cada run.
- Si no cae el objeto pagado aparte, se devuelve su plus. Si la raid se queda a medias, la parte de los jefes que faltaron. El administrador puede cambiar la cifra. Lo que cae en un jefe no está garantizado, y se lee antes de pagar.
- El oro de quien no viene o cancela tarde se reparte también con los boosters.
- Un objeto que quieren dos clientes es de quien pagó por él. Después, de los VIP de esa armadura. Después, de los demás. Si empatan, tiran dados.
- Una devolución ganada después de cerrar la run la pone la plataforma. De una plaza VIP de 1.200.000 le quedan 420.000, y si la devuelve entera pierde 780.000.
- Los anunciantes no venden plazas en esta versión.
- Un servicio que ya se vendió se desactiva y no se borra. Si se vendió «Heroic Raid» y después se borrara del catálogo, el pedido antiguo ya no podría decir qué se compró. Desactivado, deja de venderse y los pedidos antiguos lo siguen diciendo. Lo mismo vale para los tipos de la lista de precios.

Siguen valiendo las de los [pedidos de grupo](2026-12-27-pedidos-de-grupo-design.md): lo que cobra un booster se calcula sobre el precio completo, también lo pagado con saldo. Las ofertas y la fidelidad bajan el precio para todos. Quien se va a mitad no cobra. La reseña cuenta para todos los que terminaron. La web y Discord enseñan y permiten lo mismo.

---

## La forma del diseño

**Cada plaza es un pedido normal (`Order`) que pertenece a una run.** Precio, oferta, fidelidad, saldo, código, ticket de pago, confirmación, devolución con recibo, reseña y disputa ya funcionan pedido a pedido. No se construyen otra vez.

**La run es nueva.** Tiene la fecha, el líder y los boosters. Hace falta porque algunas cosas de un pedido no sirven aquí:

| Qué | Por qué no sirve | En una run |
|---|---|---|
| Buscar booster con una tirada | Ocho plazas pedirían ocho equipos | Una lista de apuntados por run |
| Las invitaciones de un equipo | Duran minutos y las envía el líder. Aquí se apunta el booster, con días de antelación | El booster se apunta y el líder responde |
| Empezar y completar | Cada pedido va por su cuenta | Las plazas siguen a su run |
| Cancelar después de pagar | Solo puede un administrador | El cliente, hasta el límite |
| Devolver oro | Es el pedido entero, y una sola vez | También una parte, y otra más tarde si una disputa lo pide |
| Partes iguales | El líder cobra más | Una fórmula propia, solo para plazas |
| Las opciones de un servicio | No tienen un precio propio para cada región y no se agotan | Una lista de precios por región, con máximo |
| Un ticket por pedido | Ocho canales para la misma noche | Un canal por run |

**El pago vuelve a los pedidos al cerrar la run.** Cada booster que terminó recibe una fila (`OrderBooster`) en cada plaza, con su parte de esa plaza. Así Booster Payouts, `/payout-export`, los registros, las reseñas y las disputas encuentran a cada uno donde ya miran. A cambio, 20 boosters y 8 clientes son 160 partes guardadas. Nadie las ve sueltas: cada pantalla las suma por run.

Tres reglas para que encaje:

- `required_boosters` de una plaza es 1 hasta que se cierra la run, y entonces pasa a ser cuántos terminaron. Con eso `review_credits` y `takes_part` cuentan al equipo entero. Ningún texto de una plaza habla de «equipo» ni de «precio para todos».
- Esas filas no son invitaciones: `counts_for_acceptance` y la cuenta de aceptadas las dejan fuera.
- Un booster no abre el pedido de una plaza ni lo ve en sus listas. La API le lleva a la run, que no dice lo que pagó cada cliente.

## Los datos

> **Construido en la parte 1:** las tablas de esta lista, con las columnas que ya se usan. Las del informe, los avisos con hora, el canal de la run, las devoluciones y `notifications` llegan con la parte que las escribe, y también el límite de una plaza viva por cliente. `raid_run_prices` tiene además `is_active`: un tipo que alguien compró y que la run deja de vender se queda escrito y apagado. `raid_signups` tiene `is_named`: a ese líder lo nombró un administrador y no se había apuntado, así que no cuenta como alguien que ya leyó lo que se cobra. Quien se apuntó cuenta siempre, también si después lidera la run o deja de liderarla. En ese último caso queda en `declined` y se le puede volver a aceptar.

> **Construido en la parte 2:** `raid_signups` gana `killed_bosses` y `note`. `raid_runs` gana `channel_id` y `pinned_id` (su canal y su mensaje fijo), `ended_at` y `told`, que dice qué avisos con hora ya se dieron. `notifications` no gana la run: su `url` ya dice qué página abre. Gana `discord_until`, hasta cuándo tiene que decirlo Discord (vacío: ya lo dijo, o no se guarda), y `look`, cómo se ve allí. Lo que lee el canal de los administradores se guarda una sola vez, y no una por administrador, en una tabla nueva, `admin_notices`. Los demás avisos de la app siguen saliendo solo en el momento. La fila de un líder nombrado que sale de la run ya no se borra: queda en `declined`, y así se sabe a quién sacar del canal.

> **Construido en la parte 3:** `raid_seats` gana `item_gold`, `is_absent` (el cliente dijo tarde que no viene) y `told_to_wait` (leyó que no envíe el oro todavía). `raid_runs` gana `agreed_start_at`, la fecha desde la que se cuenta el límite para cancelar: con ella, varios retrasos cortos no suman uno largo. El índice único `uq_orders_one_seat` impide dos plazas vivas del mismo cliente en una run. `orders.takes_a_booster` dice qué pedidos son trabajo para un booster, y no es una columna. Lo que se devuelve al cerrar llega con la parte 4.

> **Construido en la parte 4:** `raid_runs` gana `started_at`, `bosses_killed`, `bosses_total`, `report_note` y `report_version`. `raid_seats` gana `item_result` (`given`, `not_given` o `their_fault`), `to_return` (lo que se decidió al cerrar), `returned` (lo que ya se ha devuelto, con las disputas) y `return_why`. Quien no está de acuerdo queda en su propia línea, `objection` y `objected_to`, en `raid_seats` y en `raid_signups`. `orders.booster_id` de una plaza está siempre vacío: su líder es la fila con el papel de líder. Un pedido puede tener varias devoluciones, y su suma está en `transactions`.

- **`services.raid_max_players`**: cuántos jugadores caben, 40 como máximo. Un servicio con este dato es una raid y solo se vende en runs. Cada raid y dificultad es un servicio, por ejemplo «The Venomous Abyss Heroic». Así ya tiene nombre, imagen, ofertas y botón de desactivar. Si está vacío, es un servicio normal. En el catálogo, una raid enseña «desde» y el tipo más barato de cada región, y su botón lleva a las runs, en la web y en Discord. Ese precio se guarda en las columnas de precio del servicio cada vez que cambia la lista, así que los filtros y las ofertas valen también para una raid, y nadie lo escribe a mano. Caben 3 jugadores como mínimo: dos boosters y un cliente.
- **`raid_prices`**, la lista de precios de una raid: `kind` (`seat` o `item`), nombre, texto de lo que recibe el cliente, precio por región y `is_active`.
- **`raid_runs`**: número, raid, región, `status`, `start_at`, `cancel_until`, `sales_close_at`, `seats`, `boosters`, roles, armadura (o ninguna), facción (`both`, `alliance` o `horde`), líder, `leader_extra_bp`, `boosters_rate_bp`, jefes muertos y totales, nota del líder y versión de su informe, qué avisos con hora ya se dieron, y los identificadores de su canal y sus mensajes en Discord.
- **`raid_run_prices`**: lo que vende esa run, copiado de la lista al programarla. Nombre, texto, precio y `max_sold`, que es cuántas plazas de ese tipo hay. Un objeto se vende a un solo cliente por run.
- **`raid_seats`**, una por pedido: tipo, objeto, cuánto subió el precio por el objeto (`item_gold`), si el cliente faltó, si recibió el objeto, y cuánto se le devuelve y por qué.
- **`raid_signups`**, una por booster y run: personaje, reino, facción (o ninguna, si se apuntó antes de que se preguntara), clase, especialización, si ya mató jefes esa semana, una nota (ahí dice qué otra especialización puede jugar), `status` y quién decidió.
- **`orders.raid_run_id`**. Un cliente tiene como mucho una plaza viva por run, y la base de datos lo impide aunque compre dos veces a la vez.
- **`notifications`** gana la run y si Discord ya envió el aviso.

**Clases y especializaciones** (13 y 40) están en un solo archivo del backend, `app/wow_classes.py`, que la web y el bot leen con `GET /config/classes`. Los pedidos, los personajes guardados y los favoritos usan esa misma lista: guardan la clave de la clase (`death_knight`), se escriba como se escriba, y rechazan una clase que no existe. La armadura sale de la clase y el rol de la especialización, así que nadie puede apuntarse como tanque con un Mago Fire. Se guardan clase y especialización juntas, porque hay nombres repetidos: Frost, Holy, Protection y Restoration.

**Las plazas ocupadas no se guardan en ningún contador.** Son los pedidos confirmados, en curso o completados de la run. Un contador podría quedarse mal. Una cuenta no.

### Estados

| Run | Significa |
|---|---|
| `scheduled` | Se vende y admite boosters |
| `in_progress` | Ha empezado |
| `reported` | El líder ya ha contado cómo acabó. Cada uno lee su línea |
| `completed` | Un administrador la cerró. Es definitivo |
| `cancelled` | No murió ningún jefe. Se devuelve todo. Es definitivo |

| Plaza | Estado del pedido |
|---|---|
| Comprada, sin confirmar el pago | `pending` |
| Reservada | `confirmed` |
| Jugando | `in_progress` |
| Terminada, haya venido el cliente o no | `completed` |
| Fuera: no se pagó, se canceló o se canceló la run | `cancelled` |

| Apuntado | Significa |
|---|---|
| `applied` | Espera respuesta. Es también la reserva: de aquí salen los sustitutos |
| `accepted` | Tiene puesto |
| `declined` | El líder no le aceptó, o le sacó antes de empezar. Puede aceptarle más tarde |
| `withdrawn` | Se retiró él |
| `absent` | Tenía puesto y no vino |
| `left` | Se fue a mitad |
| `finished` | Terminó. Es el único que cobra |

Un «no» del líder no baja la tasa de aceptación de nadie, porque no es una invitación. Cuando la run se cierra o se cancela, quien seguía esperando pasa a `declined` y lee que no hizo falta.

## Cuando dos personas hacen algo a la vez

La base de datos atiende a una y hace esperar a la otra. La segunda vuelve a mirar cómo está la run antes de seguir.

| A la vez | Resultado |
|---|---|
| Se confirman dos pagos de la última plaza, o del mismo objeto | El primero la tiene. El segundo recibe el motivo y no cambia nada |
| Se acepta a dos boosters para el último puesto | Entra el primero |
| Un cliente cancela mientras el líder pulsa **Start** | O cancela antes de empezar, o la run empieza con él |
| El líder corrige su informe mientras el administrador cierra | Se rechaza el cierre: el administrador envía la versión que ha leído, y ya es otra |
| Se confirma un pago mientras se cancela la run | O queda reservado y se devuelve con los demás, o no se confirma |
| El servidor se apaga con tres de ocho plazas cerradas | Las otras cinco se cierran al volver, una sola vez |

Las reglas técnicas:

1. **Una puerta.** `execute_status_transition` es por donde pasa todo cambio de estado de un pedido. Ahí se comprueba si la plaza cabe, así que da igual quién confirme y desde dónde. Una plaza nunca pasa a `rolling`, y solo su run la lleva a `in_progress` o `completed`. Tampoco vuelve atrás: **Override Status** no la lleva de `confirmed` a `pending` ni de `in_progress` a `confirmed`.
2. **Un orden.** Una acción sobre una plaza bloquea su pedido y luego la run, y después las cuentas que cambia. Una acción sobre la run bloquea solo la run. **Pay them too** escribe en todas las plazas: las bloquea antes que la run. Nadie espera a nadie en círculo.
3. **La run va primero y sus plazas la siguen.** `follow_run` empieza, cierra o cancela cada plaza en su propia operación, justo después del cambio y otra vez cada 60 segundos. Repetirlo no cambia nada.

## Configurar precios y runs

**La lista de precios** la edita quien tiene permiso de catálogo, en el formulario del servicio. **Programar una run** necesita permiso de pedidos. **Copy run** rellena el formulario con una anterior.

- **Una run vende lo que el administrador elige de la lista:** solo VIP, solo loot compartido, o varios tipos a la vez.
- **Cada tipo puede tener un máximo.** Con 2 plazas VIP y 6 compartidas, nadie compra una tercera VIP. Sin máximo, el límite son las plazas de la run.
- **Los precios se copian al programar.** Cambiar la lista no cambia las runs ya anunciadas. El administrador también puede cambiar el precio de una run concreta.
- **Dos administradores a la vez.** El formulario envía la versión de la run que tiene delante. Si otro la ha cambiado, se rechaza y lo dice.
- **Los límites se escriben en horas antes de empezar:** 24 para cancelar y 2 para cerrar las ventas, si nadie pone otra cosa. El formulario enseña la fecha que sale. **Move run** y **Copy run** guardan esa distancia.
- **Plazas y boosters juntos no pasan de los jugadores que caben.** En una raid de 30, con 20 boosters hay sitio para 10 clientes.
- **Una run de placas solo se vende a clases que llevan placas.** Para los boosters es un aviso al líder y no un bloqueo. Se decidió «en su mayoría», y además no puede ser de otra forma: ninguna clase de placas pelea a distancia, ninguna de malla es tanque, y ninguna de tela es tanque ni melee.

| Desde que… | Ya no cambia | Se puede cambiar |
|---|---|---|
| Alguien compra | Raid, región, armadura, y el nombre y el texto de lo comprado. Su precio está en su pedido | Precios para los siguientes, añadir un tipo o dejar de vender uno |
| Alguien compra o se apunta | La facción, si con la nueva se queda fuera alguno de ellos. El rechazo dice quién | La facción, si caben todos |
| Un booster se apunta | El extra del líder y el porcentaje de los boosters: ya leyó lo que cobraría | Roles y líder |
| Hay plazas o puestos ocupados | Plazas, boosters y máximos no bajan de lo ocupado | Subirlos |
| Hay una plaza reservada | El límite para cancelar no se adelanta | La fecha, solo con **Move run** |

## Alianza y Horda

Las dos facciones pueden ir juntas a una raid, pero el juego solo deja invitar a alguien de la otra si los dos son amigos de BattleTag o están en la misma comunidad. Si no, esa persona entra por el Group Finder.

- **Una run admite las dos, o solo una.** Lo elige el administrador al programarla, copiarla o editarla. Si no elige, admite las dos. Una de una sola lo dice en la web, en su mensaje de Discord, en `/raids`, antes de comprar o apuntarse, y en los avisos y correos que la nombran. Nadie de la otra compra plaza, se apunta, entra ni la lidera. La regla está una sola vez en la API, `refuse_other_faction` en `services/raid_runs.py`, y los dos lados enseñan su motivo.
- **Cada booster dice la facción de su personaje** al apuntarse. Sale puesta la del personaje que enlazó. La de un personaje que enlazó un administrador no cuenta: `/admin-link` pone Horda si no se escribe, así que nadie la ha dicho. En una run de una sola solo se pregunta si el formulario sale con un personaje del que nadie la ha dicho: no se da por hecho que sea la de la run. Quien ya estaba apuntado no tiene ninguna, y puede añadirla también con su puesto, sin cambiar lo que juega. Un líder nombrado sin apuntarse lleva la de su personaje enlazado, si lo tiene. Las páginas de la run y el mensaje fijo de su canal dicen la del líder.
- **El cliente que no es de la facción del líder lee cómo entra:** el líder pone la raid en el Group Finder y él se apunta ahí, o se hacen amigos de BattleTag. Lo lee antes de pagar, en su pedido, al reservar y una hora antes. Si la run no tiene líder, o su líder no ha dicho su facción, lee eso. El texto está una sola vez en la API, `how_they_get_in`. No se enseña el BattleTag de nadie.
- **Quien responde a los boosters ve a quién puede no poder invitar:** en la tabla de la run, en la lista de clientes y en **Manage**. En el addon, el Group Inviter no los invita por sí solo, dice por qué y sigue con los demás. Compara con la facción de quien invita, que puede no ser el líder. `/order-export` y `/roster-export` llevan la facción de cada uno, si la ha dicho, y a esos clientes el mensaje no les promete una invitación. En un pedido normal tampoco, si el cliente no es de la facción de quien exporta. Un texto de antes invita a todos, como antes, y un addon de antes lee el texto nuevo.

**Falta mirarlo en el juego.** Lo que hace con las invitaciones se leyó en páginas de 2022 y 2023. Los textos dicen «may not», así que valen también si el juego deja más.

## Comprar una plaza

**El cliente elige** tipo y, si quiere, un objeto. **Da** personaje, reino, clase, que aquí es obligatoria, y facción, si la run admite las dos. La región es la de la run.

**Antes de pagar lee:**

- la fecha en su hora, cuánto dura más o menos (el tiempo estimado del servicio), y hasta cuándo puede cancelar y recuperar el oro. Si ya pasó: «This seat can no longer be cancelled for gold»;
- qué incluye su tipo, quién más hay y qué queda a la venta: «VIP: 1 de placas, 1 de tela. Todavía se puede vender: el objeto X»;
- quién se queda cada cosa si la quieren dos, qué no está garantizado y qué se devuelve;
- que juega con su propio personaje, y cómo entra en la raid si no es de la facción del líder;
- que su personaje no puede haber matado ya a esos jefes esa semana, o no recibirá su loot;
- que si llega tarde, lo que se perdió no se devuelve.

**El precio** se calcula en este orden: el tipo con la oferta de la raid, más el plus del objeto a su precio entero, menos la fidelidad sobre el total, menos el saldo. Es el mismo orden que hoy.

| Ejemplo | Oro |
|---|---|
| Loot compartido, 400.000 con una oferta del 10 % | 360.000 |
| Plus del objeto | + 200.000 |
| Fidelidad, 5 % de 560.000 | − 28.000 |
| **Precio.** Sobre él cobran los boosters | **532.000** |
| Saldo | − 32.000 |
| **Oro que entrega** | **500.000** |

El pedido guarda que el objeto subió el precio 190.000, que es su plus con la fidelidad ya descontada. Es lo que se devuelve si no cae. Si el precio cambia con la ventana abierta, el cliente ve el nuevo antes de comprar, como hoy.

**Una plaza por cliente en cada run.** Si va un amigo, compra la suya con su cuenta. El rechazo lo dice.

**Para pagar tiene** 24 horas o hasta que se cierran las ventas, lo que llegue antes. Las ventas se cierran 2 horas antes de empezar, si el administrador no pone otra cosa. Un pago enviado a tiempo se puede confirmar hasta que la run empieza. Si el saldo lo cubre todo, la plaza queda reservada en el momento.

**Para que casi nadie pague en vano:**

- No se vende más cuando las plazas reservadas y los pagos ya enviados llenan la run. Lo mismo vale para cada tipo y cada objeto.
- El ticket de pago de una plaza lleva el botón **I sent the gold**, igual que la web.
- Mientras un pago enviado espera la última plaza, el último VIP o el objeto, los demás pedidos sin pagar leen «Wait, do not send the gold yet».
- Al ocuparse de verdad, esos pedidos se cancelan y su cliente lee «Do not send the gold». Vale lo mismo para la plaza, para el tipo y para el objeto.
- Un pago marcado como enviado nunca se cancela solo.

**Si aun así llega un pago sin plaza,** el administrador lee «No seat left» y elige:

- subir las plazas, si caben, y confirmar;
- **Give the gold back**: anota el oro recibido, cancela el pedido y abre la devolución de siempre, con su recibo. Quien solo se quedó sin el objeto también lo recupera todo, y puede comprar otra plaza sin él.

**Nadie más vende plazas.** Anunciantes, colaboradores, packs, favoritos, importación y pedidos creados a mano rechazan una raid y enlazan con sus runs (`refuse_raids`). Una prueba recorre todas las vías que crean pedidos.

**Las plazas no se mezclan con el trabajo normal.** No salen en la cola, las tiradas, las recomendaciones, la carga de trabajo, las alertas de retraso ni las listas generales del bot. Una sola condición lo dice (`takes_a_booster`), y otra prueba pone una plaza pagada delante de cada lista.

> **Construido en la parte 3,** con estas concreciones:
>
> - La venta estuvo cerrada con un interruptor hasta la parte 4, que lo quitó. Una run se vende desde que se programa hasta su cierre de ventas.
> - La comprobación de la plaza está en `allow_change` (`services/raid_seats.py`), que `execute_status_transition` llama antes de sus reglas generales. Una parte de un pago tampoco se anota si ya no hay plaza.
> - «Wait, do not send the gold yet» para el plazo de pago. Cuando la plaza vuelve a estar libre, el cliente tiene el plazo entero, sin pasar del cierre de ventas. Lo lee en la web, en privado y en su ticket, una vez cada cambio. Si el bot estaba apagado, el ticket lo dice en el repaso de cada minuto. Quien ya había entregado el oro puede decirlo también mientras espera, en los dos lados.
> - Quien solo ha pagado una parte también espera mientras otro dice que ha pagado la última plaza. Si la plaza es de otro, su pedido se cancela y recupera lo que dio. Si se cierran las ventas, nadie le pide el resto, y un administrador lo lee y decide: el resto puede estar ya en el correo.
> - Una run está llena cuando no queda ningún tipo que comprar, aunque sus máximos sumen menos que sus plazas. Las plazas que quedan son las que todavía se pueden comprar.
> - Quien no ha pagado cuando se cierran las ventas sale, también si nadie podía recibir su oro y no corría ningún plazo. Después de esa hora ya no puede decir que ha pagado.
> - Un pago que no se encontró se dice con lo que pasa después: que lo envíe otra vez, que espere, o que la plaza ya es de otro.
> - Al cliente le cuentan lo suyo `raid_notices.py`, y no los avisos de un pedido normal: plaza reservada, espera, ya puedes pagar, no envíes el oro, cancelada, otra fecha, 12 horas antes del límite y una hora antes. Cada uno, una vez en la web y otra en Discord, también si el bot estaba apagado, y por correo si lo tiene activado.
> - Quien paga lee una vez de quién es el oro que hay que devolver: por plaza, o todas juntas si se cancela la run. Su lista está en la página de la run para administradores, con los pagos que esperan.
> - El ticket de pago de una plaza reservada lo cierra el repaso de las runs (`sync_channel`), porque una plaza pagada no está en las listas generales del bot. Lo hace también sin el canal de las runs. Esas listas siguen teniendo las que esperan su pago y las canceladas.
> - En `/admin confirm` y en `/admin arrived`, **Give the gold back** sale solo cuando no queda plaza. Desde **Manage**, un administrador ve qué pagos esperan, cambia el número de plazas, mueve la run y la cancela.
> - La web enseña la compra dentro de la página de la run, y al terminar abre la página del pedido, que dice cómo pagar.

## Cancelar, no venir, mover y no llenar

- **Cancelar a tiempo.** Hasta `cancel_until`, el cliente tiene **Cancel seat**. El saldo vuelve al momento. El oro se lo entrega un administrador en el juego, con el recibo de siempre. La plaza y el objeto quedan libres.
- **Cancelar tarde.** El botón cambia a **I can't come (no gold back)**. Avisa al líder y marca la plaza como ausente. Está también en el recordatorio de una hora antes. Un administrador puede cancelarla con devolución si lo ve justo.
- **No venir.** El líder lo marca y el cliente lo lee. El oro no vuelve. El pedido termina como completado, así que cuenta para su fidelidad, porque lo pagó. No puede dejar reseña, y sí abrir una disputa.
- **No llenarse.** Al llegar el límite para cancelar, los administradores leen plazas, boosters y cuánto cobraría cada uno. Pueden moverla, cancelarla o no hacer nada, y entonces la run va con lo que hay. Las ventas siguen abiertas hasta su hora.
- **Moverla.** Se avisa a todos. Un retraso de hasta 3 horas en el mismo día no reabre el límite para cancelar: quien ya había perdido el oro no lo recupera por eso. Con un cambio mayor, el límite guarda la misma distancia con la fecha nueva, y como mínimo se dan 48 horas desde el aviso, sin pasar del cierre de ventas. Quien no pueda ir cancela y lo recupera todo. Los boosters aceptados siguen y pueden retirarse. Un pedido sin pagar conserva su plazo, sin pasar del nuevo cierre de ventas.
- **Cancelarla.** Se devuelve todo a todos, también a quien no vino, y nadie cobra. Solo se puede si no ha muerto ningún jefe: antes de empezar, o después con un informe de 0 jefes. Con un jefe muerto, la run solo se cierra, con sus devoluciones.

> **Construido en la parte 3:** un retraso de hasta 3 horas cuenta igual si pasa de medianoche, porque el día depende de la zona de quien lo mira. Adelantar la run es siempre un cambio mayor. Con un retraso corto, las ventas que ya estaban cerradas siguen cerradas. Una run con clientes no se mueve a una hora en la que sus ventas ya estarían cerradas: no tendrían tiempo de cancelar. Con el límite sin pasar, un retraso corto lo atrasa lo mismo que la run. Los retrasos cortos se cuentan desde la fecha con la que se fijó el límite, y guardar el formulario por las ventas no la cambia. «I can't come» vale para la fecha en la que se dijo: con un cambio mayor se borra, y el cliente decide otra vez. Un administrador cancela una plaza en cualquier momento antes de empezar, con devolución. Después de empezar, una plaza solo se cancela con su run.

## Los boosters y el líder

- **El líder** lo nombra un administrador, al programar la run o después. Dice con qué clase y especialización va, y ocupa uno de los puestos. Sin líder la run admite apuntados, pero no empieza. Si se cambia, el administrador elige si el anterior se queda como booster. Si el nuevo viene de fuera y no hay puesto libre, el anterior sale. El extra es de quien lidera al cerrar, y tiene que ser uno de los que terminaron: si no lo es, la run no se cierra hasta elegir a otro entre ellos.
- **Apuntarse.** Tiene que estar en el servidor de Discord. Antes lee cuánto dura la run y lo que cobraría como mínimo: con lo vendido hasta ahora, y con el resto de las plazas al precio más barato y sin objetos. Puede corregir lo que puso hasta que le aceptan. No puede quien está suspendido, no tiene el rol de booster o tiene una plaza en esa run. Al revés tampoco: quien está apuntado no compra plaza.
- **Aceptar.** El líder y los administradores aceptan, rechazan, sacan y cambian a uno por otro en un solo paso. El único límite duro es el número de boosters. Los roles y la armadura son un objetivo: un tercer tanque da un aviso, y se puede aceptar. También pueden cambiar la especialización de alguien aceptado, si juega dos.
- **La tabla de la run** es la misma para el líder y para los administradores. Dice roles y armaduras que hay y que faltan, a quién puede no poder invitar el líder, quién ya mató jefes esa semana, qué clientes van con su clase, tipo y objeto, y quién espera.
- **Empezar con menos** no necesita permiso: a las 20:00 hay clientes esperando. El oro se reparte entre los que terminan. Hacen falta al menos dos boosters y una plaza reservada.
- **Después de Start** el líder marca quién falta o se va, y acepta a otro en el mismo paso. Las inscripciones siguen abiertas para eso. La run no se para. En un pedido de grupo sí se para, pero aquí dejaría parados a todos los clientes.
- **Quien ya no puede jugar** (cuenta suspendida o sin el rol) conserva su puesto, la tabla lo dice y la run no empieza con él.

> **Construido en la parte 2,** con estas concreciones:
>
> - Quien fue rechazado no puede volver a apuntarse solo: el líder le puede aceptar. Quien se retiró sí puede volver, al final de la espera.
> - El líder corrige lo suyo también con su puesto, porque un administrador le nombra sin saber su personaje. Al hacerlo ha leído lo que se cobra, y desde entonces el extra y el porcentaje no cambian. Un líder nombrado que ya no lidera también puede escribirlo una vez: si se quedó como booster, su personaje, y si salió, apuntarse.
> - **Cambio del 2026-12-30:** cada uno lee solo lo que cobraría él. El extra del líder y su cantidad los leen el líder de ese momento y los administradores de pedidos y de pagos, en la web y en Discord. A los demás la API no se los da, tampoco con la run cerrada.
> - Con todos los puestos ocupados y sin líder, solo puede liderar uno de los que están. Para nombrar a alguien de fuera hay que sacar antes a alguien.
> - «Como mínimo» cuenta las plazas que quedan al precio más barato que quede de verdad: si ese tipo tiene un máximo, las demás van al siguiente. Con las ventas cerradas solo cuenta lo vendido. Es una estimación, porque un descuento de fidelidad o una devolución la bajan.
> - Apuntarse o entrar en una run que no ha empezado no cambia su versión, para no estropear el formulario que un administrador tiene abierto. Cambiar al líder o lo que juega sí.
> - El canal se abre con el primer aceptado además del líder: solo, no tiene con quién hablar.
> - El aviso de media hora después dice que se puede pulsar **Start**, y que un administrador puede moverla o cancelarla.
> - Un aviso cuya hora ya ha pasado cuando se programa o se mueve la run no se da. Uno que ya no sirve tampoco: nadie recibe un recordatorio de una run que ya empezó.

| Qué pasa | Quién lo lee, una vez en la web y otra en Discord |
|---|---|
| Se nombra a un líder | Él. El anterior lee que está fuera, o quién lidera ahora |
| Aceptado, no elegido, fuera, o juega otra especialización | Él |
| Alguien con puesto no puede venir | El líder. Sin líder, o si el líder está suspendido o ya no es booster, los administradores |
| La run se queda sin líder | Los administradores. Si lo quitó uno de ellos, los demás |
| La run se mueve o se cancela | Todos los que tienen puesto o esperan |
| Discord no deja abrir el canal | Los administradores, una vez hasta que se abra |

Quien lo hace no recibe el aviso de lo que ha hecho. Apuntarse no avisa a nadie: el líder ve cuántos esperan en el menú de su panel, y su página cambia al momento.

| Aviso con hora | A quién |
|---|---|
| 12 horas antes del límite para cancelar | Clientes con plaza |
| En el límite | Administradores: plazas, boosters y qué pueden hacer |
| Al cerrar las ventas, si hay pagos sin comprobar | Administradores |
| 1 hora antes | Clientes con plaza, líder y boosters, que pueden decir **I can't come** |
| 30 minutos después de la hora, si nadie ha pulsado **Start** | Líder y administradores |

Mover la run los pone a cero. Los demás avisos salen en el momento: aceptado, no elegido, fuera, reservada, movida, cancelada y cerrada.

## La noche, el final y las devoluciones

1. **Start.** El líder o un administrador, desde una hora antes. Marca qué boosters han venido. Los pedidos sin pagar se cancelan. Si queda un pago enviado y sin confirmar, **Start** lo dice, sin nombre ni importe, y pregunta antes de seguir. Después ya no consigue plaza: queda en la lista de los administradores para devolverlo.
2. **Report.** El líder escribe jefes muertos y totales, qué clientes faltaron, si se entregó cada objeto pagado y quién terminó. Puede corregirlo hasta que se cierre. Si el líder no lo hace, lo hace un administrador. Cada cliente y cada booster lee entonces su línea, y tiene **This is not right** para avisar.
3. **Close run.** Un administrador lo revisa y cierra. El líder no lo hace solo, porque ahí se decide el oro de ocho clientes y su propio extra.

**Antes de cerrar,** el administrador ve una línea por plaza con lo que se devuelve ya calculado. Puede cambiarlo. Ve también lo que cobraría cada uno, los avisos de **This is not right** y las disputas abiertas. Si aun así se deja fuera a un booster que terminó, se le paga a mano en Booster Payouts y lo pone la plataforma.

| Caso | Se devuelve |
|---|---|
| Todo bien | Nada |
| No se entregó el objeto | Lo que el plus subió el precio |
| Faltaron jefes | De la plaza sin el plus, la parte de los jefes que faltaron |
| El cliente no vino | Nada |

Si el cliente no vino, o no pudo recibir el objeto por su culpa, no se devuelve nada. Si no, las otras dos filas se suman.

**Cómo se devuelve una parte.** El precio del pedido baja. Primero vuelve oro, hasta lo que se pagó con oro. El resto vuelve al saldo: antes al de fidelidad y después al de afiliado. La devolución usa el recibo de hoy. En una plaza completada, lo que se debe al cliente es la diferencia entre lo que pagó y lo que cuesta al final. Una plaza puede tener más de una devolución, de una en una: la siguiente se abre cuando la anterior está confirmada, y todas quedan en `transactions`.

> **Construido en la parte 4,** con estas concreciones:
>
> - Las reglas de la noche están en `services/raid_night.py`, y la web y el bot llaman a las mismas rutas. Lo que se hace con cada plaza sigue en `follow_run`, en su propia operación.
> - Quien ya no puede jugar sale marcado como «no ha venido» en **Start**. Se puede cambiar, pero la run no empieza con él.
> - El líder tiene que estar para empezar. Si no ha venido, un administrador elige antes a otro.
> - Hay una sola versión de la run. Cambia con cada informe, con cada **This is not right**, con cada devolución que decide una disputa, con cada cambio de líder y, desde que empieza, cada vez que alguien entra, sale o se va. Un cierre que lleva una versión anterior se rechaza, y el administrador lo lee otra vez. Un informe también: pagaría a quien se fue y no a su sustituto.
> - Si la run cambia mientras alguien escribe el informe o la cierra en la web, lo que ha escrito se queda y la página le dice que lo mire otra vez. En Discord, **Start** y **Close the run** leen la run al pulsarlos, y después de un rechazo sale la tabla de ahora.
> - **This is not right** vale una vez por informe. Si el líder lo corrige, se puede decir otra vez, y lo que se dijo antes sigue ahí como dicho del informe anterior: puede estar arreglado, o nadie lo ha mirado.
> - Lo que decidió una disputa antes de cerrar cuenta más que el informe. El administrador lee también lo que devolvería el informe solo, por si es más.
> - Una disputa resuelta no se vuelve a abrir. Lo que devuelve lo leen el cliente y los administradores, y no el canal de la disputa, donde están los boosters.
> - Hasta que se cierra la última plaza, lo que cobra un booster sigue siendo una estimación. Desde el informe, solo la lee quien terminó.
> - Si llegó oro de más por una plaza, se devuelve con lo demás, y su cliente lo lee aparte.
> - La nota del líder la leen los administradores, y no los clientes ni los demás boosters.
> - Un administrador no cierra una run que lidera, por la que cobra o en la que tiene una plaza: lo hace otro. El dueño sí puede, porque puede ser el único.
> - Si no pudo recibir el objeto por culpa suya, no se devuelve nada de esa plaza, tampoco por los jefes que faltaron.
> - Los jefes que faltaron se cuentan hacia abajo, en enteros, sobre la plaza sin su plus.
> - Con 0 jefes muertos la run se puede cerrar, y entonces quien no vino no recupera nada, o cancelar, y se devuelve todo a todos.
> - A quien se dejó fuera y terminó se le paga con **Pay them too**, en la página de la run. Recibe la misma parte que los demás, la pone la plataforma, y sale en Booster Payouts como una línea más. Nadie lo decide de sí mismo, salvo el dueño.
> - El precio de una plaza pagada no cambia a mano, y a mano solo se devuelve oro que se pagó de más. Lo demás se decide al cerrar o con una disputa.
> - Varias disputas resueltas antes de cerrar se suman en la misma línea.
> - Una parte de una plaza se devuelve también desde Discord, con `/admin refund`.
> - La plaza no tiene etapas propias ni botones de completar en el panel: empieza y acaba con su run.

## El oro

Cuatro líneas, para cada plaza y siempre con números enteros:

```
base  = precio después de devolver   (booster_pay_base: oro y saldo)
part  = base × boosters_rate_bp // 10000      el 65 %
extra = part × leader_extra_bp // 10000
share = (part − extra) // boosters que terminaron
```

- **Cada booster cobra** `share` de cada plaza. **El líder cobra** `share + extra`.
- **Nunca se paga más que la parte de los boosters.** Se cumple en cada plaza, así que también en la suma. En cada plaza sobra menos de un oro por booster, y se queda en la plataforma.
- **El extra sale de la parte de los boosters.** El 35 % de la plataforma no cambia. De ese 35 % salen lo pagado con saldo y las comisiones de afiliado, como en cualquier pedido.
- **El bote** son las plazas que no se cancelaron, con sus pluses. Incluye lo pagado con saldo y las plazas de quien no vino.

| Cuándo | Qué pasa con el reparto |
|---|---|
| Se cancela una plaza antes de empezar | No está en el bote |
| Se devuelve algo al cerrar | El bote baja, y todos cobran un poco menos |
| Se devuelve algo después de cerrar | Las partes guardadas no cambian, estén pagadas o no. Lo pone la plataforma, y **Return gold** dice cuánto |

**La parte se guarda al cerrar,** y no al empezar como en un pedido de grupo. Hasta entonces no se sabe quién termina ni qué se devuelve. Antes, todas las pantallas dicen «estimado».

**Booster Payouts** enseña una línea por booster y run: «RUN-12 (8 seats)». Es un importe, un código y una entrega. La línea aparece cuando están cerradas todas las plazas, para que nadie pague la mitad. Por detrás usa las reservas y los recibos por pedido de hoy.

> **Construido en la parte 4:** vale lo mismo para las listas del addon, los pagos por correo, los avisos de oro pendiente y las páginas del booster. La API de los pagos da los pedidos de cada línea en `order_ids`, y rechaza que se pague solo una parte de una run. Las cuentas están en `services/raid_pay.py`, y las prueban miles de runs al azar además de las tres columnas del ejemplo.

| Quién ve qué | Cliente | Booster aceptado | Líder | Administrador |
|---|---|---|---|---|
| Lo que paga o cobra él | Sí | Sí | Sí | Todo |
| La parte de los boosters y el extra | No | No | Sí | Sí, los de pedidos y pagos |
| Lo que ha pagado cada cliente | Lo suyo | No | No | Sí |
| Personaje, clase, tipo y objeto de los clientes | Sí, dentro del canal | Sí | Sí | Sí |
| Quién espera respuesta | No | No | Sí | Sí |

En el canal de la run no se escribe nunca un precio ni un pago.

## La web y Discord

| Web | Discord |
|---|---|
| `/raids` y `/raids/:number`, sin iniciar sesión. Se leen otra vez cada 30 segundos. La raid del catálogo lleva ahí | Canal de runs (`RAIDS_CHANNEL_ID`), con un mensaje por run que se actualiza hasta que la run se cierra o se cancela, aunque ya no salga en la lista. `/raids` da la lista |
| Ventana de compra | **Buy a seat**: menús de tipo, objeto, clase y, si la run admite las dos, facción, un formulario para el personaje, y un resumen privado con el precio antes de confirmar |
| Página del pedido y Dashboard: plaza, fecha, límite, **Cancel seat** y resultado. Sin cola, etapas, repetir ni favorito | **My raid**: lo mismo, en privado |
| `/booster/raids` y su página: apuntarse, retirarse y lo que cobra | **Sign up**: enseña en privado lo que cobraría, y pide clase, facción, especialización, personaje, si ya mató jefes y una nota. **I can't come** |
| La tabla de la run, para el líder ahí mismo y para los administradores en `/admin/raids/:number` | **Manage**: aceptar, cambiar, sacar, elegir a otro líder, empezar y contar cómo acabó. Para los administradores, también plazas, líder, fecha, **Give the gold back**, cerrar y cancelar |

Solo en la web, como hoy: la lista de precios, programar o editar una run, enviar una devolución y Booster Payouts.

- **Tickets.** Una plaza sin pagar tiene su ticket de pago, como hoy. Al reservarse se cierra, y el cliente entra en `raid-12`.
- **El canal de la run** se abre con el primer booster aceptado o la primera plaza reservada. Están el líder, los boosters aceptados, los clientes con plaza y los administradores. Un cliente que no está en el servidor no se pierde nada: su página dice la hora, quién lidera y qué personaje le invita, y entra en el canal si entra en el servidor. Quien sale de la run sale del canal. También quien ya no puede jugar, porque suspendieron su cuenta o perdió el rol: vuelve a entrar si lo recupera, y mientras tanto conserva su puesto y el líder decide. Se borra 24 horas después de cerrarla o cancelarla.
- **Un mensaje fijo** en el canal, con los boosters por rol y los clientes, escrito en líneas como el de los equipos: así caben 40 personas. Los menús de más de 25 van por páginas, que es el límite de Discord. En el canal también está escrito quién se queda cada cosa.
- **Cómo se mantienen iguales.** Los dos lados llaman a las mismas funciones. El bot lee la run entera de la API y pinta lo que hay (`sync_run`), con un repaso cada 15 segundos, como con los equipos. Los botones llevan el número de la run y funcionan después de reiniciar el bot.
- **El canal de la run se abre en la categoría del canal de runs,** así que no hace falta otro ajuste. Se llama `raid-12`. Si Discord no lo permite, los administradores lo leen una vez y se vuelve a intentar cada 10 minutos.
- **La hora de un aviso** se guarda como la escribe Discord (`<t:…:f>`). La web la enseña en la hora de quien lee, y el móvil en UTC.
- **Cada aviso se escribe una vez** en `notifications`. La web lo enseña en la campana y como push. El bot envía el mismo texto en privado y lo marca, así que se dice una vez en cada lado aunque el bot estuviera apagado. Los de los administradores van a su canal, también una vez y también después (`admin_notices`).
- **En vivo.** El mensaje `raid_update` lleva solo el número de la run, a quien está en ella o espera, a quien acaba de salir y a los administradores.

## Después de la run

- **Reseñas.** Una por cliente que vino. Cuenta para todos los boosters que terminaron, con la regla de hoy.
- **Disputas.** Una por plaza. Hasta que se cierra la run, la atienden los administradores. Después nombra al líder y la lee el equipo, como hoy. En una plaza, resolver la disputa con devolución es lo que la fija: antes de cerrar rellena su línea de **Close run**, y después abre **Return gold**, con el mismo recibo. «Todo» es el oro y también el saldo.
- **Cifras.** Para un booster, una run es un trabajo terminado y no ocho. Se cuenta así en pedidos completados, clasificación e insignias, con el oro de todas las plazas. No toca su tasa de aceptación ni su tiempo de respuesta. En las ventas, cada plaza es una venta.
- **El equipo se entera una vez** de que la run ha terminado, y no una por plaza.
- **Addon.** `/roster-export`, `/order-export` y `/whisper-export` aceptan `RUN-12`: usan a los aceptados, con el personaje con el que se apuntaron. `/payout-export` paga a quien terminó, en su personaje de cobro, como hoy. El addon aprende a leer varios clientes y a convertir el grupo en raid.

> **Construido en la parte 4:** `/roster-export RUN-12` lleva a los aceptados y también a los clientes, porque el líder los invita a todos. El addon 1.2.0 invita a los que caben en un grupo, lo convierte en raid en cuanto entra alguien y sigue con los demás. En una disputa, el equipo de la run la lee sin lo que pagó el cliente. Para un booster una run cuenta como un trabajo terminado, y en las ventas cada plaza es una venta.

> **Construido en la parte 5,** con estas concreciones:
>
> - `/order-export RUN-12` invita a todos, primero a los boosters, y escribe a cada cliente que la run está a punto de empezar. `/whisper-export RUN-12` solo escribe a los clientes. Se pueden pedir a la vez pedidos y runs, y cada cliente lee lo suyo. De una run que terminó o se canceló no se invita a nadie: la respuesta lo dice.
> - El addon 1.3.0 lee varios clientes. Uno anterior lee solo el primero. El texto de una run entera cabe también en su ventana pequeña, y los nombres con acentos llegan como son.
> - `/payout-export RUN-12` abre de una vez los pagos de quienes terminaron, cada uno con todas sus plazas y en el personaje que eligió para cobrar. Dice a quién deja fuera y por qué, y si alguna de esas cuentas está suspendida, como en Booster Payouts. El pedido de una plaza suelta no se paga: dice que se escriba su run.
> - `/help` explica los botones de las runs, que no son comandos, y la guía tiene una tabla con quién hace qué desde que se programa hasta el último pago.
> - Cuando cambia una plaza, la página abierta del líder y de los boosters también lo enseña al momento.
> - Una demo nueva empieza con una run a medio llenar, `RUN-1`, y con las personas que hacen falta para llenar otra.
> - La run de 8 clientes y 20 boosters se juega entera en dos pruebas con la API real: una entre la web y Discord (`check_whole_run`), con la segunda columna del ejemplo, y otra en el navegador (`raid-run.spec.ts`), con la tercera.

## En qué orden se construye

Hasta terminar la parte 4 las plazas no se vendieron. Así nadie pagaba por algo que todavía no se podía terminar, y los boosters ya podían apuntarse de verdad desde la parte 2. Con la parte 4 se venden. Una run solo existe si un administrador la programa, así que el resto de la app no cambia.

| Parte | Qué incluye | Qué se prueba |
|---|---|---|
| **1. Precios y calendario** | Clases y especializaciones, lista de precios, programar, copiar, mover y cancelar una run vacía | Las 40 especializaciones. Tamaños y regiones. Qué deja de poder cambiarse y cuándo. Que ninguna de las vías que crean pedidos vende una raid. Que el catálogo de la web, `/services`, `/order`, `/schedule`, las dos exportaciones de precios y la API de socios enseñan «desde» |
| **2. Boosters** | Apuntarse, líder, tabla, avisos, canal y mensajes de Discord | Dos aceptados a la vez para el último puesto. Cambiar a uno por otro. Cada aviso una vez, con el bot apagado y encendido. 40 personas en el mensaje. Cada acción, igual desde la web y desde Discord |
| **3. Plazas** | Páginas públicas, compra en los dos lados, reserva, límite, **Give the gold back**, mover y cancelar con clientes | Con conexiones reales: última plaza, mismo objeto, cancelar contra empezar, confirmar contra cancelar la run. El saldo vuelve una vez. Una caída a mitad. Una plaza pagada no llega a ninguna cola |
| **4. La noche y el oro** | Start, sustitutos, Report, Close, devolver una parte, disputas, Booster Payouts, reseñas y cifras. `/roster-export` con la run y el addon que la invita. Se abre la venta | Las tres columnas del ejemplo. Con miles de precios, descuentos y devoluciones al azar, nunca se paga más que la parte. Cerrar dos veces, y cerrar con un informe que ya cambió. Dos devoluciones en una plaza. Una devolución pagada en parte con saldo. Un booster no lee lo que pagó un cliente. Una run cuenta como un trabajo |
| **5. Alrededor** | Las demás exportaciones y la guía de comandos | Una run con 8 clientes y 20 boosters, de programarla al último pago, por los dos lados |

Van primero los boosters porque ahí no se mueve oro. El canal y los avisos quedan probados antes de que nadie pague.

### Fuera de esta versión

- Seguir la misma run otra noche. Se cierra con la devolución de los jefes que faltaron y se programa otra.
- Comprar dos plazas en la misma run.
- Avisar de que alguien está apuntado a dos runs a la vez o de que ya faltó a otras.
- Pasar una plaza de una run a otra. El cliente cancela y compra otra vez.
- Volver a vender la plaza de quien avisa tarde de que no viene.
- Apuntar qué jefes vio cada persona.
- Elegir más de un objeto, o apuntarse con varios personajes.
- Lista de espera para clientes, y runs que se repiten solas.
