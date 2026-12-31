# Un anunciante cobra el oro de su cliente: diseño

**Fecha:** 29 de diciembre de 2026
**Estado:** aprobado por el dueño y construido entero, en la web y en Discord. El permiso ya se puede dar: el formulario está en Gold Receivers.

## La regla

1. Solo los administradores y los anunciantes cobran oro de los clientes. Nunca los boosters.
2. El anunciante dice quién cobra al reservar el pedido. Solo puede decir «yo» quien tiene el permiso de un administrador.
3. Entrega a un administrador todo el oro menos su comisión, con un intercambio o por el correo del juego. El pedido empieza cuando un administrador lo tiene.
4. Si el pedido se cancela después, el cliente lo recupera todo y el anunciante devuelve la comisión que se quedó: se le descuenta de las siguientes o la entrega.
5. Una vez al día se recuerda a los administradores, con mención, quién espera su oro desde hace más de 24 horas y qué anunciantes no han entregado el de sus clientes.

Decidido también por el dueño: si un anunciante desaparece con el oro, un administrador de los pagos decide cada vez si la plataforma lo devuelve, con un motivo que oyen los demás. Y el anunciante tiene 24 horas para entregarlo. Si va tarde no cobra pedidos nuevos, y los suyos que nadie ha pagado pasan a un administrador. Va tarde hasta que un administrador apunta el oro: decir después de las 24 horas que lo entregó no lo cambia. Si debe oro, tampoco cobra pedidos nuevos.

| Palabra | Qué es | En la web |
|---|---|---|
| pedido cobrado | lo cobra su anunciante | *collected order* |
| entregar | el oro del cliente pasa del anunciante a un administrador, también en un pedido cancelado | *hand over* |
| quedarse | la comisión que el anunciante toma de ese oro | *keep* |
| deber, devolver | lo que el anunciante debe a la plataforma, y cómo lo paga | *owe*, *pay back* |
| reembolso | el oro vuelve de un administrador al cliente, como siempre | *refund* |

## Quién puede cobrar

Un administrador de los pagos añade en Gold Receivers un personaje del anunciante para una región y una facción. Ese personaje es el permiso. Hace falta además el rol de anunciante en la web, no estar suspendido, no gestionar los pagos (nadie se entrega oro a sí mismo) y no ir tarde. Ningún pedido normal enseña un personaje de un anunciante, y uno que todavía espera su precio lo cobra siempre un administrador.

Quien deja de cumplirlo no vuelve a salir como quien cobra: sus pedidos sin pagar pasan a un administrador en menos de un minuto, con todo el plazo para pagarlos y su comisión intacta. Si el cliente ya le había pagado sin decirlo, los dos pueden decirlo después, y el pedido vuelve a ser cobrado. Los pedidos cuyo oro ya tiene siguen siendo suyos hasta que los entrega.

## El camino del oro

| Estado | Cómo se llega | Qué lo mueve |
|---|---|---|
| Por cobrar | se reserva | el cliente o el anunciante dicen que se pagó. El plazo lo cancela, como siempre |
| Por entregar | uno de los dos lo dice, o llega una parte | el anunciante dice que lo entregó, o un administrador lo apunta o lo cierra. El reloj no lo cancela |
| Entregado | lo dice el anunciante | un administrador lo encuentra y lo apunta, o dice que no llegó |
| Recibido | ha llegado todo menos la comisión | sigue como cualquier pedido; si se cancela, su reembolso |
| Cerrado | cancelado, y el anunciante no tiene oro suyo | nada, o alguien dice que se pagó |
| Pasado a un administrador | el anunciante ya no puede cobrarlo | sigue como un pedido normal |

La palabra del cliente o del anunciante no apunta oro: solo lo hace el administrador que lo tiene, y dice quién se lo dio. Cuando falta como mucho la comisión, lo que falta es lo que el anunciante se quedó. Se apunta como pagado y como un pago que ya tiene, así que las demás cuentas de un pedido valen aquí sin cambiarlas.

