# Comercial: Excel «Ventas por marca» Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Asistente en la app Comercial que descarga el Excel de ventas por marca (Resumen, Por producto, Por cliente, Por vendedor, Detalle) para una compañía, un rango de fechas y marcas opcionales.

**Architecture:** Nuevo rol `marca` en `product.attribute.sng_comercial_rol`; un `TransientModel` lee las líneas de factura/NC publicadas por ORM y arma una lista plana de dicts; una función pura `ventas_marca_xlsx.generar(datos) -> bytes` agrupa y escribe el libro. Mismo patrón que `sng.comercial.sell.wizard` + `report/sell_in_out_xlsx.py`.

**Tech Stack:** Odoo 18, Python 3, xlsxwriter (escritura), openpyxl (lectura en pruebas).

**Spec:** `/opt/odoo18/odoo18-custom-addons/docs/superpowers/specs/2026-12-11-sng-comercial-ventas-marca-design.md`

## Global Constraints

- Todo se edita en el overlay `/opt/odoo18/comercial-develop/sng_comercial`. **Nunca** en `/opt/odoo18/odoo18-custom-addons/sng_comercial` hasta el visto bueno de diego (los workers de prod cargan Python de disco).
- Sin dependencias nuevas en `__manifest__.py` (sigue `account`, `purchase_stock`, `sale_stock`).
- Versión `18.0.1.3.0`.
- Pruebas nunca sobre `prod_gf`. Base limpia desechable con `nice -n 19 ionice -c3`.
- Textos, nombres de métodos, comentarios y docstrings en español, como el resto del módulo. Excel sin logo; paleta de `sell_in_out_xlsx.py` (`AZUL = '#016E94'`, fuente Calibri).
- Montos: `-balance` (moneda de la compañía, sin IVA). Marca nunca inferida por nombre.
- El overlay no es repo git: en vez de commits por tarea, cada tarea termina con la batería completa en verde. El commit va en `odoo18-custom-addons` al promover (Task 5).

**Comando de pruebas** (en este plan, «correr las pruebas»), desde `/opt/odoo18`:

```bash
mkdir -p /tmp/addons_comercial_dev && ln -sfn /opt/odoo18/comercial-develop/sng_comercial /tmp/addons_comercial_dev/
dropdb --if-exists test_sng_comercial_dev
createdb -O odoo18 -E UTF8 -T template0 --lc-collate=C --lc-ctype=C test_sng_comercial_dev
nice -n 19 ionice -c3 ./odoo18-venv/bin/python3 ./odoo18/odoo-bin -d test_sng_comercial_dev \
  --addons-path=/opt/odoo18/odoo18/addons,/tmp/addons_comercial_dev --data-dir=/tmp/data_comercial_dev \
  -i sng_comercial --without-demo=all --test-enable --test-tags /sng_comercial<:Clase> \
  --workers=0 --max-cron-threads=0 --no-http --http-port=8099 --stop-after-init 2>&1 | grep -E "ERROR|FAIL|tests|Ran"
dropdb test_sng_comercial_dev
```

Éxito = `0 failed, 0 error(s)` en la línea de resumen de pruebas.

## Review Focus

- La marca de prod (atributo 9) es `create_variant='always'`: una plantilla con dos valores de marca da dos variantes y cada una debe caer en su marca, no en la primera de la plantilla.
- Nota de crédito: cantidad y neto negativos, cuenta como documento en «Docs»; una marca solo con NC sale con total negativo, no desaparece.
- Factura en dólares: el neto es el de colones (`-balance`), no `price_subtotal`.
- Producto archivado después de vender sigue saliendo en el periodo.
- Facturas de otra compañía, en borrador o fuera del rango (los bordes `date_from`/`date_to` sí entran) no aparecen.

---

### Task 1: Rol «marca» y su marcado automático

