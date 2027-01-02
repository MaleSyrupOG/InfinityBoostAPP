# Coherencia funcional

**Fecha:** 25 de diciembre de 2026
**Estado:** alcance y decisiones de dinero aceptados por el usuario. Cada corrección se reproduce con una prueba antes de aplicarse
**Rama:** `codex/entorno-local-aislado`, solo en local

Complementa el [diseño visual](2026-12-25-base-visual-design.md). Los hallazgos vienen de una lectura estática. ✓ indica que se confirmó en el código una segunda vez.

## Decisiones de dinero

| N.º | Problema | Decisión |
|---|---|---|
| 15 ✓ | **Hecho (2026-12-28).** Antes: `order_service.py:104-118` fija el 65 % y el 25 % al calcular «Platform Earnings». Los pagos usan `booster_earnings_rate_bp` | Usar siempre la tarifa configurada y los importes ya fijados en el pedido |
| 16 ✓ | `bot/cogs/tickets.py:951-952` anuncia el 65 % del total sin dividir por plazas | Mostrar el importe que devuelve la API |
| 17 | `analytics_service.py:221` y `:843` suman `gold_paid`. `analytics.py:132` y «Platform Earnings» usan `total_gold` | «Ingresos» es el oro cobrado. El contratado se muestra aparte y con su nombre |
| 18 | `/admin payout` (`bot/cogs/admin.py:764`) registra un pago sin confirmación del booster | Se mantiene como excepción con motivo obligatorio y registro de auditoría |

## Correcciones sin impacto en dinero

| N.º | Problema | Corrección |
|---|---|---|
| 1 ✓ | `User.total_completed` nunca se actualiza. Performance, perfil público, insignias y recomendaciones quedan a cero | Calcularlo desde las participaciones completadas |
| 2 ✓ | `CustomOrderForm.tsx:129` navega a `/login`, que no existe. No hay ruta comodín | Usar el inicio de sesión de la cabecera y añadir una página 404 |
| 3 ✓ | `ServiceCard.tsx:41-44` inventa escasez y popularidad a partir del identificador | Retirar las etiquetas |
| 4 | El README describe ruleta, premios diarios, rangos y tarjetas regalo sin pantalla | Describir solo lo que existe |
| 5 | El menú y la API exigen permisos distintos en Applications, Reviews, Audit Log, Webhooks, Partners y Stats Overview | Permiso por entrada, igual al de la API |
| 6 | `AuditLogTab`, `TransactionsTab` y `StatsTab` muestran un error o un 403 como «sin datos» | Estado de error común con reintento y mensaje propio para el 403 |
| 7 | `AdvertiserPaysTab.tsx:793` cita `/confirm-payment`, que el bot no registra | Indicar la confirmación desde la web |
| 8 | `/booster track` (`tickets.py:1541-1545`) no ofrece `waiting_completion` | Añadir la etapa y el cierre por el booster |
| 9 | `boostSteps.ts:7` dice que solo cierra el administrador. La API permite al booster | «Ready to be marked complete» |
| 10 | Una página cambia de nombre entre menú, título y ruta (Payments/Earnings, Available Queue/Queue, Tier Progress/History) | Una sola lista de rutas en el armazón común |
| 11 | **Hecho (2026-12-28)**: la página «Rates & Rewards» sustituye a la pestaña. Antes: `MilestonesTab.tsx` no tiene ruta | Añadir ruta y menú con `MANAGE_TIERS` |
| 12 | `advertiser/MyOrdersPage.tsx:50-55` dice que no hay pedidos cuando un filtro no encuentra resultados | Separar vacío, sin resultados y error |
| 13 | El README cita comandos que no coinciden con el bot | Enlazar a `docs/discord-bot-commands.md` tras contrastarlo |
| 14 | `NotificationToast.tsx` y `Reviews.tsx` no se usan. `/admin/system/services` solo redirige | Retirar los dos componentes y los títulos sobrantes |

## Orden

1. Plan 1A: formatos y colores de estado.
2. Plan 2A: correcciones 1, 2, 3, 6, 7, 9 y 12.
3. Plan 2B, junto al armazón común 1C: 5, 10, 11 y 14.
4. Plan 2C, dinero y Discord: 8, 15, 16, 17 y 18, con pruebas de backend y bot.
5. Bloque 4: 4 y 13.

## Pendiente de comprobar

Textos en español dentro de la interfaz, disponibilidad y disputas en web frente a Discord, acceso de anunciante por rol de Discord, endpoints sin uso y porcentajes de afiliados.
