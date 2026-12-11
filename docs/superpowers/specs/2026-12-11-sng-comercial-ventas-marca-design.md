# Comercial: Excel «Ventas por marca» — diseño

Aprobado por diego el 2026-12-11.

## Para qué

Hoy el reporte de ventas por marca (p. ej. ARMOR y MOTUL de SAASA, octubre 2026) se saca a mano con un script. Diego quiere que cualquiera del grupo Comercial lo descargue desde la app **Comercial**, para cualquier compañía, periodo y marcas, con el mismo formato que `reportes/ventas_armor_motul_saasa_oct_2026/ventas_armor_motul_saasa_oct_2026.xlsx`.

## Qué se construye

Menú **Comercial › Reportes › Ventas por marca (Excel)** → asistente con:

- **Compañía** (una, obligatoria, entre las permitidas del usuario).
- **Desde / Hasta** (fecha de factura, ambas incluidas).
- **Marcas** (valores del atributo marcado como marca; vacío = todas).

**Descargar** genera un xlsx con las cinco hojas del archivo de referencia:

| Hoja | Agrupa por | Columnas |
|---|---|---|
| Resumen | Marca | Cantidad, Docs, Venta neta (₡, sin IVA) + Total |
| Por producto | Marca, Código, Producto | ídem |
| Por cliente | Cliente, Marca | ídem |
| Por vendedor | Vendedor, Marca | ídem |
| Detalle | una fila por línea | Fecha, Documento, Tipo (Factura/NC), Cliente, Vendedor, Marca, Código, Producto, Cantidad, Precio unit., Desc. %, Venta neta (₡), con autofiltro |

Título de Resumen: «<Compañía> — Ventas <marcas o «todas las marcas»>, <desde> al <hasta>».

## Reglas de cálculo

- Líneas de producto (`display_type='product'`) de `out_invoice` y `out_refund` en estado `posted`, de la compañía elegida, con `invoice_date` en el rango.
- Venta neta = `-balance` (moneda de la compañía, sin IVA). La NC resta sola por el signo; la cantidad de NC se resta.
- Vendedor = `account.move.effective_salesperson_id` (factura → asignado del cliente); vacío → «(sin vendedor)».
- Marca = valor activo del atributo marcado como marca en la plantilla. Sin valor → «(sin marca)». **No** se infiere por nombre.
- Si hay ventas «(sin marca)» en el periodo (con el filtro de marcas vacío), el Resumen lo advierte con el monto. Con filtro de marcas, el Resumen advierte cuántas líneas del periodo quedaron fuera por no tener marca.

## Decisiones (de Claude, aceptadas en el diseño)

- Configuración de la marca: nuevo valor `marca` en `product.attribute.sng_comercial_rol` (un solo atributo en toda la base, como pilar/base/volumen); el hook y una migración marcan el atributo llamado «Marca»/«Brand»; si hay varios con ese nombre, el único que tenga productos. En prod hay dos: 6 «brand» (sin productos) y 9 «Brand/Marca» (4.120 plantillas) → se marca el 9. El 9 es `create_variant='always'`: la marca se lee del valor de la variante y, si no tiene, de la línea de la plantilla.
- Vendedor: **sin dependencia nueva** (cambio del 2026-12-11; `sng_invoice_report` arrastra `sales_commission_omax`, `customer_sequence` y `sng_invoice_assigned_salesperson` y rompe las pruebas en base limpia). Se lee `effective_salesperson_id` de la factura si el campo existe (en prod siempre); si no, «(sin vendedor)».
- Excel como función pura en `report/ventas_marca_xlsx.py` (`generar(datos) -> bytes`), sin Odoo, igual que `sell_in_out_xlsx.py`. Sin logo (pedido previo de diego).

## Fuera de alcance

- Tabla dinámica/gráfico en Odoo, stock inicial por mes, salidas que no son venta (ajustes, muestras, feria, entregado sin facturar). Se pueden sumar después.
- Varias compañías en un mismo Excel.

## Restricciones

- Desarrollo en `/opt/odoo18/comercial-develop/sng_comercial`; nada en el árbol vivo hasta el visto bueno (los workers de prod cargan Python de disco).
- Pruebas en base desechable, nunca en `prod_gf`. README del módulo actualizado en el mismo cambio.
- Despliegue: copiar al árbol vivo, `-u sng_comercial` y reciclar workers; lo ejecuta/aprueba diego.

## Queda al criterio de quien construye

Nombres de modelos/campos/archivos siguiendo la convención del README; cómo armar la consulta (SQL directo o ORM `read_group`); orden de filas (venta neta descendente, como el archivo de referencia).
