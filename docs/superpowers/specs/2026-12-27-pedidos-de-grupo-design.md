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

### Hechos antes, en otros encargos

- **A13:** pago con saldo.
- **A14:** precio de las ofertas.
- **A17:** importación de pedidos por CSV.
- **C9:** hora del aviso de los 60 minutos.
- **D10:** datos privados de un pedido.

### Pendientes

- **Parte 2, invitar:** B1, B2, B3, B4, B5, B7, B8, B10, B11, B12, B13, B14, B15, C6, C12, C16, C20.
- **Parte 3, recuperarse:** C1, C4, C7, D2, C10, C11, C13, C15, D1, D9.
- **Parte 4, pagar:** D4, D7, D8, D13, D14, D15, D16, D17.
- **Fuera de los pedidos de grupo:** C19.

Los números que no aparecen repiten otro hallazgo.
