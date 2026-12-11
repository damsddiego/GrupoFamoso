# Comercial (`sng_comercial`)

App propia para los reportes comerciales de SNG. Todo reporte comercial nuevo vive aquí, no en Ventas, Compras ni en otro módulo. Hoy trae dos reportes: **Sell in / Sell out**, con su inventario comercial y un libro de Excel, y **Ventas por marca**, un libro de Excel por compañía, periodo y marcas.

Depende solo de Odoo Community (`account`, `purchase_stock`, `sale_stock`). Si `sng_invoice_report` está instalado, el reporte de ventas por marca toma de ahí el vendedor, pero no depende de él.

## Qué hace

Para los productos clasificados por pilar, mide por mes y por compañía:

| Concepto | Qué mide | De dónde sale | Fecha que cuenta |
|---|---|---|---|
| **Sell in** | Unidades recibidas de órdenes de compra, menos devoluciones a proveedor | Movimientos de stock hechos ligados a una línea de orden de compra | Recepción, en hora de Costa Rica |
| **Sell out** | Unidades facturadas desde órdenes de venta, menos notas de crédito | Líneas de factura de cliente publicada ligadas a una línea de orden de venta | Fecha de la factura |
| **Monto vendido** | Lo facturado sin impuestos y con descuentos aplicados; las notas de crédito restan | Saldo contable de la línea de factura, en la moneda de la compañía | Fecha de la factura |
| **Clientes** | Clientes distintos con al menos una factura | Cliente comercial de la factura (sucursales y contactos cuentan como uno) | Fecha de la factura |
| **Litros** | Unidades × litros por unidad | Valor del atributo de volumen del producto | — |
| **Inventario inicial** | Stock propio al empezar el mes, antes de su sell in y sell out | Se reconstruye sumando los movimientos de stock anteriores a la fecha | Primer día del mes |
| **Inventario actual** | Stock, tránsito y bodega del grupo al momento de consultar | Existencias, órdenes de compra confirmadas sin recibir y stock de la compañía bodega | Hoy |

Entran solo los productos que tienen valor en el atributo marcado como **pilar**. Al asignarle pilar a un producto, entra solo, sin tocar código.

### Ventas por marca

Lo facturado por una compañía en un periodo, por marca:

| Concepto | De dónde sale |
|---|---|
| **Líneas** | Líneas de producto de facturas (`out_invoice`) y notas de crédito (`out_refund`) publicadas de la compañía, con fecha de factura dentro del periodo (ambos días incluidos). Entran todas, tengan o no orden de venta. |
| **Venta neta** | Saldo contable de la línea (`-balance`): sin IVA, con descuento, en la moneda de la compañía aunque la factura sea en dólares. La nota de crédito resta. |
| **Cantidad** | Cantidad de la línea; en la nota de crédito, negativa. |
| **Docs** | Documentos distintos: una factura con dos productos de la misma marca es un documento y una nota de crédito es otro. |
| **Marca** | Valor del atributo marcado como **marca**: el de la variante y, si la variante no lo trae, el de la plantilla. Sin valor sale «(sin marca)». No se adivina por el nombre del producto. |
| **Vendedor** | `effective_salesperson_id` de la factura (vendedor de la factura o, si no tiene, el asignado al cliente) cuando `sng_invoice_report` está instalado; si no, «(sin vendedor)». |

## Cómo se usa

- **Reportes › Sell in / Sell out**: vista dinámica, gráfico y lista. Se agrupa por mes, pilar, base, volumen, producto, categoría, proveedor o cliente y compañía. El monto vendido es una medida más.
- **Reportes › Inventario comercial**: una fila por producto y compañía con stock, tránsito, bodega del grupo, total y litros.
- **Reportes › Descargar Excel**: pide periodo y compañías y baja el libro. También abre el análisis en pantalla con el mismo periodo.
- **Reportes › Ventas por marca (Excel)**: pide compañía, periodo y marcas (vacío = todas) y baja el libro de ventas por marca, descrito más abajo.

El libro de Excel trae cinco hojas:

| Hoja | Contenido |
|---|---|
| **RESUMEN** | Una fila por mes: litros iniciales, sell in, sell out, monto vendido, clientes, monto por cliente y litros por cliente. |
| **BASE DATOS** | Una fila por producto: clasificación, inventario actual y totales del periodo (sell in, sell out, monto, clientes, proveedores). |
| **POR MES** | Una fila por producto y mes, para tablas dinámicas: inventario inicial, sell in, sell out, monto, precio promedio y clientes. |
| **TABLA** | Por pilar y base: litros de inventario, litros iniciales de cada mes, sell in, sell out, monto y clientes por mes y en total. |
| **Notas** | Cómo se calcula cada dato. |

Tres cosas que conviene saber al leer los números:

- **Los clientes no se suman.** Un cliente compra varios productos y en varios meses, así que cada total de clientes se cuenta aparte. Por eso en BASE DATOS y POR MES la fila Total de esa columna queda vacía, y el total de RESUMEN son los clientes distintos del periodo.
- **El inventario inicial no se suma entre meses** y solo incluye el stock propio: no trae tránsito ni bodega del grupo.
- **Inicial + sell in − sell out no da exacto el inicial del mes siguiente.** El sell out va por fecha de factura y el stock sale al entregar; además hay ajustes, devoluciones y traslados.

El libro de **Ventas por marca** trae cinco hojas. Las cuatro primeras tienen Cantidad, Docs y Venta neta, ordenadas de mayor a menor venta, con fila Total:

| Hoja | Agrupa por |
|---|---|
| **Resumen** | Marca. Si hay ventas de productos sin marca, lo avisa arriba en rosa: sin filtro de marcas, con el monto; con filtro, cuántas líneas quedaron fuera. |
| **Por producto** | Marca, código y producto. |
| **Por cliente** | Cliente y marca. |
| **Por vendedor** | Vendedor y marca. |
| **Detalle** | Una fila por línea: fecha, documento, tipo (Factura o NC), cliente, vendedor, marca, código, producto, cantidad, precio unitario, descuento y venta neta, con autofiltro. |

## Configuración

Menú **Configuración**, visible solo para *Comercial / Administrador*:

1. **Atributos comerciales**: cuál atributo es pilar, base, volumen y marca. Solo puede haber uno por uso. Al instalar (y al actualizar a 18.0.1.3.0, para la marca), el módulo marca los atributos llamados PILAR, BASE, VOLUMEN y MARCA o BRAND si hay exactamente uno de cada nombre; si varios se llaman igual, el único que tenga productos. En producción la marca es el atributo «Brand/Marca» (id 9); el «brand» vacío (id 6) se ignora.
2. **Litros por volumen**: litros por unidad de cada valor del atributo de volumen. El módulo propone el número a partir del nombre («400ml» → 0,4; «60 L» → 60; «ESTAÑÓN» → 208) y deja en 0 lo que no es un volumen. Hay que revisar los que queden en 0.
3. **Ajustes › Bodega del grupo**: por compañía, cuál otra compañía le guarda inventario. Para SAASA es GF. La columna «Bodega grupo» suma el stock de esa compañía con la misma referencia interna.

Permisos:

- **Comercial / Usuario** ve la app y sus reportes. **Comercial / Administrador** además configura. Nadie recibe estos grupos por herencia: se asignan a mano.
- Los reportes respetan las compañías activas del usuario y no requieren permisos de Compras, Inventario ni Facturación. Ventas por marca lee las facturas con `sudo()`, limitado a la compañía elegida, que tiene que estar entre las permitidas del usuario.

Para clasificar productos en bloque hay una plantilla de Excel y un script de carga fuera del módulo, en `sng/karen/` (`generar_plantilla_sell_in_out.py` y `cargar_plantilla_sell_in_out.py`).

## Cómo está programado

### Clasificación comercial (`models/product_attribute.py`, `models/product_template.py`)