**Files:**
- Modify: `models/product_attribute.py` (`ROLES`)
- Modify: `hooks.py`
- Create: `migrations/18.0.1.3.0/post-migrate.py`
- Modify: `__manifest__.py` (versión `18.0.1.3.0`)
- Modify: `tests/common.py` (`setUpClass`, `_producto`)
- Test: `tests/test_clasificacion.py`

**Interfaces:**
- Produces: `ROLES` incluye `('marca', 'Marca')`; `hooks.marcar_atributos(env) -> None` (lo llaman `post_init_hook` y la migración); en `ComercialCommon`: `cls.attr['marca']`, `cls.marca_a`, `cls.marca_b` (valores «MARCA TEST A»/«MARCA TEST B»), y `_producto(..., marca=None)` que agrega la línea de atributo de marca.

- [ ] **Step 1: Pruebas que fallan** en `tests/test_clasificacion.py`:
  - `test_hook_marca_elige_el_atributo_con_productos`: quita el rol `marca` a quien lo tenga; crea atributo «Marca» (`no_variant`) con un producto que lo usa y atributo «BRAND» sin productos; llama `marcar_atributos(self.env)`; `assertEqual(marca.sng_comercial_rol, 'marca')` y `assertFalse(brand.sng_comercial_rol)`.
  - `test_hook_marca_ambiguo_no_marca`: dos atributos «Marca» y «Brand», ambos con productos → ninguno queda marcado.
  - `test_hook_no_cambia_una_marca_ya_configurada`: con el rol ya asignado a `cls.attr['marca']`, el hook no lo mueve.
- [ ] **Step 2:** Correr las pruebas con `--test-tags /sng_comercial:TestClasificacion` → fallan (`marcar_atributos` no existe).
- [ ] **Step 3: Implementar.**
  - `ROLES` + `('marca', 'Marca')`; ajustar el `help` del campo para mencionar la marca.
  - `hooks.py`: renombrar la lógica a `marcar_atributos(env)`; pilar/base/volumen igual que hoy; marca busca `name =ilike` «MARCA» o «BRAND» (con `with_context(lang='en_US')` y `lang='es_CR'`, unir resultados); si hay más de uno, quedarse con los que tengan `attribute_line_ids`; marcar solo si queda exactamente uno. `post_init_hook(env)` llama `marcar_atributos(env)`.
  - `migrations/18.0.1.3.0/post-migrate.py`: `migrate(cr, version)` crea `api.Environment(cr, SUPERUSER_ID, {})` y llama `marcar_atributos(env)`.
  - `tests/common.py`: `for rol in ('pilar', 'base', 'volumen', 'marca')`, valores `marca_a`/`marca_b`, parámetro `marca` en `_producto`.
- [ ] **Step 4:** Correr todas las pruebas del módulo → verde (las 40 de antes + 3).

### Task 2: Excel puro `ventas_marca_xlsx.generar`

**Files:**
- Create: `report/ventas_marca_xlsx.py`
- Modify: `report/__init__.py`
- Test: `tests/test_ventas_marca_xlsx.py` (`BaseCase`, sin base de datos, como `test_excel.py`)
- Modify: `tests/__init__.py`

**Interfaces:**
- Produces: `generar(datos: dict) -> bytes`, con

```python
datos = {
    'compania': 'SAASA',
    'periodo': '01/10/2026 al 31/10/2026',
    'marcas': 'ARMOR, MOTUL',            # o 'Todas las marcas'
    'corte': 'Datos de Odoo al 11/12/2026 10:00, hora de Costa Rica.',
    'aviso': '',                         # texto de advertencia de productos sin marca, o ''
    'lineas': [{
        'fecha': date, 'documento': str, 'tipo': 'Factura' | 'NC',
        'cliente': str, 'vendedor': str, 'marca': str, 'codigo': str, 'producto': str,
        'cantidad': float,               # negativa en NC
        'precio': float, 'descuento': float,
        'neto': float,                   # -balance, negativo en NC
    }],
}
```