Lo que un administrador puede decir además, siempre con motivo: que se pagó al anunciante, que la entrega no llegó, que nadie pagó, que la plataforma devuelve el oro de un pedido cancelado, o que lo apuntado fue un error. Nadie decide sobre sus propios pedidos, ni como anunciante ni como cliente, salvo el dueño. Mientras el anunciante tiene el oro no se confirma el pedido a mano, no cambia el precio y no se reembolsa una parte.

## Las cuentas

```
saldo = comisiones de los pedidos completados - pagos confirmados        por pagar = saldo si es positivo        debe = saldo si es negativo
```

La deuda no se guarda: es la misma suma por debajo de cero, y el siguiente pago la descuenta solo. Lo que se quedó de un pedido cuenta cuando ese pedido se completa o se cancela; antes es el mismo oro que la comisión que va a ganar.

Lo que devuelve es un pago negativo. Primero paga lo que debe. Lo que sobra es lo que se había quedado de los pedidos que siguen, desde el más antiguo: queda apuntado de qué pedido es, y vuelve a ser su comisión cuando ese pedido se completa, no antes. El resto ya se le debe. Si se deshace la entrega de la que se lo había quedado y no se lo vuelve a quedar, se le debe cuando ese pedido acaba, aunque no tenga ninguna comisión: el aviso diario lo dice aparte, como oro que devolvió. Por eso la web, `/ad-earnings`, Advertiser Pays, el aviso diario y el máximo de un pago dicen siempre lo mismo.

Ana compra y Bruno es su anunciante, con el 20 %. El precio es 100.000g, y 65.000g son de los boosters.

| Caso | Se apunta | Al final |
|---|---|---|
| Entrega 80.000 | 80.000 + 20.000 que se quedó | nada por pagar; a la plataforma le quedan 15.000 |
| En dos partes, 50.000 y 30.000 | tras la primera el pedido espera otros 30.000 | igual |
| Entrega 90.000 | 90.000 + 10.000 | se le pagan los otros 10.000 al completarse |
| Entrega 100.000 | 100.000 | se le pagan 20.000, como siempre |
| Cancelado después de entregar | reembolso de 100.000 | debe 20.000 |
| Después completa otro de 150.000 | | la deuda sale de esa comisión: se le pagan 10.000 |
| Cancelado con el oro en sus manos, y entrega 100.000 | 100.000 y su reembolso | no debe nada |
| No lo entrega, y la plataforma lo devuelve | reembolso de 100.000 | debe 100.000 |
| Se devuelven 30.000 de un pedido completado | | su comisión baja a 14.000: debe 6.000 |
| Entrega 80.000 y luego los otros 20.000, con el pedido en marcha | 80.000 + 20.000 que se quedó, y -20.000 de ese pedido | nada por pagar hasta que se completa; entonces, 20.000 |

Las demás, con cada paso, están en `backend/tests/test_advertiser_collects.py`. Dos cifras cambian para lo que ya había: el oro neto de Transactions descuenta los pagos a los anunciantes, y quien cobró más de lo que acabó ganando aparece como que lo debe.

## Quién lee qué

- **El cliente** lee a quién paga, quién tiene su oro y hasta cuándo. Nunca la comisión.
- **El anunciante** lee cuánto cobrar, cuánto quedarse, cuánto entregar, a quién, con qué código y hasta cuándo, y lo que debe en total. El código, solo de los pedidos que cobra.
- **El booster** no lee nada de esto: solo que el pedido empieza cuando un administrador tiene su oro.
- **El administrador de los pagos** lo hace todo en Advertiser Pays, sección «Gold With Advertisers», sin necesitar la página del pedido.

## En Discord

Dice lo mismo que la web y con las mismas palabras: `bot/paid_to_advertiser.py` es lo que lee el cliente y `bot/hand_over.py` lo que lee el anunciante.

