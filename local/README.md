# Infinity Boost en local

## Para empezar en el Windows ya preparado

1. Abre **Iniciar-local.cmd** en la raíz de la copia de desarrollo. Inicia los servicios en la distribución WSL 2 `InfinityBoost-Local`. La primera construcción necesita Internet para descargar imágenes y paquetes.
2. En [Perfiles de prueba](http://127.0.0.1:13000/api/local/profiles) elige **Cliente**. En *Services* selecciona *Mythic+ 10 · Local*, pulsa *Order Now* e indica nombre, reino, clase, región y facción. El pedido de ejemplo cuesta 50.000 de oro ficticio.
3. Pulsa **Switch profile** para acceder como administrador, anunciante o booster. El administrador, Local Admin, es el dueño de la demo (`OWNER_DISCORD_ID` en `compose.yaml`): tiene todos los permisos y solo él los da a los demás. El selector reemplaza la sesión de este origen. Para usar dos cuentas simultáneamente, usa una ventana privada además de la normal.
4. Si el navegador carga una versión antigua, abre de nuevo el enlace del paso 2. El selector evita la caché de la PWA. El archivo `profiles.html` también redirige al servidor.

| Servicio | Dirección | Qué comprobar |
|---|---|---|
| Web y API | [Inicio](http://127.0.0.1:13000/) · [Salud](http://127.0.0.1:13000/api/health) | Estado healthy |
| Grafana | [Infinity Boost](http://127.0.0.1:13001/d/ib-overview/infinity-boost-overview?from=now-15m&to=now&refresh=10s) | Panel local de lectura sin contraseña. La edición requiere el usuario admin y el valor de IB_LOCAL_GRAFANA del archivo privado local/.env.runtime |
| Prometheus | [Objetivos](http://127.0.0.1:19090/targets) | backend y prometheus en estado UP. Espera al menos dos muestras para ver las tasas |

## Arranque, diagnóstico y parada

Desde la raíz, en PowerShell 7, ejecuta el comando que necesites.

```powershell
.\local\windows.ps1 -Action up
.\local\windows.ps1 -Action status
.\local\windows.ps1 -Action check
.\local\windows.ps1 -Action logs -Extra backend,bot,companion
.\local\windows.ps1 -Action test
.\local\windows.ps1 -Action down
```

Si tu PowerShell no admite scripts, también puedes ejecutar `wsl.exe -d InfinityBoost-Local -u root --exec /bin/sh local/engine.sh check`. Sustituye `check` por la acción que necesites. Si al reiniciar Windows se apaga WSL, abre el lanzador de nuevo. La acción `up` vuelve a publicar los tres puertos locales. El contenedor `migrate` termina con código 0 tras aplicar Alembic y preparar los datos.

En otro Windows, prepara primero una distribución WSL 2 dedicada llamada `InfinityBoost-Local`, sin integración de Docker Desktop. En Alpine 3.22 instala `apk add --no-cache docker docker-cli-compose python3` como root. El lanzador inicia el motor en esa distribución. Conserva su disco virtual. Evita importar el entorno de producción o usar túneles hacia estos puertos.

En un equipo Linux de desarrollo con Python 3, Docker Engine local en `/var/run/docker.sock` y Compose v2, ejecuta `python3 local/manage.py up` y luego `python3 local/manage.py check`. Usa un motor dedicado. El proyecto se llama `infinityboost-local` y no utiliza contextos remotos. Usa la configuración de esta carpeta, independiente del Compose de la raíz.

## Formar un equipo de cuatro boosters

1. Desde [Perfiles de prueba](http://127.0.0.1:13000/api/local/profiles), entra como **Cliente**. En **Services**, compra **Mythic+ Team · Local** por 50.000g ficticios y anota el número del pedido. El servicio decide las cuatro plazas. La demo deja al líder elegir las funciones de los invitados.
2. Como **Administrador**, busca ese número en [All Orders](http://127.0.0.1:13000/admin/orders), ábrelo con **Open Order** y confirma una sola vez los 50.000g del cliente. El bot local abre la ronda automáticamente. Si el panel tarda, vuelve a abrir el pedido después de unos segundos.
3. Entra por turnos con **Booster**, **Booster 2**, **Booster 3** y **Booster 4**. En [Available Orders](http://127.0.0.1:13000/booster/queue), abre el pedido y pulsa un rol en **Roll as**: ese clic es la tirada. La tirada más alta gana. En empate se prioriza la primera tirada registrada. También puedes probar con menos aspirantes al liderazgo.
4. En la demo tienes diez minutos desde la primera tirada. Para cerrarla antes, entra como administrador y pulsa **End Roll** en el pedido. El ganador ocupa la primera plaza. El administrador puede consultar el resultado, sin elegir al líder.
5. Con el perfil ganador, abre [My Orders](http://127.0.0.1:13000/booster/orders). Elige tres compañeros y su función en **Invite a Booster**. Usa **Send Invitation** para cada uno. Una invitación pendiente reserva una plaza, pero no cuenta como aceptada. Si caduca, la plaza queda libre sola. El rol de la tirada del líder ocupa una de las plazas. El administrador también puede invitar y quitar desde la página del pedido.
6. Con cada invitado entra en [My Orders](http://127.0.0.1:13000/booster/orders), abre el pedido y pulsa **Accept Invitation**. Puedes probar un rechazo y volver a invitarle. Cuando haya 4/4, solo el líder podrá pulsar **Start Team**. Avanza las etapas hasta **Waiting for Completion** y completa el pedido.
7. En [Booster Payouts](http://127.0.0.1:13000/admin/payments/booster) verifica el importe de **este pedido** por persona. Con la tarifa local del 65 % corresponden 8.125g a cada uno, incluidos los del líder. Suman 32.500g y quedan 17.500g para la plataforma si no hay anunciante. Genera cuatro códigos independientes, marca cada entrega ficticia y confirma cada código en el perfil de su destinatario.

### Discord y las pruebas locales

La demo simula las entregas y usa la API del bot sin iniciar sesión en Discord. Las cuatro identidades de prueba son ficticias. En una instalación conectada, el bot publica el pedido en el canal configurado con `ORDER_CHANNEL_ID`. El botón del embed y la web comparten la misma ronda y admiten una tirada por booster. El plazo predeterminado es de diez segundos desde la primera tirada y lo hace cumplir el backend, aunque el bot esté parado. El ganador puede invitar desde la web o con `/invite` en el ticket. Cada invitado responde en la web o en el mensaje privado del bot. El líder puede iniciar el servicio con `/start` o **Start Team**. Si la entrega a Discord falla, la invitación sigue disponible en la web y el panel del equipo dice qué pasó. La demo no entrega mensajes, así que el panel dice que todavía no se ha enviado.

El escenario de navegador `@team` crea un pedido en una base desechable del pipeline. No actives `IB_DISPOSABLE_DEMO` en la demo que quieras conservar.

## Sortear un pedido individual

1. Crea un pedido de *Mythic+ 10 · Local* como **Cliente** y, como **Administrador**, registra una sola vez el pago ficticio de 50.000g. El bot local abre la ronda en unos segundos, igual que en los pedidos de equipo.
2. Entra con uno o varios boosters en [Available Orders](http://127.0.0.1:13000/booster/queue), abre el pedido y pulsa un rol en **Roll as**. La primera tirada inicia la cuenta atrás: 60 segundos en la demo, para que dé tiempo a cambiar de perfil. El valor predeterminado del producto es de 10. La variable de entorno `IB_SOLO_ROLL_SECONDS` lo cambia (de 10 a 3600), si está definida donde se ejecuta `local/engine.sh up`.
3. El backend cierra la ronda al vencer el plazo, sin que nadie pulse nada. El ganador tiene 30 minutos para aceptar en [My Orders](http://127.0.0.1:13000/booster/orders). Si nadie tira en una hora, la ronda se cierra sin ganador y el bot abre otra.

### Qué comprueban las pruebas del sorteo

Dos pruebas recorren un sorteo individual con la API real y su plazo real. Ninguna entra en Discord.

- **Entre Discord y la web**: forma parte de `check`. Un booster pulsa el botón del bot y otro tira en la web, en la misma ronda. Comprueba que la tirada de Discord llega por WebSocket a una sesión web abierta, y que la API de la web y el mensaje del canal muestran las dos. La primera tirada fija el plazo, la segunda no lo mueve y el backend no cierra la ronda antes. El ganador recibe el mensaje privado con **Accept** y **Decline**, y el ticket se abre una sola vez, cuando acepta. El código del bot y la API son los reales. El botón, el canal y los mensajes son simulados. También lo es la entrega de los avisos del backend al bot: el bot local solo los cuenta. La prueba lee cada ronda de la API, escribe el aviso de la aceptación y entrega ambos al código del bot, así que no comprueba el contenido de los avisos reales.
- **Entre dos navegadores**: escenario `@roll`, en `frontend/local-tests/roll-sync.spec.ts`. Dos boosters siguen el mismo pedido sin recargar la página. Cada tirada llega a la otra sesión con un mensaje en directo. Con la primera se comprueba además que se ve antes de que la página vuelva a preguntar. La ronda se cierra sola, el ganador rechaza, el bot vuelve a abrirla, gana otra vez y acepta. En esta prueba todas las tiradas se hacen en la web.

El escenario `@roll` deja un pedido en curso y con rondas de 10 segundos hace unas 160 peticiones en menos de un minuto. La API admite 300 por minuto y dirección, así que el pipeline le da su propio entorno desechable. Para ejecutarlo a mano, usa una base que puedas borrar. Desde `frontend`, en Git Bash o Linux:

```sh
IB_DISPOSABLE_DEMO=1 npx playwright test --config playwright.local.config.ts --grep '@roll'
```

## Una run de raid

Una demo nueva empieza con `RUN-1`, de *The Venomous Abyss Heroic · Local*, dentro de cinco días y a medio llenar: 12 de sus 20 boosters y 3 de sus 8 plazas. La lidera Local Booster, que juega en la Horda. Uno de los que van, otro que espera y un cliente son de la Alianza, y la página de la run avisa de que quizá no los pueda invitar. Los demás son personas inventadas que solo existen para llenarla y que no tienen botón en los perfiles. Una demo que ya tenía datos no recibe ni la run ni a esas personas: ahí se empieza por el segundo apartado.

**En la run de ejemplo** cada perfil tiene algo que hacer:

- **Booster**: en [Raid Runs](http://127.0.0.1:13000/booster/raids) responde a los tres que esperan. Lee qué roles faltan y cuánto cobraría.
- **Booster 2**, **3** o **4**: abre la run desde esa misma lista, pulsa **Sign up** y escribe qué juega y su facción. Falta un tanque.
- **Cliente**: en [Raids](http://127.0.0.1:13000/raids) abre la run y pulsa **Buy a seat**.
- **Administrador**: en [Raid Runs](http://127.0.0.1:13000/admin/raids), **Boosters and seats**, abre el pedido de quien dice que ha pagado y confírmalo con el código que enseña su página.

**Una run entera en diez minutos**, con los perfiles de la demo:

1. Como **Administrador**, pulsa **Schedule Run**. Pon la hora dentro de unos 50 minutos, 0,5 horas para cancelar y 0,25 para cerrar las ventas. Con los plazos normales no daría tiempo a comprar. Dos plazas, dos boosters, marca *VIP* y *Shared loot*, y elige a Local Booster como líder, por ejemplo paladín de protección.
2. Como **Booster**, abre la run, pulsa **Add your character** y escribe tu personaje y su facción. Como **Booster 2**, apúntate. Vuelve a **Booster** y pulsa **Accept**.
3. Como **Cliente**, compra la plaza *VIP*. Si eliges la otra facción, lees cómo entras en la raid antes de pagar. Pulsa **I Sent the Gold** y confirma con **Yes, I Sent It**. Como **Administrador**, confirma el pago: la plaza queda reservada.
4. Como **Booster**, pulsa **Start the run**. Se puede desde una hora antes. Después rellena **How it went**: por ejemplo, 6 de 8 jefes.
5. **Cliente** y **Booster 2** leen su línea en la página del pedido y en la de la run, y pueden decir **This is not right**.
6. Como **Administrador**, revisa **Close the run** en la página de la run y ciérrala. Con 6 de 8 jefes vuelven 300.000g de la plaza de 1.200.000g. Booster 2 y el líder se reparten 585.000g: primero la parte que el administrador puso para el líder, y el resto a medias. Con la raid entera serían 780.000g.
7. En la página del pedido del cliente genera el código de la devolución, y en [Booster Payouts](http://127.0.0.1:13000/admin/payments/booster) paga a los dos. Cada uno tiene una sola línea por la run, también cuando tiene ocho plazas.

### Qué comprueban las pruebas de una run

Dos pruebas juegan la run del ejemplo del [diseño](../docs/superpowers/specs/2026-12-27-runs-de-raid-design.md), con ocho clientes y veinte boosters y con la API real, desde que se programa hasta el último pago. Cuentan el oro hasta la última moneda.

- **Entre Discord y la web**: forma parte de `check`. La mitad de cada paso se hace en la web y la otra mitad con lo que usan los botones del bot. No cae el objeto y falta un booster, que es la segunda columna del ejemplo. También lee los tres textos para el addon y paga a los diecinueve con `/payout-export`.
- **En el navegador**: escenario `@raid`, en `frontend/local-tests/raid-run.spec.ts`. Un administrador, el líder, un booster y un cliente usan sus páginas, y los demás la API. Mueren seis de los ocho jefes, que es la tercera columna. Tarda menos de un minuto y el pipeline le da su propio entorno. A mano, en una base que puedas borrar:

```sh
IB_DISPOSABLE_DEMO=1 npx playwright test --config playwright.local.config.ts --grep '@raid'
```

## Reasignar un pedido individual

1. En [Perfiles de prueba](http://127.0.0.1:13000/api/local/profiles) elige para esta prueba **Booster** (Local Booster) y **Booster 2** (Local Booster 2). Para empezar desde cero, crea un pedido de *Mythic+ 10 · Local*, registra una sola vez el pago ficticio de 50.000g y asigna **Local Booster**. Al asignarlo termina la ronda que haya abierto el bot: se borran las tiradas, no gana nadie y el pedido empieza con el booster elegido. Desde **My Orders**, avanza hasta **Preparing**.
2. Como administrador, busca el pedido en [All Orders](http://127.0.0.1:13000/admin/orders), ábrelo con **Open Order**, pulsa **Reassign Booster**, selecciona **Local Booster 2**, indica el motivo y envía el formulario con su botón **Reassign Booster**. El pedido sigue en curso con su nuevo booster, desde el primer paso y con todo su plazo. Conserva los 50.000g recibidos y el historial de cambios. No vuelvas a registrar el pago.
3. En **Booster**, verifica que el pedido desaparece de **My Orders**. En **Booster 2**, abre el pedido en [My Orders](http://127.0.0.1:13000/booster/orders): no hay nada que empezar. El seguimiento empieza en **Waiting to Start**. Los pedidos de grupo siguen su flujo de formación de equipo.
4. Completa las etapas y confirma **Waiting for Completion** antes de pulsar **Mark Order Complete**. Comprueba en **Booster Payouts** que para ese número de pedido solo hay 32.500g pendientes para quien lo terminó, con la tarifa local del 65 %. El pago al booster se tramita por separado.

La prueba automática de reasignación usa cuatro sesiones de navegador y completa un pedido ficticio. El pipeline la activa con `IB_DISPOSABLE_DEMO=1` en su entorno desechable. Para conservar tus datos de prueba, deja esa variable sin definir en el entorno habitual.

## Pagar al booster en la demo

1. En **Admin → Booster Payouts → Payout Queue**, elige **Start Payout** y confírmalo en su formulario, o selecciona varios boosters y pulsa **Start Selected**. Al empezar el pago se genera su código y cada participación completada queda reservada: el booster sale de la cola y su pago está solo en **Active Payouts**, con los botones del addon.
2. Si cierras el panel, vuelve a **Active Payouts → Manage**. El administrador que inició el pago puede recuperar el código con **View Code**. Mientras sea un borrador, **Cancel Payout** devuelve los pedidos a la cola. En esta demo simula la entrega, sin transferir oro real.
3. Usa **Mark as Sent** una sola vez. Si el código caduca después, el administrador que inició el pago puede usar **Renew Code**. Solo cambia el código de recepción. No repitas la entrega. Un borrador caducado sin enviar sí vuelve a la cola.
4. En **Booster → Earnings**, escribe el código con el perfil del destinatario: el formulario está arriba, con los pagos que esperan. Al confirmar, cada participación incluida se marca como pagada y se registra su movimiento de oro. Un perfil sin pagos por confirmar no tiene formulario, y la API rechaza el código de otra persona y lo conserva.

El resumen y el detalle de ganancias son de consulta. **Total Unpaid** incluye lo disponible en cola y los pagos que esperan confirmación. La pestaña **History** conserva los intentos cancelados, identificados como **Cancelled**. Solo **Confirmed** acredita un cobro en la aplicación. Si un intento antiguo figura cancelado después de haberse marcado como enviado, comprueba la entrega dentro del juego antes de repetirla.

## Devoluciones de pedidos cancelados

El saldo a devolver se calcula a partir del oro cobrado que queda en el pedido cancelado. La prueba usa oro ficticio. La aplicación registra la devolución y la recepción. El intercambio de oro dentro del juego queda fuera de la aplicación.

1. En [Transactions](http://127.0.0.1:13000/admin/payments/transactions), busca en **Refunds to Send** un pedido cancelado con **Pending Refund** y pulsa **Give It Back**. También está en la página del pedido. Comprueba el cliente, el número y el importe. El flujo cubre el saldo completo, incluso si el cliente solo pagó una parte del precio.
2. Como administrador con permiso para gestionar pagos, simula la devolución. Marca **I returned…** y pulsa **Generate Refund Code**. Comparte el código de forma privada con el cliente. Se muestra una sola vez, caduca en 24 horas y puede reemplazarse con **Renew Code**. El código anterior deja de funcionar. No vuelvas a entregar el oro.
3. Como titular del pedido, abre el pedido desde [My Orders](http://127.0.0.1:13000/dashboard), introduce el código, marca **I received…** y pulsa **Confirm Refund**. Si la compra pertenece a una cuenta de Discord con el bot conectado, también puedes usar `/my-status` con el número del pedido y **Confirm Refund** en la respuesta privada. El perfil web Local Customer y la cuenta real de Discord son identidades distintas.
4. Comprueba **Cancelled** y **Refunded**, con importe neto de 0g. En **Transactions** debe quedar un único movimiento de devolución por el saldo confirmado. La primera confirmación válida cierra ambas vías. No se crea un pago al booster.

Hasta la confirmación, el saldo pendiente sigue en **Net Gold**, que dice debajo cuánto es de los clientes. El cobro original se conserva. La migración 050 reconoce los pedidos cancelados con oro pendiente sin crear movimientos históricos. Antes de probar con datos antiguos, concilia los cobros y las devoluciones registradas fuera de la aplicación.

## Qué queda aislado

- PostgreSQL 15 conserva datos en un volumen propio. Las migraciones usan el propietario y la API usa el rol de ejecución. Redis 7 guarda sesiones en memoria. Tras reiniciarlo vuelve a seleccionar perfil si hace falta.
- Nginx solo publica en 127.0.0.1. El resto de los servicios están en una red interna. Cualquiera que acceda a estos puertos locales puede elegir un perfil de prueba, incluido administrador. No uses datos reales.
- El bot carga los módulos de Discord y valida los avisos internos. Simula la entrega. No inicia sesión en Discord, sincroniza comandos ni publica mensajes en el servidor real. Para una prueba externa harían falta una aplicación y un servidor de Discord independientes.
- Companion usa la sesión de cliente ficticia y se conecta por WebSocket y HTTP. Prepara los pedidos activos entre los últimos 50 en el formato de importación del addon, en `/tmp/orders.ib` dentro del contenedor. No usa el escritorio ni el portapapeles. El juego y el addon dentro de WoW quedan fuera de Docker.
- No se ejecutan copias externas, despliegues, túneles ni OAuth real. Mantén privado `local/.env.runtime`. Conserva este archivo junto a los volúmenes. La acción `down` conserva la base, los archivos y los paneles.

## Pruebas

`check` verifica la rotación de sesión, el catálogo, la recepción del bot, el código de pago, el aviso de pago y la cancelación por WebSocket. También cuántas páginas pueden estar abiertas a la vez: en la demo son 20 por dirección, porque todas llegan desde Nginx, y 5 por persona (`LIVE_PAGES_PER_ADDRESS` y `LIVE_PAGES_PER_PERSON` en `compose.yaml`). Una petición o un mensaje demasiado grande se rechaza mientras llega. También comprueba la conexión de Grafana a Prometheus y sus dos objetivos.

La prueba del bot ejecuta doce comandos con interacciones simuladas y la API local. Incluye la selección de servicio, un pedido inmediato y una solicitud con fecha futura en UTC. `/schedule` registra una hora solicitada, sin garantizar la disponibilidad de un booster. También recorre un sorteo individual completo, descrito en [Sortear un pedido individual](#sortear-un-pedido-individual), que dura lo que el plazo de la ronda. Otro pedido de equipo se completa: su reseña cuenta para los tres boosters, deja de contar mientras un administrador la oculta, uno de ellos lee la disputa y un administrador ve al equipo entero, `/payout-export` solo incluye lo que falta por pagar y el ticket del equipo no enseña ni el importe ni el código de nadie. Otro pedido recorre las imágenes del progreso: la que se sube en la web llega a su ticket, la que se envía con `/booster progress` aparece en la web y la que se borra en la web desaparece también del ticket. Otro pedido recorre su ticket: un administrador añade el personaje que recibe el oro de una región y facción que no tenían ninguno, y el cliente lo lee en su ticket de pago y en la web. Después nombra a un booster en la web, lo cambia por otro y vuelve al primero en Discord. El ticket es siempre el mismo y solo lo lee quien tiene el pedido. Al final su booster lo completa con `/booster complete`. Un pedido con saldo recorre `/order` y la web con el mismo oro: paga una parte del precio, lo paga entero, se rechaza porque la web lo gastó mientras tanto y vuelve al cancelar. Un pedido de la web se pide dos veces y es uno solo. El cliente lee por qué se canceló, en la web o en Discord, sin leer quién lo escribió. Una cuenta suspendida no puede pedir en Discord: para eso `check` suspende a Local Customer un momento y le quita la suspensión. Una run de raid se programa, se edita, se mueve y se cancela desde la web: su mensaje de Discord es siempre el mismo y lo dice todo, `/raids` la enseña, y `/order` y `/schedule` llevan a ella en vez de vender la raid. Otras cuatro runs recorren a los boosters, las plazas, la noche y, con veintiocho personas, [una run entera](#una-run-de-raid). Las dos solicitudes que envía juntas con `/apply-advertiser`, para ser booster y anunciante a nombre de alguien sin perfil en la demo, se borran al terminar. También las dos que envía después en la web el primero de Local Booster 3, Local Booster 4, Local Booster 2 y Local Customer que no tenga ninguna suya. Local Booster 4 es administrador un momento. Primero gestiona los usuarios, y aun así no puede dar permisos a nadie ni cambiar, suspender o borrar a Local Admin, que es el dueño. Después tiene el permiso de los pagos y ninguno más: los comandos de Discord le dicen lo mismo que la web. Una cuenta nueva que solo usa Discord escribe el código de Local Customer con `/apply-referral`. Primero termina un pedido que Local Advertiser reserva para ella con `/book-order`, que no da la recompensa ni gasta el código, y después el primero que hace ella misma, con el que los dos la reciben. Para eso `check` apaga y enciende un momento la recompensa por un amigo de **Rates & Rewards**, y la deja como estaba. Los demás pedidos de prueba de `check` quedan cancelados y sin oro pendiente de devolver. Discord permanece desconectado durante las pruebas automáticas.

`check` deja registros que no se borran. En cada ejecución, un cobro ficticio y su devolución en **Transactions** por cada pedido que se paga y después se cancela, como el del sorteo o el de las imágenes, y una asignación aceptada por el booster que ganó el sorteo, que cuenta en su tasa de aceptación. El pedido de las imágenes conserva una actualización de progreso y una imagen. También deja un pedido de equipo terminado, comprado por Local Advertiser, con su reseña, su disputa resuelta y tres pagos confirmados, de 10.833g mientras Local Advertiser no tenga descuento de fidelidad. Ese pedido da una comisión, que es el oro de la prueba del saldo: Local Customer queda como afiliado, con esa comisión en su saldo y con Local Advertiser como su referido, así que `/order` y `/schedule` le piden desde entonces que confirme el pedido. La prueba del ticket deja otro pedido completado de Local Advertiser, con su pago a Local Booster pendiente, y el personaje que añade se quita al terminar. Los pedidos de la prueba del saldo quedan cancelados, con su servicio, «Balance check», desactivado: un servicio que se vendió no se borra, y la siguiente ejecución vuelve a usar el mismo. Las pruebas de las raids dejan en cada ejecución tres runs canceladas y dos terminadas de su propia raid, «Raid check», que también queda desactivada y vuelve a usarse, con sus pedidos, sus devoluciones y sus pagos confirmados. Los personajes que enlazan a los cuatro boosters de la demo se quitan al terminar. Los clientes que compran en las pruebas empiezan sin su descuento de fidelidad, para que los importes sean siempre los mismos: lo recuperan con el siguiente pedido que completan. `RUN-1` solo se comprueba mientras nadie la ha usado y su venta sigue abierta. Después, `check` la salta y lo dice. La prueba de la recompensa por un amigo deja en cada ejecución una cuenta de cliente nueva, que también se llama Local Customer, su pedido completado y cobrado, otro completado que Local Advertiser reserva antes para esa cuenta, por el que nadie más cobra por traer al cliente y cuya comisión queda pendiente de pago, el pago confirmado a Local Booster por los dos y la recompensa en el saldo de hitos de los dos. Local Booster 4 pierde el rol de administrador al terminar, pero su cuenta conserva guardado el permiso de los pagos, que volvería a valer si alguien le da ese rol. El registro de auditoría guarda esos cambios. Para no mezclarlos con tus datos, ejecútalo en una base que puedas borrar. Después de actualizar el código, ejecuta `up` antes de `check`. Si el contenedor del bot es anterior, la prueba se detiene con `ModuleNotFoundError: No module named 'fakes'`.

`test` ejecuta pytest en el proyecto separado `infinityboost-checks`, con PostgreSQL y Redis temporales. Las pruebas reinicializan la base de pruebas. No establezcas TEST_DATABASE_URL con datos que quieras conservar.

`python3 local/server_check.py`, en Linux o en la distribución WSL, prueba la instalación de verdad, la del `docker-compose.yml` de la raíz, en un proyecto propio que borra al terminar. No publica puertos, no sale a Internet y no toca la demo ni lee ningún `.env`. Sigue los pasos del README desde cero, entra desde fuera con HTTPS por el ejemplo de Caddy, para la base de datos y Redis para ver que los avisos llegan, hace una copia de los datos, lo borra todo y lo recupera. Tarda unos ocho minutos y el pipeline también la ejecuta. Discord es simulado.

`test-bot` ejecuta las pruebas del bot en ese mismo proyecto, sin base de datos ni conexión a Discord. No la lances a la vez que `test`: las dos acciones retiran el proyecto al terminar.

Para las pruebas web, desde `frontend`, con Node 22 instalado y los servicios locales iniciados, ejecuta lo siguiente.

```sh
npm ci
npx playwright install chromium
npx playwright test --config playwright.local.config.ts
npx playwright test --config playwright.mock.config.ts
```

La primera batería usa la API local. La segunda levanta Vite en el puerto 49321 y simula respuestas con Chromium. Deja libre el puerto 49321 y no pongas nada a escuchar en el 19322: las peticiones que una prueba no simula se envían ahí para que fallen al instante. El pipeline separa las pruebas, las compilaciones y las auditorías de cada componente.

Antes de plantear un despliegue, valida las migraciones sobre una copia representativa sin datos personales, concilia los cobros históricos y prueba las integraciones externas en un servidor de ensayo. Esta rama no despliega servicios.

### Cuánta gente aguanta a la vez

`python3 local/crowd_check.py`, en Linux o en la distribución WSL, arranca el servidor de verdad, el del `docker-compose.yml` de la raíz, en un proyecto propio que borra al terminar, también si se para a medias con Ctrl+C. Le pone los datos de un año (5.000 pedidos, 1.000 clientes, 150 boosters, 30 anunciantes y 60 runs) y manda gente: 25, 50, 100, 200 y 400 a la vez, tres minutos cada vez. Dura una media hora, y más la primera vez. Hace falta un equipo con cuatro procesadores o más que no esté haciendo otra cosa: si no, las cifras son del equipo y no de la aplicación. El pipeline no lo ejecuta.

- **El servidor** tiene solo los procesadores 0 y 1, y entre todas sus partes no pueden pasar de 4 GB, sin memoria de intercambio. Cada una conserva el límite que tiene en `docker-compose.yml`. El proxy tiene 768 MB, que es más de lo que Caddy gasta con 400 personas esperando: en un servidor de verdad no está en un contenedor. En WSL, Docker no sabe quitar la memoria de intercambio y la quita el programa, que para eso se ejecuta como root. Si no puede, lo dice.
- **La gente** está en un contenedor aparte que usa todos los demás procesadores y ninguno de esos dos, así que lo que cuesta ser cuatrocientas personas no se lo quita al servidor. Entra por el proxy, con HTTPS. Cada persona tiene su dirección, su sesión, su conexión en directo y las pausas de quien lee. Si este programa falla o se retrasa con lo suyo, lo dice, y de ese paso no saca nada sobre el servidor.
- **Quién es y qué hace** está en las tablas del principio del archivo (`PAGES`, `PEOPLE`, `HEARS` y `LISTS`), para poder cambiarlo: 70 de cada 100 miran o compran, 20 hacen boosts, 7 son anunciantes y 3 administran. Copian lo que hace la web, y cambian con ella: qué pide cada página, cada cuánto, y qué vuelve a pedir con cada aviso (`useWebSocket.ts` y `liveRefresh.ts`).
- **Dos momentos de mucha gente**, mientras otras 50 personas siguen a lo suyo: 100 boosters que tiran en el mismo segundo, en un sorteo y en tres a la vez, y 60 clientes que quieren las 20 plazas de una run.
- **Va bien** si 95 de cada 100 respuestas tardan menos de medio segundo, no falla ninguna, un aviso llega a las páginas abiertas en menos de dos segundos y ninguna parte del servidor se cae. Si una se cae, lo dice y la vuelve a arrancar antes de seguir, para que lo que viene después se mida igual. En un sorteo o una run, llegar tarde cuenta aparte de estar mal: solo termina con error si alguien tiene lo que era de otro, si las cuentas no cuadran, si alguien no oye el final o si no se pudo ni empezar («NOT SEEN», que no dice ni que esté bien ni que esté mal). Al final las cuentas tienen que cuadrar: la media de cada booster, cada saldo, las plazas de cada run, y ningún pedido pagado dos veces ni sorteo con dos ganadores.

Con `--only steps`, `--only roll`, `--only run` o `--only data` (los datos y sus cuentas, sin gente) hace solo una parte, y `--help` explica las demás opciones. Para probar que funciona, sin medir nada, basta con unos minutos:

```sh
python3 local/crowd_check.py --people 5,10 --minutes 1 --roll 5 --run 6 --seats 2 --beside 3 --year 0.1 --alone 60
```

Lo que encuentra queda en `crowd-check.json`: cada ruta con cuántas veces se pidió, la mediana, lo que tardan 95 de cada 100, la más lenta y lo que falló, lo que gastó cada contenedor, las conexiones de la base de datos, cuántas se usaban a la vez y sus preguntas más lentas, con su plan.

**Qué dijo la última vez** (2 de enero de 2027, con 2 procesadores, 4 GB y los datos de un año): aguanta bien **100 personas a la vez**.

| A la vez | 95 de cada 100 respuestas, en menos de | 95 de cada 100 avisos, en menos de | Peticiones que fallan |
|---|---|---|---|
| 25 | 0,09 s | 0,08 s | 0 |
| 50 | 0,07 s | 0,08 s | 0 |
| 100 | 0,21 s | 0,22 s | 0 |
| 200 | 1,33 s | 4,76 s | 0 |
| 400 | 14,3 s | 8,2 s, y 3.435 no llegan | 1.131 |

- **Con 200** todo funciona, pero ya se espera. **400** son demasiadas: la API se queda sin sus 512 MB y vuelve a arrancar.
- **100 boosters que tiran en el mismo segundo**, con otras 50 personas en la web: todas las tiradas contestadas en 6,2 s, un solo ganador y nada mal. En tres sorteos a la vez, con rondas de 10 segundos, 15 de las 300 tiradas llegaron con su ronda ya cerrada, y se perdieron avisos. Por eso una ronda dura ahora 30 segundos, y se cambia con `SOLO_ROLL_SECONDS` y `GROUP_ROLL_SECONDS`. Con ellos, medido otra vez, ninguna llega tarde: 298 tienen su número y 2 se quedan sin respuesta, porque la API tarda más de 30 segundos en llegar a ellas. Los avisos se siguen perdiendo. Con 50 boosters, los tres sorteos a la vez salen bien: las 150 tiradas contestadas en 6,9 s y ningún aviso perdido.
- **60 clientes para 20 plazas**: 20 tienen plaza, los otros 40 no, y todo acaba en 29 s.
- Todas las cuentas cuadran antes y después.

Lo que pone el límite es la API, que es un solo proceso, y no la base de datos ni la memoria del equipo. Otro procesador puede ser más lento que el de esta medida: repítela en el servidor definitivo.