- [ ] **Step 1: Pruebas que fallan** (abrir con `openpyxl.load_workbook(io.BytesIO(...))`), con 4 líneas de ejemplo: 2 facturas MOTUL (mismo documento F1, productos distintos), 1 NC MOTUL (NC1, cantidad −2, neto −200), 1 factura ARMOR (F2):
  - `test_hojas`: `wb.sheetnames == ['Resumen', 'Por producto', 'Por cliente', 'Por vendedor', 'Detalle']`.
  - `test_resumen_por_marca`: título en A1 contiene compañía, marcas y periodo; encabezados `['Marca', 'Cantidad', 'Docs', 'Venta neta (₡, sin IVA)']`; fila MOTUL con Docs = 2 (F1 y NC1) y neto = suma con la NC restada; ordenado por neto descendente; fila «Total» con la suma de todo.
  - `test_aviso_en_resumen`: con `aviso='Hay ventas…'` el texto aparece en la hoja Resumen; con `''` no hay fila de aviso.
  - `test_por_cliente_y_vendedor_agrupan_con_marca`: claves `(cliente, marca)` y `(vendedor, marca)`.
  - `test_detalle`: una fila por línea, encabezados `Fecha, Documento, Tipo, Cliente, Vendedor, Marca, Código, Producto, Cantidad, Precio unit., Desc. %, Venta neta (₡)`, la NC con `Tipo == 'NC'` y neto negativo, autofiltro puesto (`ws.auto_filter.ref`).
- [ ] **Step 2:** Correr con `--test-tags /sng_comercial:TestVentasMarcaXlsx` → falla (módulo no existe).
- [ ] **Step 3: Implementar `generar`.** Agrupar en Python (`defaultdict`) por la clave de cada hoja: cantidad, neto y conjunto de documentos. Formatos como el script de referencia `/tmp/claude-999/-opt-odoo18/e6ae013c-03d7-4ab5-a005-b16d1781dc55/scratchpad/armor_motul_saasa.py` (encabezado azul `#016E94` texto blanco, moneda `₡#,##0.00`, total en negrita con borde superior, fecha `dd/mm/yyyy`), fuente/paleta de `sell_in_out_xlsx.py`. Hoja Resumen: A1 título, A2 `corte`, aviso (si hay) en A3 en rosa `#F84E77`, tabla desde la fila 5.
- [ ] **Step 4:** Correr todas las pruebas → verde.

### Task 3: Asistente y lectura de las ventas

**Files:**
- Create: `wizard/descarga.py`
- Modify: `wizard/sng_comercial_sell_wizard.py` (`action_descargar_excel` usa `descargar`)
- Create: `wizard/sng_comercial_ventas_marca_wizard.py`
- Modify: `wizard/__init__.py`
- Test: `tests/test_ventas_marca_wizard.py` (hereda `ComercialCommon`)
- Modify: `tests/__init__.py`

