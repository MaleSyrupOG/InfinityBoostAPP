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
- **Grupos, parte 4 de 4, pagar**: `/payout-export` exporta lo que Booster Payouts debe, el pago de cada uno es privado en el ticket del equipo, la reseña cuenta para todos los que terminaron, y la disputa la lee el equipo entero. Con esto los pedidos de grupo quedan completos.
- **Tickets**: el de un pedido acaba cuando acaba el pedido, y nunca por estar callado. Solo caducan los de soporte, y no mientras alguien espera respuesta.
- **Capturas**: la imagen que sube un booster llega al ticket del pedido y se ve en la web, en directo. `/booster progress` admite una imagen, que sale en los dos sitios.
- **Pagar con saldo desde Discord**, con el mismo saldo de la web y la misma cuenta.
- **Comisiones de los anunciantes**: 15, 20, 25, 30 y 32 %, leídas de una sola tabla en la web, en el panel, en las estadísticas y en Discord. Un pedido conserva la que guardó. El nivel lo deciden los pedidos completados en 30 días, y todas las páginas lo dicen así; Diamond lo da un administrador.
- **Página «Rates & Rewards»** en el panel, para quien tiene `MANAGE_TIERS`: tarifas de los anunciantes, con lo que queda para la plataforma, niveles de fidelidad e hitos. Dice qué cambia antes de guardar, no deja pisar lo que otro acaba de guardar y queda en el registro.
- **Quién cobra por traer a un cliente**: el pedido que reserva un anunciante paga a los boosters, como siempre, y al anunciante, y a nadie más. El afiliado y el amigo que trajeron antes a ese cliente cobran por los pedidos que hace él.
- **Afiliados**: suben a cualquier nivel superior y nunca bajan.
- **Recompensa por traer a un amigo**: se paga a los dos al completarse el primer pedido que el amigo hace por su cuenta, como saldo. El de un anunciante no gasta el código, y un código usado antes de esta regla conserva lo que decía. Los números se cambian o se apagan en «Rates & Rewards» y no rompen ninguna promesa. El código se ve y se usa en Discord, en el panel del cliente y en la ventana de pedido, y con su enlace el amigo no escribe nada.
- **Comandos de administración en Discord**: cada uno pide el permiso de su botón en la web y deja el nombre de quien lo usa. `/admin assign` ya no hace booster a nadie, y `/admin cancel` respeta las notas. **`/profile`** enseña el nivel de la web.
- **Quién oye qué**: cada suceso de un pedido o de un pago se dice una vez, después de guardarlo y con las mismas palabras lo haga quien lo haga, en la web, en Discord y por correo. La tabla está en la lista de coherencia y una prueba la recorre. Los administradores se enteran cuando un cliente dice que ha pagado, y un booster puede decir desde Discord que un importe está mal.
- **Las mismas acciones en los dos sitios**: dar un pedido a un booster, o cambiarlo, es una sola función. Si está pagado, empieza en el acto, y tiene un solo ticket, con su cliente, su booster y los administradores. El booster termina su pedido también desde Discord, cancelar en la web admite un motivo, y el rol de administrador se da solo en el servidor.
- **A quién se paga**: los administradores de pagos escriben qué personajes reciben el oro, por región y facción («Gold Receivers»). El cliente lee el mismo personaje y los mismos pasos en su página y en su ticket, y cada pedido conserva el que enseñó.
- **Las mismas palabras, colores, iconos y horas** en la web y en Discord, con pruebas que comparan las dos tablas. `/order`, `/schedule` y «Custom Order» preguntan la región y la facción. Las cifras de los administradores cuentan todos los pedidos, y una página que no puede cargar lo dice.
- **Un solo ajuste para la invitación de Discord** (`DISCORD_INVITE_URL`), para la web y el bot.
- **El oro, contado una vez**: un pedido entra en un solo pago a su anunciante y nadie recibe más de lo que ganó. Lo que gana la plataforma descuenta también afiliados, amigos e hitos, con la misma cifra en la web y en Discord. Bajar un precio a lo ya pagado confirma el pedido.
- **Reservar para un cliente**: nadie reserva para sí mismo. Un administrador reserva para la plataforma, con su permiso y sin comisión. Cada cliente tiene como mucho tres «Custom Order» sin precio a la vez.
- **Permisos del panel**: cada página pide el suyo, el menú enseña solo lo que la cuenta puede hacer y un rechazo dice por qué. Una prueba recorre todas las rutas.
- **Pedidos y cuentas**: repetir un formulario cuya respuesta se perdió no crea otro pedido. El ticket de un pedido nunca es más antiguo que él.
- **El plazo de pago** no corre mientras ningún personaje recibe el oro de esa región y facción: no se enseña ninguna fecha ni se cancela nada, y empieza entero cuando hay uno. Un pedido que vuelve a esperar su pago tiene otra vez su ticket.
- **Los comandos de boosters y anunciantes** se ven en Discord. Cada uno mira el rol de quien lo usa y dice cuál hace falta, y todos contestan a Discord antes de preguntar a la API.
- **Nadie baja de nivel de anunciante por sí solo**: el aviso que lo decía ya no existe.
- **Las solicitudes** llegan a Discord enteras, y con el mismo mensaje desde la web y desde el comando.
- **Nada se pierde en un corte**: la web lee lo que cambió cuando vuelve la conexión, una lista que no se puede actualizar conserva lo que tenía, y el bot no da por hecho lo que Discord no le dejó enseñar.
- **El historial** dice quién hizo cada pedido: su cliente, un anunciante, un administrador o un colaborador.
- **El precio y los pagos a boosters**: el precio de un pedido tiene una sola regla en la web y en Discord y queda en el registro, y cada pago nombra los pedidos que paga.
- **Los roles**: ninguna página ni aviso mira solo el rol principal de una cuenta.
- **Lo que escribe la gente** se lee en Discord con la dirección de cada enlace a la vista.
- **Un solo dueño**: la cuenta de `OWNER_DISCORD_ID` tiene todos los permisos y es la única que los da a los demás administradores. Lo es aunque el servidor no le dé el rol, y nadie más cambia sus roles, la suspende ni la borra. «Partners» pide un permiso propio.
- **Colaboradores**: cada clave tiene su propio número de peticiones por minuto, y sus pedidos antiguos tienen el primer paso de su historial.
- **Los textos se leen como se escribieron** en la web, en Discord y en los correos, sin códigos en lugar de los apóstrofos.
- **Una solicitud que llega con Discord caído** aparece en el canal del equipo cuando vuelve, una sola vez y con la hora en que se envió. Los mensajes de una base de datos anterior no se tocan.
- **Los informes del addon** (`/report-session` y `/log-trades`) son para boosters, anunciantes y administradores. `/verify-gold` y `/ib gold export` ya no existen.
- **El oro se apunta con su código**: quien confirma un pago lee el personaje, el servicio y el código del pedido, y escribe el que llegó con el oro. El de otro pedido se rechaza, y si llegó sin código queda anotado. El cliente dice que lo ha enviado también desde su ticket, con «I Sent the Gold», y una vez por cada parte si paga en varias.
- **Oro para un pedido cancelado**: se apunta y se devuelve con su recibo, desde la web o con `/admin refund`. El pedido sigue cancelado. Lo que se guarda para devoluciones cuenta también lo que decidieron las disputas.
- **Tickets que Discord no deja abrir**: quien lo espera lo lee, los administradores se enteran y el del booster se abre solo cuando se arregla. Muchos tickets se cierran a la vez, y uno que falla no detiene a los demás.
- **Las horas** de todas las páginas salen en la hora de quien mira.
- **Pedidos sin pagar de un colaborador**: como mucho 20 a la vez, o el número que se escriba en «Partners». Un pedido puede llevar un identificador suyo para no crearlo dos veces.
- **Las solicitudes de la web** son de la cuenta que ha iniciado sesión.
- **Los informes del addon** son del personaje vinculado, enseñan el oro y no el cobre, y dicen si no llegan a nadie. El oro enviado por correo cuenta.
- **Las copias para clientes** (`whitelabel/`) se crean y se actualizan con su base de datos en un solo comando. Cada una va por su cuenta: crear, actualizar o quitar una no toca a las demás.
- **Los enlaces que escribe la gente** enseñan su dirección en todos los mensajes del bot, y una prueba busca en el código un sitio nuevo que lo olvide.
- **Las devoluciones** son como mucho del oro que hay, y el dinero apuntado incluye los pedidos que un administrador creó ya pagados.
- **Los filtros de fechas** empiezan y acaban en el día de quien mira, y el acceso directo «My Orders» de la app instalada abre los pedidos.
- **Un líder sin ticket** lee que puede invitar y empezar en «My Orders», y su ticket se vuelve a intentar también después de reiniciar el bot.
- **Runs de raid, parte 1 de 5, precios y calendario**: un servicio puede ser una raid, con su lista de precios por región (tipos de plaza y objetos). Un administrador programa sus runs en «Raid Runs», las copia, las edita, las mueve y las cancela, y la API dice qué ya no puede cambiar y desde cuándo. Todos las ven en `/raids` y en Discord, con `/raids` y un mensaje por run en el canal de `RAIDS_CHANNEL_ID`. Nadie más vende una raid: los catálogos dicen «desde» y llevan a sus runs. Las 13 clases y las 40 especializaciones están en una sola lista. El diseño, con las partes que faltan, está en `docs/superpowers/specs/2026-12-27-runs-de-raid-design.md`.
- **Los avisos de los administradores, también en Discord**: todo lo que dice la campana se dice allí una vez, en el ticket del pedido o en el canal de `SLA_ALERT_CHANNEL_ID`, con mención cuando alguien no puede seguir sin ellos. Al completarse un pedido, un aviso dice a quién hay que pagar y cuánto. Una vez al día, otro dice quién espera su oro desde hace más de 24 horas. La campana enseña el texto entero. Los filtros de fechas de la API cuentan también los días de quien mira.
- **Un anunciante cobra a su cliente, parte 1 de 2, el oro, la API y la web**: con permiso de un administrador, el anunciante elige al reservar quién cobra. Entrega el oro menos su comisión, y el pedido empieza cuando un administrador lo tiene. Si se cancela, el cliente lo recupera todo. Lo que se quedó y lo que debe sale solo en las cuentas. El permiso lo abre la parte 2. El diseño está en `docs/superpowers/specs/2026-12-29-cobro-del-anunciante-design.md`. Los Terms dicen a quién se paga y de qué oro responde Infinity Boost.
- **Un anunciante cobra a su cliente, parte 2 de 2, Discord**: el permiso ya se puede dar. El ticket de pago nombra a quien recibe el oro de verdad y dice cada cambio, también si el bot estaba apagado cuando ocurrió. El anunciante reserva con `collect` en `/book-order` y entrega con `/hand-over`. `/admin confirm` pregunta quién dio el oro. Lo que devuelve un anunciante vuelve a ser su comisión cuando se completa su pedido, con la misma cuenta en todas las páginas.
- **El oro se envía con el addon** (desde la versión 1.1.0): la web o Discord dan una lista, el addon envía un correo por fila junto a un buzón y devuelve un código que lo apunta todo de una vez. Vale para lo que entrega un anunciante y para los pagos que abre un administrador, y `/payout-export` ahora los abre. Lo que llega al buzón de un administrador también se pega como código: se lee qué haría cada correo y no se apunta nada hasta que dice que sí. Todo se puede hacer también a mano. Probado con una copia pequeña del juego, todavía no en el juego real.
- **Nadie se paga a sí mismo**, ni como booster ni como anunciante: lo hace otro administrador. El dueño sí puede, porque puede ser el único.
- **Nadie apunta el oro de su propio pedido**, como cliente ni como anunciante: apuntarlo, decir que no llegó, devolverlo, decidir cuánto devuelve una disputa y cambiar el precio es de otro administrador, o del dueño. La página lo dice donde estarían los botones, y los comandos de Discord antes de preguntar nada. Un pedido que el saldo cubre entero se sigue confirmando solo.
- **Un pago a mano de un pedido antiguo que no nombra a su booster** dice a quién paga, y queda en su registro. En Discord, con `booster` en `/admin payout`.
- **La página «Webhooks» ya no existe**: ningún pedido, pago ni disputa enviaba nada. La actualización quita sus dos tablas si están vacías, y si alguien escribió algo en ellas se detiene y lo dice.
- **Addon 1.3.1, para el parche 12.1.7 del juego**: los textos que se copian de Discord llevan los nombres como son, con acentos y en otros alfabetos. Buyer Whisperer escribe a toda la lista, y Profit Tracker cuenta el oro de los correos y el de los intercambios. Group Inviter invita después de importar un pedido aunque su ventana ya estuviera abierta, y escribe los reinos con guion como los quiere el juego. Quien actualiza conserva sus macros, sus ajustes y sus registros, y las macros con el enlace de un objeto vuelven a funcionar. El zip lleva las licencias de sus librerías. Desde la versión 1.4.0 las ventanas son del propio addon, porque el autor de StdUi no dice cuál es su licencia. `scripts/addon_zip.py` hace el zip para CurseForge, que se publica después de probarlo en el juego.
- **Borrar los datos de una persona**: con «Manage Users», un administrador borra una cuenta también si tiene pedidos. Se van su nombre, sus personajes, lo que escribió y sus copias, sus solicitudes, sus archivos y su identificador de Discord. Los pedidos, el oro y los pagos se quedan como estaban, bajo «Deleted user». No se puede mientras quede algo abierto, y la página dice qué. Quien vuelve empieza como alguien nuevo.
- **Una disputa devuelve también el saldo** que pagó el pedido: primero el oro y después el saldo, una vez y nunca más de lo que queda. El oro de un pedido que sigue o que ya terminó se da en el juego y se apunta en su página, que dice cuánto falta. El de un pedido cancelado y el de una plaza llevan su recibo. Una disputa acaba solo con una respuesta, que oye su cliente, y después no cambia.
- **Un pago abierto a un anunciante que otro administrador sustituye**: quien lo había abierto oye que no lo envíe, con un aviso por cada pago, y su página se actualiza sola.
- **Retry** vuelve a cargar la página cuando lo que falló fue descargar su archivo.
- **README nuevo en inglés**, con capturas de datos inventados, y **licencia «todos los derechos reservados»**: el código se puede leer y su demo local se puede ejecutar para evaluarlo, y nada más.
- **Runs de raid, parte 2 de 5, los boosters**: se apuntan en `/booster/raids` o con **Sign up** en Discord, después de leer lo que cobrarían como mínimo. El líder y los administradores aceptan, rechazan, sacan, cambian a uno por otro y cambian la especialización, y un administrador elige a otro líder. Cada run tiene un canal privado en Discord con un mensaje fijo de quién va. Cada aviso se dice una vez en cada lado, también si el bot estaba apagado, y los que tienen hora salen solos: el límite para cancelar, los pagos sin comprobar, una hora antes y media hora después si nadie ha empezado.
- **Runs de raid, parte 3 de 5, las plazas**: un cliente compra su plaza en la web o con **Buy a seat** en Discord, después de leer la fecha, el límite, quién se queda cada objeto y qué no se devuelve. La plaza es de quien se confirma primero, lo haga quien lo haga: el segundo recupera su oro en un paso, con «Give the Gold Back». Mientras alguien dice que ha pagado la última, los demás leen que no envíen el oro. Cancela con todo de vuelta hasta el límite, y después solo puede avisar de que no viene. Una run con clientes ya se mueve y se cancela, y cada uno recupera su oro y su saldo una vez, también si el servidor se para a mitad. Una plaza pagada no sale en ninguna cola, tirada ni lista de trabajo. La venta se abrió con la parte 4.
- **Runs de raid, parte 4 de 5, la noche y el oro**: la venta está abierta. El líder pulsa **Start**, cambia a quien falta y cuenta cómo fue. Cada cliente y cada booster lee su línea y puede decir que no es así. Un administrador la cierra con lo que se devuelve ya calculado, que puede cambiar: el objeto que no cayó, y la parte de los jefes que faltaron. El oro vuelve con su recibo y el saldo al momento, y una disputa puede devolver más después sin tocar lo que cobran los boosters. Booster Payouts enseña una línea por booster y run, con un importe y un código, y solo cuando están cerradas todas las plazas. Todo se hace igual en la web y en Discord, y si el servidor se para a mitad, sigue solo y una vez. Para un booster, una run es un trabajo. `/roster-export RUN-12` y el addon 1.2.0 invitan a la raid entera.
- **Runs de raid, parte 5 de 5, lo de alrededor**: con esto las runs quedan completas. `/order-export`, `/whisper-export` y `/payout-export` aceptan `RUN-12`: el líder invita a todos y escribe a cada cliente con un solo texto, y un administrador paga a todos los que terminaron de una vez, en el personaje que eligió cada uno. El addon, desde la versión 1.3.0, lee varios clientes. `/help` y la guía de comandos cuentan una run de principio a fin. Una demo nueva empieza con una run a medio llenar. Una run de 8 clientes y 20 boosters se juega entera en dos pruebas, una entre la web y Discord y otra en el navegador, hasta la última moneda.
- **Los paneles y el diseño, revisados**: los menús y las páginas de administradores, boosters y anunciantes no repiten nada, y toda la web comparte botones, tablas, colores y palabras, en el ordenador y en el móvil.
- **Mucha gente a la vez**: `local/crowd_check.py` arranca el servidor de verdad, limitado a 2 procesadores y 4 GB, y manda gente que hace lo que hace la web. Aguanta bien 100 personas a la vez. Una página abierta vuelve a pedir solo lo que un aviso dice que cambió, y no todas en el mismo momento. Las cifras están en `local/README.md`.

