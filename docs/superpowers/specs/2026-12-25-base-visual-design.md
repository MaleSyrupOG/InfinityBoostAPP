# Bloque 1 · Base visual coherente

**Fecha:** 25 de diciembre de 2026
**Estado:** diseño aprobado en conversación, pendiente de revisión por escrito
**Rama:** `codex/entorno-local-aislado`, solo en local, sin push ni pull request

## Objetivo

Que Infinity Boost se vea y se comporte como un solo producto en las 42 pantallas revisadas, para usarlo como demo técnica. Se conservan la identidad (fondo oscuro, dorado y púrpura), las funciones y los textos en inglés.

## Punto de partida

Auditoría del 25 de diciembre con cinco perfiles, a 1440 × 900 y 390 × 844.

| Hallazgo | Evidencia | Consecuencia |
|---|---|---|
| Las clases globales anulan las utilidades | `.btn-primary`, `.card`, `.input` y `.select` están fuera de `@layer` en `src/index.css`. Un buscador con `pl-9` calcula 16 px de margen en lugar de 36 | Iconos sobre el texto, desplegables de 984 px, botones partidos en dos líneas |
| Las fuentes no cargan en local | La política de seguridad de `local/gateway.conf` bloquea `fonts.googleapis.com` | Se ven Georgia y la fuente del sistema |
| Un estado tiene varios colores | «Confirmed» es verde en `utils/admin.ts` y azul en los otros dos paneles. «In Progress» es azul, naranja o cian | El color no informa |
| Formatos de oro distintos | Al menos 11 versiones de `formatGold`, sin idioma fijo | Conviven `8125g` y `40.625g` |
| Tres armazones casi iguales | La cabecera de booster y la de anunciante solo difieren en rutas y nombres | Cada arreglo hay que repetirlo |
| Texto con poco contraste | `text-gray-500` da 3,95:1 y `text-gray-600` 2,53:1 sobre las tarjetas. Hay 294 usos | Por debajo del 4,5:1 de WCAG AA |
| Accesibilidad | Los paneles no tienen `h1`, el zoom móvil está bloqueado y no se respeta «reducir movimiento» | Navegación con teclado y lector de pantalla limitada |
| Emojis como iconos | 31 archivos | Aspecto distinto en cada sistema |

## Diseño

### 1. Cimientos

- `.btn-primary`, `.btn-secondary`, `.card`, `.input`, `.select` y la fuente de `h1` y `h2` pasan a `@layer components` o `@layer base`. Así las utilidades de cada pantalla vuelven a mandar.
- Cinzel e Inter se sirven desde la propia app con `@fontsource-variable/cinzel` y `@fontsource-variable/inter` (licencia OFL-1.1). Se retiran los enlaces a Google Fonts.
- Colores con nombre según su función: `surface`, `surface-raised`, `line`, `ink`, `ink-muted`, `success`, `warning`, `danger` e `info`. El texto secundario cumple 4,5:1.
- `prefers-reduced-motion` desactiva las animaciones y se permite el zoom.

### 2. Componentes comunes en `src/components/ui/`

| Componente | Responsabilidad |
|---|---|
| `Button` | Variantes `primary`, `secondary`, `ghost` y `danger`, dos tamaños, estado de carga |
| `Field`, `Input`, `Select`, `SearchInput` | Etiqueta, ayuda y error asociados al control |
| `Card` | Superficie, borde y espaciado |
| `StatusBadge` | Único mapa de estados de pedido y grupo |
| `Dialog` | Foco inicial, foco retenido, Escape y retorno del foco |
| `PageHeader` | `h1`, descripción y acciones |
| `StatCard` | Métrica con icono y tendencia opcional |

`DataTable`, `SlidePanel`, `ConfirmAction`, `DateRangePicker` y `EmptyState` se conservan y adoptan estos componentes por dentro. No se añade una librería de componentes.

### 3. Formatos

`src/utils/format.ts` es la única fuente. Usa siempre `en-US`.

- `formatGold(40625)` devuelve `40,625g`.
- `formatGoldCompact(1500000)` devuelve `1.5M gold` para tarjetas del catálogo.
- `formatDateTime` y `formatDate` sustituyen a las copias locales.
- `formatQuotedGold(0)` devuelve `TBD` y se reserva para precios sin fijar. Un cobro de cero muestra `0g`.

### 4. Un armazón para los tres paneles

`src/components/shell/DashboardShell.tsx` recibe la navegación, el título de cada ruta, las métricas y los permisos. Administrador, booster y anunciante solo aportan su configuración. Se mantienen los permisos por sección, los contadores, la guía de bienvenida (`data-walkthrough`) y los límites de error. El detalle de un pedido muestra su número en lugar del identificador interno.

### 5. Migración por zonas

Administración, booster, anunciante, cliente y páginas públicas, en ese orden. Cada zona tiene su propio plan y termina con todas las pruebas en verde.

Los planes se ejecutan en orden: 1A cimientos (capas, fuentes, contraste, formatos y colores de estado), 1B componentes comunes, 1C armazón y 1D a 1H zonas. El [plan 1A](../plans/2026-12-25-base-visual-1a-cimientos.md) está escrito. Los demás se escriben al cerrar el anterior, sobre el código resultante.

## Comprobaciones

- Comprobación de tipos y compilación.
- Batería simulada completa, y pruebas con API real en una base temporal. La demo del usuario conserva sus 20 pedidos.
- Pruebas nuevas para la capa de estilos, los formatos, los colores de estado, el diálogo y el armazón.
- Las pruebas que localizan elementos por clase CSS pasan a usar rol, etiqueta o texto y mantienen lo que comprueban.
- Capturas de las 42 pantallas antes y después, en los dos tamaños.
- Sin desplazamiento horizontal a 390 px y un solo `h1` por pantalla.

## Fuera de alcance

Cifras y reseñas inventadas de la portada, datos de demo y el fallo que devuelve a la portada al superar el límite de peticiones (bloque 2). Funciones de IA. README y arquitectura (bloque 4). Cambios en la API, la base de datos, el bot, Companion o los addons.

## Riesgos

- **Cambio visual al ordenar las capas.** Utilidades que hoy no hacen nada empezarán a aplicarse. Se revisan las 42 pantallas justo después de ese cambio, antes de seguir.
- **Regresiones en pagos.** Se modifica la presentación, no las llamadas ni los cálculos. Las pruebas de pagos se ejecutan en cada zona que los toca.