**Interfaces:**
- Consumes: `ventas_marca_xlsx.generar` (Task 2), `ComercialCommon._producto(..., marca=)`, `_facturar` (Task 1).
- Produces:
  - `descargar(wizard, nombre: str, contenido: bytes) -> dict` (borra adjuntos previos del usuario en ese modelo, crea `ir.attachment`, devuelve `ir.actions.act_url` de descarga). Lógica movida tal cual desde `SngComercialSellWizard.action_descargar_excel`.
  - Modelo `sng.comercial.ventas.marca.wizard` (`TransientModel`, descripción «Descargar ventas por marca»):
    - `company_id` Many2one `res.company`, requerido, default `self.env.company`, dominio `[('id', 'in', self.env.companies.ids)]`.
    - `date_from` (default día 1 del mes actual), `date_to` (default hoy), requeridos; `_check_fechas` igual al del sell wizard.
    - `marca_ids` Many2many `product.attribute.value`, dominio `[('attribute_id.sng_comercial_rol', '=', 'marca')]`.
    - `_marca(product) -> str`: valor de la variante (`product.product_template_attribute_value_ids`) del atributo con rol marca; si no, primer valor de la línea de la plantilla; si no, `'(sin marca)'`.
    - `_vendedor(move) -> str`: `move.effective_salesperson_id.name` si el campo existe en `account.move`, si no o vacío `'(sin vendedor)'`.
    - `_lineas() -> list[dict]`: líneas con el formato de `datos['lineas']` (Task 2), ordenadas por fecha y documento; dominio `move_id.company_id = company_id`, `move_id.move_type in (out_invoice, out_refund)`, `parent_state = posted`, `display_type = product`, `move_id.invoice_date` entre ambas fechas incluidas; filtra por `marca_ids` (nombre) si hay; leer productos con `active_test=False`.
    - `_aviso(lineas_todas) -> str`: sin filtro, si hay líneas `(sin marca)`: «Hay ventas por ₡{neto:,.2f} en {n} líneas de productos sin marca. Asígnales el atributo Marca para que salgan en su marca.»; con filtro: «{n} líneas del periodo no tienen marca y quedaron fuera de este reporte.»; si no, `''`.
    - `_datos() -> dict` (formato Task 2; `marcas` = nombres unidos con «, » o «Todas las marcas»; `corte` igual que el sell wizard).
    - `_excel() -> tuple[str, bytes]`: nombre `'Ventas por marca {compañía} {desde} a {hasta}.xlsx'` (fechas ISO); `UserError('No hay ventas de esas marcas en la compañía y el periodo elegidos.')` si no hay líneas.
    - `action_descargar_excel()` → `descargar(self, *self._excel())`.

- [ ] **Step 1: Pruebas que fallan** (`setUpClass`: productos `p_motul` (marca_a), `p_armor` (marca_b), `p_sin` (sin marca); facturas en `cls.company` del 2026-10-01, 2026-10-15 y 2026-10-31, una NC de `p_motul`, una factura del 2026-11-01, una en borrador, una en `cls.other_company`):
  - `test_lineas_del_periodo`: solo entran las del 1 al 31 de octubre de `cls.company` publicadas; la NC con cantidad y neto negativos y `tipo == 'NC'`.
  - `test_filtro_de_marcas`: `marca_ids = marca_a` → solo `p_motul`; `_aviso` dice «1 líneas del periodo no tienen marca…» (o el número que corresponda).
  - `test_sin_filtro_avisa_sin_marca`: aviso con el neto de `p_sin`.
  - `test_variante_toma_su_marca`: plantilla con atributo de marca `create_variant='always'` y dos valores → cada variante vendida queda en su marca.
  - `test_neto_en_moneda_de_la_compania`: factura en `cls.other_currency` (usar `cls.setup_other_currency('EUR')`) → `neto == -line.balance`, distinto de `price_subtotal`.
  - `test_producto_archivado_sigue_saliendo`: archivar `p_armor` tras facturar → sigue en `_lineas()`.
  - `test_vendedor_sin_campo`: en base limpia (sin `effective_salesperson_id`) → `'(sin vendedor)'`; si el campo existe, poner uno a la factura y comprobar el nombre.
  - `test_sin_ventas_avisa`: periodo de 2025 → `UserError`.
  - `test_descarga`: `action_descargar_excel()` devuelve `act_url` con `download=true` y el adjunto abre con openpyxl con 5 hojas; `SngComercialSellWizard.action_descargar_excel` sigue funcionando (su prueba existente `test_descarga_y_analisis` pasa).
  - `test_fechas_invertidas`: `ValidationError`.
- [ ] **Step 2:** Correr con `--test-tags /sng_comercial:TestVentasMarcaWizard` → falla.
- [ ] **Step 3: Implementar** según la interfaz.
- [ ] **Step 4:** Correr todas las pruebas → verde.

