# Estado del trabajo y siguientes pasos (2026-12-27)

Todo está en `codex/entorno-local-aislado`. No hay PR hacia `main`. El detalle de cada punto está en `docs/superpowers/specs/2026-12-26-coherencia-bot-design.md` y en el historial de la rama.

## Hecho en este bloque

- **Roll sincronizado entre web y Discord**, comprobado dos veces en el servidor real con InfinityBOT: `WOW-0023` (tiradas desde los dos sitios, cierre, privado, aceptación y ticket) y `WOW-0024` (botones de rol, rechazo, oferta nueva y aceptación en la web).
- **Rol con un clic** (Tank, Healer, Melee DPS, Ranged DPS) en la web y en Discord, guardado y visible.
- **`/admin assign`** registra la participación como la web.
- **Plazo de pago en el backend**: 24 horas desde que se puede pagar. `/schedule`: hasta la hora reservada, con un máximo de 60 días.
- **Avisos emergentes** en la web, solo para quien le conciernen. Una sola conexión en vivo por página, y el cierre por inactividad funciona.
- **Pedidos nuevos**: se avisa a los administradores de todas las vías. **Alertas SLA**: una cada 4 horas, y desde que se paga.
- **«Custom Order» de Discord** crea pedidos.
- **Datos privados**: cada persona recibe solo los suyos en el detalle del pedido.
- **Ofertas**: el precio que se ve en la web es el que se cobra.
- **Pago con saldo**: los boosters cobran sobre el precio completo, y un pedido cubierto entero se confirma solo.

La demo local tiene la versión de los botones de rol (`7e32771`). **Falta actualizarla** con los datos privados, las ofertas y el pago con saldo.

## Siguiente, en este orden

1. Tres protecciones de precios y ofertas que señaló la revisión de seguridad (encargo `price-guards`).
2. Importación de pedidos por CSV (`csv-import`).
3. Pedidos de grupo, en cuatro partes (`team-1-setup` a `team-4-money`). La revisión confirmó 54 fallos; el camino normal funciona.
4. Diseño de las runs de raid. Se enseña antes de construir nada.

Los encargos, la revisión de los grupos y los scripts están fuera del repositorio, en `work/claude-estado/`.

## Decisiones tomadas sobre los grupos

- Un servicio puede fijar los roles que necesita (opcional). El líder ocupa plaza con el rol de su tirada. Hasta 40 boosters.
- Invitan el líder y los administradores, desde la web y desde Discord: privado con Accept y Decline, y acceso al ticket al aceptar. Los boosters tienen que estar en el servidor.
- Si el líder no puede seguir, un administrador elige a otro. Quien se va a mitad no cobra, y su parte es para quien le sustituye.
- Si el grupo no se llena en 60 minutos, se avisa al líder y a los administradores: más tiempo, otro líder o empezar con menos. El oro se reparte entre los que juegan, a partes iguales.
- La reseña cuenta para todo el grupo. Las etapas las avanzan el líder y los administradores; las capturas las sube cualquiera del grupo.
- En un pack cuenta el grupo más grande.

## Pendiente de decidir

1. **Crear o editar una oferta desde el panel falla** por el formato de las fechas. Recomendado: arreglarlo.
2. **Discord, los colaboradores y `/macro-export` no aplican las ofertas.** Recomendado: que las apliquen.
3. **Descuento por fidelidad con saldo:** hoy se aplica sobre lo que queda después del saldo, así que el pago al booster cambia un poco según el saldo usado (con un 5 % y un precio de 100.000: 95.000 sin saldo, 97.000 con 40.000 de saldo). Recomendado: aplicarlo sobre el precio entero.
4. **Comisiones de anunciantes y referidos:** se calculan sobre el precio ya descontado el saldo. Sin cambios hasta que se decida.
5. Sin respuesta desde antes: rangos de `/profile`, si `/admin complete` borra el ticket, permisos y registro de los comandos de administración (R9, R10), que `/admin assign` da el rol de booster a cualquiera (R1) y la recompensa por referido que no se paga.

## Preguntas para diseñar las raids

Una raid necesita varios clientes en la misma run para ser rentable. La propuesta es una **run** con fecha, plazas de cliente (cada una con su pedido y su pago) y un equipo común de boosters.

1. ¿Cómo nace una run? Recomendado: un administrador la programa con fecha y plazas, y los clientes compran sitio.
2. ¿Cómo se decide cuántos boosters van: lo fija el administrador, o hay una regla como «30 jugadores menos los clientes»?
3. ¿Cómo se cobra el loot? Hace falta un ejemplo real con precios. Es la más importante.
4. ¿Cómo se eligen los boosters? Recomendado: se apuntan con su rol y el líder de la raid confirma.
5. ¿Cobran todos igual, o el líder se lleva un extra?
6. Si no se llena de clientes, ¿se aplaza, se cancela con devolución o se hace igual? Recomendado: lo decide un administrador.
