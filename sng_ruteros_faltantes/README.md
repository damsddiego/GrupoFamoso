# SNG Ruteros - Faltantes

Registra la **demanda que los ruteros no pudieron atender por falta de stock**, para que compras y gerencia compren mejor.

## De dónde salen

| Origen | Cuándo | Unicidad |
|---|---|---|
| Tableta | La app bloquea porque el cliente pide más de lo disponible y el vendedor confirma la cantidad que faltó | vendedor + cliente + producto + día (hora CR) |
| Rechazo de Odoo | Odoo rechaza la entrega de una venta de la app por stock negativo | orden + producto |

Si el mismo faltante llega otra vez, **se reemplaza** la cantidad (no se suma).

## Recuperado

En los rechazos, si la orden se termina entregando, lo entregado se descuenta: **Demanda perdida = cantidad perdida − recuperada** (nunca menor que 0). Si la orden se cancela, el faltante queda.

## Dónde se ve

- Inventario → Informes → Faltantes de ruteros (y en Ventas → Informes): tabla dinámica, gráfico y lista. Filtro por defecto: "Sin recuperar".
- **Sugerido de Compras**: columna "Demanda Perdida" del mismo periodo y compañía. Es **informativa**: no cambia la demanda ni el sugerido. También aparecen los productos que solo tienen demanda perdida.

El monto perdido es sin IVA, con el descuento del cliente y sin promociones.