| Quién | Dónde |
|---|---|
| Cliente | El ticket de pago nombra al personaje que recibe el oro y no llama a los administradores, que aún no tienen nada que hacer. Cuando se dice que se pagó, el pedido pasa a un administrador o nadie había pagado, el ticket lo escribe. Que ahora cobra un administrador lo mira también el bot cada minuto, por si estaba apagado cuando se lo dijeron. El botón «I Had Already Paid» está en ese mensaje y en el privado de una cancelación, y funciona tras un reinicio. `/my-status` dice dónde está el oro |
| Anunciante | `/book-order` con `collect`, `/hand-over` con sus dos botones, y lo que tiene y debe en `/my-ad-orders` y `/ad-earnings`. `/hand-over` no pide rol, porque lo puede perder con el oro en sus manos |
| Administrador de los pagos | `/admin confirm` pregunta quién dio el oro (o se dice con `given_by`). `/admin refund` espera a que esté todo. `/admin payments` y `/admin cancel` dicen lo que se quedó, y la segunda solo a quien cancela |
| Booster | Payment Info solo dice que se pagó y que empieza cuando un administrador tiene el oro |

Quién oye qué está en la tabla A4 de `2026-12-26-coherencia-bot-design.md`. En el registro de auditoría hay dos acciones nuevas, `hand_over` y `gold_paid_back`, sin el código del pago.

## Con el addon

Todo se puede hacer a mano. Con el addon del juego, el oro de una lista se envía por correo y lo que se envió se apunta de una vez. Vale para lo que entrega un anunciante y para los pagos que abre un administrador.

| Código | Quién lo hace | Qué dice |
|---|---|---|
| `[IBGold:1]` | la web o Discord | un correo por fila: para quién, cuánto y con qué asunto. De un pedido, su código; de un pago, sus pedidos |
| `[IBSent:1]` | el addon de quien envió | qué correos salieron. Al pegarlo, cada uno hace lo mismo que su botón: «I Handed It Over» o «Mark as Sent» |
| `[IBArrived:1]` | el addon de un administrador | qué correos con el código de un pedido llegaron a su buzón |

- **Un código no prueba nada.** El addon está en el ordenador de quien lo usa. El de un anunciante dice que lo entregó, y nada más: el pedido empieza cuando un administrador apunta el oro. El de un administrador rellena el formulario que ya podía rellenar.
- **Ningún oro sale dos veces.** Una fila se conoce por su identificador en todos los personajes de la cuenta. Si el juego no contesta, lo dice el dinero del personaje, y si no, la persona. Un pago se abre antes de enviar su oro, y solo está en la lista de quien lo abrió. Si su código caduca mientras tanto, recibe otro y no vuelve a la cola. Si alguien había abierto otro pago para lo mismo, se cancela, y quien lo abrió oye que no lo envíe.
- **Lo que llegó no se apunta al pegarlo.** Se enseña qué haría cada correo, y el administrador elige. El mismo correo no se apunta dos veces: se guarda quién lo envió y cuándo llegó, y uno que se parece a otro sale sin marcar.
- **Nadie se paga a sí mismo**, ni como booster ni como anunciante, a mano, en Booster Pays, en Advertiser Pays o con el addon: lo hace otro administrador. El dueño sí puede, porque puede ser el único.
- **Nadie apunta el oro de su propio pedido**, como cliente ni como anunciante, con ninguna de las formas de hacerlo: es la misma regla para los correos, los formularios y los comandos.

El formato está en `backend/app/services/addon_codes.py`. `backend/tests/test_addon.py` ejecuta los archivos reales del addon con una copia pequeña del juego, y `test_addon_and_api.py` lleva los códigos de la API al addon y de vuelta. Lo que el juego real hace con un correo se ha leído, no visto: está al principio de `IBMailSender.lua`.

## Qué queda fuera

- Dar el permiso, las respuestas del administrador y apuntar lo que devuelven: solo en la web.
- Una sola entrega para varios pedidos: cada pedido es un correo, y se apunta en su línea.
- Que el cliente pague al anunciante por partes: un pedido se cobra entero.
- Cobrar los pedidos de un socio, de un archivo, de un administrador o de un cliente, y las plazas de las raids.
- El addon no saca el oro del correo, no devuelve nada y no lee los intercambios.
