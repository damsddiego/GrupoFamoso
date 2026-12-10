# Comercial (`sng_comercial`)

App propia para los reportes comerciales de SNG. Todo reporte comercial nuevo vive aquí, no en Ventas, Compras ni en otro módulo. Hoy trae un reporte: **Sell in / Sell out**, con su inventario comercial y un libro de Excel.

Depende solo de Odoo Community (`account`, `purchase_stock`, `sale_stock`); no usa otros módulos SNG.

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

## Cómo se usa

- **Reportes › Sell in / Sell out**: vista dinámica, gráfico y lista. Se agrupa por mes, pilar, base, volumen, producto, categoría, proveedor o cliente y compañía. El monto vendido es una medida más.
- **Reportes › Inventario comercial**: una fila por producto y compañía con stock, tránsito, bodega del grupo, total y litros.
- **Reportes › Descargar Excel**: pide periodo y compañías y baja el libro. También abre el análisis en pantalla con el mismo periodo.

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

## Configuración

Menú **Configuración**, visible solo para *Comercial / Administrador*:

1. **Atributos comerciales**: cuál atributo es pilar, base y volumen. Solo puede haber uno por uso. Al instalar, el módulo marca los atributos llamados PILAR, BASE y VOLUMEN si hay exactamente uno de cada nombre.
2. **Litros por volumen**: litros por unidad de cada valor del atributo de volumen. El módulo propone el número a partir del nombre («400ml» → 0,4; «60 L» → 60; «ESTAÑÓN» → 208) y deja en 0 lo que no es un volumen. Hay que revisar los que queden en 0.
3. **Ajustes › Bodega del grupo**: por compañía, cuál otra compañía le guarda inventario. Para SAASA es GF. La columna «Bodega grupo» suma el stock de esa compañía con la misma referencia interna.

Permisos:

- **Comercial / Usuario** ve la app y sus reportes. **Comercial / Administrador** además configura. Nadie recibe estos grupos por herencia: se asignan a mano.
- Los reportes respetan las compañías activas del usuario y no requieren permisos de Compras ni de Inventario.

Para clasificar productos en bloque hay una plantilla de Excel y un script de carga fuera del módulo, en `sng/karen/` (`generar_plantilla_sell_in_out.py` y `cargar_plantilla_sell_in_out.py`).

## Cómo está programado

### Clasificación comercial (`models/product_attribute.py`, `models/product_template.py`)

- `product.attribute.sng_comercial_rol`: `pilar`, `base` o `volumen`. Una restricción impide dos atributos con el mismo uso.
- `product.attribute.value.sng_litros`: litros por unidad. Al crear un valor, o al marcar un atributo como volumen, se propone con `litros_desde_texto()` de `litros.py`, que es una función pura.
- `product.template` guarda cuatro campos calculados y almacenados: `sng_pilar_id`, `sng_base_id`, `sng_volumen_id` y `sng_litros_unidad`. Salen de las líneas de atributo del producto; si una línea tiene varios valores, manda el primero. Están almacenados para que los reportes hagan `JOIN product_template` sin recorrer atributos.
- `hooks.py` (`post_init_hook`) marca los atributos existentes por nombre al instalar.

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
- La descarga crea un adjunto y borra los anteriores del mismo usuario.

### Seguridad y menús

- `security/sng_comercial_security.xml`: categoría, los dos grupos y una regla global por modelo de reporte (`company_id` dentro de las compañías activas).
- `security/ir.model.access.csv`: los reportes son de solo lectura; el administrador puede escribir en atributos y valores.
- `views/menus.xml`: menú raíz **Comercial**, con **Reportes** y **Configuración**.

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

Son 40 pruebas: la función de litros, la clasificación, el reporte de sell in y sell out, el inventario, el asistente y el Excel. Los documentos de prueba se arman a bajo nivel (un movimiento de stock ligado a una línea de orden de compra, una factura ligada a una línea de orden de venta) para no depender de los flujos de aprobación de cada base.

En una copia de producción también corren, siempre que la copia esté al día con el código, porque las pruebas de sell out publican facturas.

## Límites conocidos

- El sell out solo cuenta facturas ligadas a una orden de venta; una factura hecha a mano no entra.
- Las ventas entre compañías del grupo cuentan como sell out de la que vende y sell in de la que compra.
- La clasificación que se ve es la actual del producto: si se le cambia el pilar, cambia también en los meses anteriores.
- Un producto con pilar pero sin litros por unidad cuenta unidades y 0 litros.
