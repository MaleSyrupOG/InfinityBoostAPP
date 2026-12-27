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
- **Protecciones de precios**: cantidades, opciones y límites de las ofertas se comprueban en el servidor, y cancelar devuelve el uso de la oferta.
- **Importación de pedidos por CSV**: crea los pedidos, acepta los archivos de Excel y dice qué corregir en cada fila.
- **Ofertas en todas partes**: se crean y editan desde el panel en hora local, y Discord y los colaboradores enseñan y cobran el precio rebajado. El backend calcula siempre el precio.
- **Descuento de fidelidad sobre el precio entero**, antes del saldo.
- **Packs**: solo se venden como los enseña el catálogo, y se lee dónde no están disponibles.
- **Grupos, parte 1 de 4**: cada servicio decide cuántos boosters necesita (hasta 40) y qué roles, y todos los pedidos lo respetan, vengan de donde vengan. Un administrador puede corregirlo antes del roll.
- **Grupos, parte 2 de 4, invitar**: aviso en la web y privado en Discord, con el resultado de cada mensaje a la vista. El líder y los administradores invitan y quitan desde los dos sitios.
- **Grupos, parte 3 de 4, recuperarse**: otro líder, sustituir a alguien después de empezar, más tiempo o empezar con menos. Cancelar cierra el equipo y se avisa a todos.
- **Fidelidad en Discord** igual que en la web, **packs limitados** con las reglas de las ofertas, **CSV** que rechaza columnas desconocidas, y **«Save as Favorite»** y las solicitudes de booster, que ya funcionan.
- **Nombres del juego**: cualquier vía acepta los nombres reales, con acentos y en otros alfabetos, y rechaza los que no pueden existir.
- **Un pack se llama siempre por su nombre**, en la web, en Discord y en los avisos.
- **Instalación desde cero**: cada migración va en su propia transacción.
- **Formularios**: ninguno pierde ni esconde lo que ya estaba guardado, y lo que no cabe o falta se rechaza diciendo el campo. Las solicitudes de anunciante hechas en Discord llegan a su canal.
- **Grupos, parte 4 de 4, pagar**: `/payout-export` exporta lo que Booster Pays debe, el pago de cada uno es privado en el ticket del equipo, la reseña cuenta para todos los que terminaron, y la disputa la lee el equipo entero. Con esto los pedidos de grupo quedan completos.

La demo local se actualiza al terminar cada bloque.

## Siguiente, en este orden

1. Tickets y capturas (`tickets-screenshots`): el silencio no cierra nunca el ticket de un pedido, lo cierra su estado; solo caducan los de soporte. Las capturas de los boosters llegan al ticket del pedido, y `/booster progress` admite una imagen que también sale en la web.
2. Pagar con saldo desde Discord, con el mismo saldo de la web (`discord-balance`).
3. Cabos sueltos que han salido en las revisiones (`loose-ends`).
4. Diseño de las runs de raid. Se enseña antes de construir nada.
5. Revisión completa de los paneles de administración, boosters y anunciantes: quitar lo repetido o innecesario y dejar la app coherente también a nivel visual. La lista se enseña antes de quitar o mover nada.
6. Otra prueba en el servidor real de Discord con todo lo nuevo.
7. Preparar la vuelta a producción, cuando todo lo anterior esté terminado.

Los encargos, la revisión de los grupos y los scripts están fuera del repositorio, en `work/claude-estado/`.

## Decisiones tomadas sobre los grupos

- Un servicio puede fijar los roles que necesita (opcional). El líder ocupa plaza con el rol de su tirada. Hasta 40 boosters.
- Invitan el líder y los administradores, desde la web y desde Discord: privado con Accept y Decline, y acceso al ticket al aceptar. Los boosters tienen que estar en el servidor.
- Si el líder no puede seguir, un administrador elige a otro. Quien se va a mitad no cobra, y su parte es para quien le sustituye.
- Si el grupo no se llena en 60 minutos, se avisa al líder y a los administradores: más tiempo, otro líder o empezar con menos. El oro se reparte entre los que juegan, a partes iguales.
- La reseña cuenta para todo el grupo. Las etapas las avanzan el líder y los administradores; las capturas las sube cualquiera del grupo.
- En un pack cuenta el grupo más grande.

## Pendiente de decidir

1. **Comisiones de anunciantes y referidos:** se calculan sobre el precio ya descontado el saldo. Sin cambios hasta que se decida.
2. Sin respuesta desde antes: rangos de `/profile`, permisos y registro de los comandos de administración (R9, R10), que `/admin assign` da el rol de booster a cualquiera (R1) y la recompensa por referido que no se paga.
3. **Borrar un servicio con pedidos terminados:** hoy se puede, y esos pedidos pierden su nombre. Un pack ya no se puede borrar si se vendió: se desactiva.

## Preguntas para diseñar las raids

Una raid necesita varios clientes en la misma run para ser rentable. La propuesta es una **run** con fecha, plazas de cliente (cada una con su pedido y su pago) y un equipo común de boosters.

1. ¿Cómo nace una run? Recomendado: un administrador la programa con fecha y plazas, y los clientes compran sitio.
2. ¿Cómo se decide cuántos boosters van: lo fija el administrador, o hay una regla como «30 jugadores menos los clientes»?
3. ¿Cómo se cobra el loot? Hace falta un ejemplo real con precios. Es la más importante.
4. ¿Cómo se eligen los boosters? Recomendado: se apuntan con su rol y el líder de la raid confirma.
5. ¿Cobran todos igual, o el líder se lleva un extra?
6. Si no se llena de clientes, ¿se aplaza, se cancela con devolución o se hace igual? Recomendado: lo decide un administrador.