- `product.attribute.sng_comercial_rol`: `pilar`, `base`, `volumen` o `marca`. Una restricción impide dos atributos con el mismo uso.
- `product.attribute.value.sng_litros`: litros por unidad. Al crear un valor, o al marcar un atributo como volumen, se propone con `litros_desde_texto()` de `litros.py`, que es una función pura.
- `product.template` guarda cuatro campos calculados y almacenados: `sng_pilar_id`, `sng_base_id`, `sng_volumen_id` y `sng_litros_unidad`. Salen de las líneas de atributo del producto; si una línea tiene varios valores, manda el primero. Están almacenados para que los reportes hagan `JOIN product_template` sin recorrer atributos. La marca no se guarda en la plantilla: el atributo de marca de producción crea variantes, así que el reporte la lee de cada variante.
- `hooks.py` (`marcar_atributos`) marca los atributos existentes por nombre, en cada idioma instalado. Lo llaman `post_init_hook` al instalar y `migrations/18.0.1.3.0/post-migrate.py` al actualizar.

### Sell in / Sell out (`models/sng_comercial_sell_report.py`)

Modelo `sng.comercial.sell.report`, sin tabla propia (`_auto = False` con `_table_query`). Es la unión de dos consultas, ambas limitadas a productos con pilar y con la cantidad convertida a la unidad del producto:

- `_sell_in_query()`: `stock_move` en estado hecho con `purchase_line_id`. Entrar a una ubicación interna suma y salir resta. La fecha se pasa a hora de Costa Rica (`ZONA_HORARIA`).
- `_sell_out_query()`: `account_move_line` de producto, de factura publicada `out_invoice` o `out_refund`, que exista en `sale_order_line_invoice_rel`. Las notas de crédito restan. El monto es `-balance` de la línea.

Campos que conviene conocer:

- `tipo` (`sell_in` / `sell_out`), `cantidad` y `litros` para graficar las dos series juntas; `qty_in`, `litros_in`, `qty_out`, `litros_out` y `monto_out` como medidas separadas.
- `partner_id` es el proveedor en el sell in y el cliente en el sell out.
- `cliente_id` solo viene en facturas: queda vacío en el sell in y en las notas de crédito. Así `count_distinct` sobre ese campo cuenta clientes que compraron.

### Inventario comercial (`models/sng_comercial_inventario_report.py`)

Modelo `sng.comercial.inventario.report`, también con `_table_query`: una fila por producto con pilar y compañía. Un producto compartido (sin compañía) solo sale en las compañías donde tiene stock o tránsito.

- `stock`: existencias en ubicaciones internas de la compañía.
- `transito`: líneas de órdenes de compra confirmadas con cantidad pendiente de recibir.
- `bodega_grupo`: existencias en `res.company.sng_comercial_bodega_company_id` del producto con la misma referencia interna.
- `_stock_a_fechas(companies, fechas)`: devuelve el stock propio al empezar cada fecha. Odoo no guarda fotos del inventario, así que suma los movimientos hechos anteriores a la fecha. Llevado a hoy, da exactamente las existencias actuales.

### Excel (`report/sell_in_out_xlsx.py`, `wizard/sng_comercial_sell_wizard.py`)

- `sell_in_out_xlsx.generar(datos) -> bytes` es lógica pura, sin Odoo: recibe un diccionario y devuelve el archivo. La forma del diccionario está en el encabezado del archivo. Así se prueba sin base de datos.
- El asistente `sng.comercial.sell.wizard` arma ese diccionario en `_datos()` con `_read_group` sobre los dos modelos de reporte, de modo que el Excel siempre cuadra con lo que se ve en pantalla.
- Los clientes distintos se cuentan en `_clientes()` para cada nivel (producto y mes, pilar y base por mes, mes, y periodo), porque no se pueden sumar.
- `_cortes()` define la fecha del inventario inicial de cada mes: el primer día del mes, o el inicio del periodo si este empieza a medio mes.
- La descarga (`wizard/descarga.py`, `descargar()`) crea un adjunto y borra los anteriores del mismo usuario. La usan los dos asistentes.

### Ventas por marca (`report/ventas_marca_xlsx.py`, `wizard/sng_comercial_ventas_marca_wizard.py`)

