# Un anunciante cobra el oro de su cliente: diseño

**Fecha:** 29 de diciembre de 2026
**Estado:** aprobado por el dueño. Construida la parte 1: el oro, la API y la web. El formulario que da el permiso sigue cerrado (`ADVERTISERS_CAN_COLLECT`, en `services/collected_orders.py`) hasta que la parte 2 enseñe estos pedidos a Discord. Mientras tanto ningún anunciante cobra.

## La regla

1. Solo los administradores y los anunciantes cobran oro de los clientes. Nunca los boosters.
2. El anunciante dice quién cobra al reservar el pedido. Solo puede decir «yo» quien tiene el permiso de un administrador.
3. Entrega a un administrador todo el oro menos su comisión, con un intercambio o por el correo del juego. El pedido empieza cuando un administrador lo tiene.
4. Si el pedido se cancela después, el cliente lo recupera todo y el anunciante devuelve la comisión que se quedó: se le descuenta de las siguientes o la entrega.
5. Una vez al día se recuerda a los administradores, con mención, quién espera su oro desde hace más de 24 horas y qué anunciantes no han entregado el de sus clientes.

Decidido también por el dueño: si un anunciante desaparece con el oro, un administrador de los pagos decide cada vez si la plataforma lo devuelve, con un motivo que oyen los demás. Y el anunciante tiene 24 horas para entregarlo. Si va tarde no cobra pedidos nuevos, y los suyos que nadie ha pagado pasan a un administrador. Si debe oro, tampoco cobra pedidos nuevos.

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

Lo que un administrador puede decir además, siempre con motivo: que se pagó al anunciante, que la entrega no llegó, que nadie pagó, que la plataforma devuelve el oro de un pedido cancelado, o que lo apuntado fue un error. Nadie decide sobre sus propios pedidos. Mientras el anunciante tiene el oro no se confirma el pedido a mano, no cambia el precio y no se reembolsa una parte.

## Las cuentas

```
saldo = comisiones de los pedidos completados - pagos confirmados        por pagar = saldo si es positivo        debe = saldo si es negativo
```

La deuda no se guarda: es la misma suma por debajo de cero, y el siguiente pago la descuenta solo. Lo que se quedó de un pedido cuenta cuando ese pedido se completa o se cancela; antes es el mismo oro que la comisión que va a ganar. Lo que devuelve es un pago negativo.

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

Las demás, con cada paso, están en `backend/tests/test_advertiser_collects.py`. Dos cifras cambian para lo que ya había: el oro neto de Transactions descuenta los pagos a los anunciantes, y quien cobró más de lo que acabó ganando aparece como que lo debe.

## Quién lee qué

- **El cliente** lee a quién paga, quién tiene su oro y hasta cuándo. Nunca la comisión.
- **El anunciante** lee cuánto cobrar, cuánto quedarse, cuánto entregar, a quién, con qué código y hasta cuándo, y lo que debe en total. El código, solo de los pedidos que cobra.
- **El booster** no lee nada de esto: solo que el pedido empieza cuando un administrador tiene su oro.
- **El administrador de los pagos** lo hace todo en Advertiser Pays, sección «Gold With Advertisers», sin necesitar la página del pedido.

Quién oye qué está en la tabla A4 de `2026-12-26-coherencia-bot-design.md`. En el registro de auditoría hay dos acciones nuevas, `hand_over` y `gold_paid_back`, sin el código del pago.

## Qué queda fuera

- Dar el permiso, las respuestas del administrador y apuntar lo que devuelven: solo en la web.
- Una sola entrega, o un solo código, para varios pedidos: cada pedido se apunta en su línea.
- Que el cliente pague al anunciante por partes: un pedido se cobra entero.
- Cobrar los pedidos de un socio, de un archivo, de un administrador o de un cliente, y las plazas de las raids.
- El addon: la entrega por correo se escribe a mano.