### Task 4: Vista, menú, permisos y README

**Files:**
- Create: `wizard/sng_comercial_ventas_marca_wizard_views.xml` (form con Compañía, Desde, Hasta, Marcas `widget="many2many_tags"`, botones «Descargar Excel» primario y «Cancelar»; acción `action_sng_comercial_ventas_marca_wizard`, `target="new"`)
- Modify: `views/menus.xml` (`menu_sng_comercial_ventas_marca_wizard`, «Ventas por marca (Excel)», bajo Reportes, `sequence="40"`)
- Modify: `security/ir.model.access.csv` (`access_sng_comercial_ventas_marca_wizard_user`, grupo usuario, 1,1,1,1)
- Modify: `__manifest__.py` (`data` con la vista antes de `views/menus.xml`; resumen y descripción mencionan el reporte)
- Modify: `views/configuracion_views.xml` solo si la lista de atributos comerciales filtra por rol en un dominio fijo (que incluya `marca`)
- Modify: `README.md`: «Qué hace», «Cómo se usa», «Configuración» (marcar Marca), nueva subsección «### Ventas por marca (`report/ventas_marca_xlsx.py`, `wizard/sng_comercial_ventas_marca_wizard.py`)» en «Cómo está programado», número de pruebas en «Pruebas», y en «Límites conocidos»: la marca no se infiere por nombre; el vendedor depende de `sng_invoice_report` si está instalado.
- Test: `tests/test_ventas_marca_wizard.py` → `test_menu_y_acceso`: el usuario del grupo Comercial / Usuario ve el menú (`self.env.ref('sng_comercial.menu_sng_comercial_ventas_marca_wizard')` en los menús visibles) y puede crear el asistente.

- [ ] **Step 1:** Prueba `test_menu_y_acceso` → falla.
- [ ] **Step 2:** Implementar vista, menú, acceso, manifiesto y README.
- [ ] **Step 3:** Correr todas las pruebas → verde; anotar el total para el README.

### Task 5: Validación con datos reales en `test_gf` y entrega

**Files:** ninguno nuevo.

- [ ] **Step 1:** Actualizar `test_gf` con el overlay delante (de noche o con `nice`):
  `nice -n 19 ionice -c3 ./odoo18-venv/bin/python3 ./odoo18/odoo-bin -c ./odoo18-test.conf --addons-path=/opt/odoo18/comercial-develop,<addons_path del conf> -u sng_comercial --workers=0 --max-cron-threads=0 --no-http --http-port=8099 --stop-after-init` → sin errores; en el log de la migración, el atributo 9 queda con `sng_comercial_rol='marca'`.
- [ ] **Step 2:** En `odoo-bin shell` sobre `test_gf` (mismo `--addons-path`), crear el asistente para SAASA (3), 2026-10-01 a 2026-10-31, marcas MOTUL y ARMOR del atributo 9; guardar `_excel()` en `/opt/odoo18/reportes/ventas_armor_motul_saasa_oct_2026/validacion_modulo.xlsx`; **sin** `env.cr.commit()`.
- [ ] **Step 3:** Comparar contra SQL directo sobre `test_gf` (mismo filtro, marca solo por atributo 9, `-balance`): totales por marca idénticos al centavo. Diferencia esperada con el Excel de referencia: el MOTUL 800 2T y los 2 ARMOR sin atributo quedan fuera (el aviso del Resumen lo dice).
- [ ] **Step 4:** Entregar a diego: ruta del Excel de validación, comparación de totales, lista de productos sin marca, y los pasos de despliegue (copiar el overlay al árbol vivo, `-u sng_comercial` sobre `prod_gf`, reciclar workers con `kill -INT` uno a uno, commit en `odoo18-custom-addons` con el spec y el plan). Nada de esto se ejecuta sin su visto bueno.