La demo local se actualiza al terminar cada bloque.

## Siguiente, en este orden

1. Otra prueba en el servidor real de Discord con todo lo nuevo, también una run de raid, y la del addon en el juego. La prueba crea los canales que falten en ese servidor.
2. Preparar la vuelta a producción, cuando todo lo anterior esté terminado. `OWNER_DISCORD_ID` se escribe en la misma actualización: sin él, nadie puede dar permisos. Los números de los canales se escriben también, y la medida con mucha gente se repite en ese servidor antes de abrirlo.

Los encargos, la revisión de los grupos y los scripts están fuera del repositorio, en `work/claude-estado/`.

## Otras decisiones (2026-12-27)

- Un servicio que ya se vendió se desactiva, no se borra, como los packs.
- Comisión de los anunciantes: Bronze 15 %, Silver 20 %, Gold 25 %, Platinum 30 % y Diamond 32 %. Los pedidos que ya existen conservan la suya.

## Decisiones tomadas sobre los grupos

- Un servicio puede fijar los roles que necesita (opcional). El líder ocupa plaza con el rol de su tirada. Hasta 40 boosters.
- Invitan el líder y los administradores, desde la web y desde Discord: privado con Accept y Decline, y acceso al ticket al aceptar. Los boosters tienen que estar en el servidor.
- Si el líder no puede seguir, un administrador elige a otro. Quien se va a mitad no cobra, y su parte es para quien le sustituye.
- Si el grupo no se llena en 60 minutos, se avisa al líder y a los administradores: más tiempo, otro líder o empezar con menos. El oro se reparte entre los que juegan, a partes iguales.
- La reseña cuenta para todo el grupo. Las etapas las avanzan el líder y los administradores; las capturas las sube cualquiera del grupo.
- En un pack cuenta el grupo más grande.

## Decidido después (2026-12-28 y 2026-12-29)

- Las comisiones de anunciantes y afiliados se calculan sobre el oro que se paga, sin el saldo usado.
- Diamond lo da un administrador. Si algún día es un número de pedidos, se escribe en «Rates & Rewards».