- `ventas_marca_xlsx.generar(datos) -> bytes` es lógica pura: recibe la lista plana de líneas (forma en el encabezado del archivo) y agrupa en Python para cada hoja. Los totales se escriben como valores.
- El asistente `sng.comercial.ventas.marca.wizard` busca las líneas por ORM con `sudo()` (ver Permisos) en `_todas_las_lineas()`, les pone marca (`_marca()`) y vendedor (`_vendedor()`), filtra por las marcas elegidas en `_filtrar()` y arma el aviso de productos sin marca en `_aviso()`. Sin líneas, `_excel()` avisa con un `UserError`.
- No tiene modelo de análisis en pantalla: es solo el Excel.
- Marca y vendedor se calculan una vez por producto y por factura. Hay un tope de 120.000 líneas por descarga (`_LIMITE_LINEAS`): producción corta los procesos a los 60 s de CPU y en una copia de producción se midieron ~0,25 ms por línea (un mes de GF, 16.700 líneas, 4 s). Si el periodo lo supera, el asistente pide reducirlo.

### Seguridad y menús

- `security/sng_comercial_security.xml`: categoría, los dos grupos y una regla global por modelo de reporte (`company_id` dentro de las compañías activas).
- `security/ir.model.access.csv`: los reportes son de solo lectura; el administrador puede escribir en atributos y valores.
- `views/menus.xml`: menú raíz **Comercial**, con **Reportes** y **Configuración**. El asistente de ventas por marca no tiene regla multi-compañía propia: el límite está en el código (ver Permisos).

## Cómo agregar un reporte

Cada reporte es un conjunto de archivos con el mismo nombre base:

- `models/<reporte>.py`: modelo de análisis (`_auto = False` con `_table_query`) con `company_id`.
- `views/<reporte>_views.xml`: vistas y acción.
- `report/<reporte>_xlsx.py` (opcional): Excel como función pura `generar(datos) -> bytes`.
- `tests/test_<reporte>.py`.
- Una entrada en `views/menus.xml` bajo **Reportes**, una fila en `security/ir.model.access.csv` y su regla multi-compañía en `security/sng_comercial_security.xml`.

Al agregarlo, actualiza este README en el mismo cambio.

## Pruebas

Nunca sobre `prod_gf`. Como el módulo solo depende de Odoo Community, las pruebas corren completas en una base vacía y desechable (unos 3 minutos; fuera de horario de ventas o con `nice`):

```bash
mkdir -p /tmp/addons_comercial && ln -sfn /opt/odoo18/odoo18-custom-addons/sng_comercial /tmp/addons_comercial/
createdb -O odoo18 -E UTF8 -T template0 --lc-collate=C --lc-ctype=C test_sng_comercial
nice -n 19 ionice -c3 ./odoo18-venv/bin/python3 ./odoo18/odoo-bin -d test_sng_comercial \
  --addons-path=/opt/odoo18/odoo18/addons,/tmp/addons_comercial --data-dir=/tmp/data_comercial \
  -i sng_comercial --without-demo=all --test-enable --test-tags /sng_comercial \
  --workers=0 --max-cron-threads=0 --no-http --http-port=8099 --stop-after-init
dropdb test_sng_comercial
```

Son 64 pruebas: la función de litros, la clasificación (con el marcado de la marca), el reporte de sell in y sell out, el inventario, los dos asistentes y los dos Excel. Los documentos de prueba se arman a bajo nivel (un movimiento de stock ligado a una línea de orden de compra, una factura ligada a una línea de orden de venta) para no depender de los flujos de aprobación de cada base.

En una copia de producción también corren, siempre que la copia esté al día con el código, porque las pruebas de sell out publican facturas.

## Límites conocidos

- El sell out solo cuenta facturas ligadas a una orden de venta; una factura hecha a mano no entra.
- Las ventas entre compañías del grupo cuentan como sell out de la que vende y sell in de la que compra.
- La clasificación que se ve es la actual del producto: si se le cambia el pilar, cambia también en los meses anteriores.
- Un producto con pilar pero sin litros por unidad cuenta unidades y 0 litros.
- Ventas por marca: un producto sin el atributo de marca sale como «(sin marca)» aunque su nombre diga la marca; el aviso del Resumen lo muestra para corregirlo en el producto. La marca y el nombre que se ven son los actuales del producto.
- Ventas por marca: un periodo con más de 120.000 líneas (unos siete meses de GF) no se descarga de una vez.
- Ventas por marca: el filtro compara por nombre del valor de marca; dos valores con el mismo nombre en el atributo se tratan como la misma marca.
