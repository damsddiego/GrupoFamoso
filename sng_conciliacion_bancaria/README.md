# SNG Conciliación Bancaria con IA (`sng_conciliacion_bancaria`)

Ayuda a conciliar el banco en Contabilidad. Hace tres cosas:

1. **Importa extractos** del BAC y del Banco Nacional sin mapear columnas, y **evita duplicados** al importar por cualquier vía.
2. **Deja cada línea montada**: cliente identificado y pago o factura sugeridos, con su nivel de confianza y el motivo.
3. **Aprende** de cada conciliación qué texto del banco corresponde a qué cliente.

**Nada se concilia solo.** El módulo solo propone; la decisión siempre es de la persona, en el widget de conciliación nativo de Odoo (Enterprise).

Depende de `account_accountant` y `account_bank_statement_import_csv`.

## Cómo se usa

### 1. Importar el extracto

Desde **Contabilidad → tablero → diario del banco → Importar archivo**. El módulo reconoce el formato por el contenido del archivo:

| Archivo | Qué pasa |
|---|---|
| **BAC**, «Detalle de movimientos» (xlsx) | Entra directo, sin mapear columnas. La cuenta del archivo debe ser la del diario. Trae saldo inicial y final. |
| **Banco Nacional** (csv separado por `;`) | Entra directo. El archivo no trae número de cuenta ni saldos: vale el diario desde el que se importa. |
| **Cualquier otro** Excel o CSV (por ejemplo BCR, o un archivo armado a mano) | Sigue el asistente nativo de Odoo, donde se eligen las columnas. |

**Reimportar no duplica**, en ninguno de los tres casos:

- BAC y BN: cada línea lleva un identificador (`banco-referencia-fecha-monto`) y las que ya existen se saltan.
- Importación genérica: se compara cada fila con lo que el diario ya tiene, por fecha, monto y descripción. Un archivo acumulado del mes carga solo lo nuevo; sale un aviso en pantalla con cuántas líneas se omitieron y queda una nota en el historial del diario. Si todas las líneas ya existían, el archivo se rechaza con «Este archivo ya se había importado».

### 2. Revisar las sugerencias

Las líneas de crédito reciben una sugerencia: al instante las directas y en unos minutos las ambiguas, que van a una cola de IA.

| Sugerencia | Significado |
|---|---|
| **Pago registrado** | La línea corresponde a un pago ya capturado en Odoo (por ejemplo, de la app de ruteros). Al conciliar, el pago pasa a «Pagado». |
| **Factura abierta** | No hay pago registrado, pero el monto cuadra con facturas abiertas del cliente. |
| **Revisar** | Se identificó al cliente pero no hay cruce exacto. |
| **Sin coincidencia** | Sin pistas: trabajo manual. |

### 3. Conciliar

Por cualquiera de las dos puertas:

- **Contabilidad → Conciliación** (widget nativo): cada línea abre con el cliente y la contrapartida sugerida ya montados, si el motor nativo no encontró nada por su cuenta. La tarjeta muestra la sugerencia y hay filtros «Sugerido: …» e «IA en cola». Se revisa y se valida una por una.
- **Conciliación IA → Líneas del extracto**: trabajo en lote, con las columnas Sugerencia, Confianza y Motivo. El botón «2 · Conciliar lo sugerido» aplica las sugerencias de pago y de factura de las líneas seleccionadas; «1 · Sugerir con IA (no concilia)» recalcula a demanda.

Conciliar en lote usa el mismo motor del widget, así que el resultado es idéntico a hacerlo a mano y se deshace desde el widget.

### 4. Aprendizajes

**Conciliación IA → Aprendizajes** muestra qué texto del banco (alias de SINPE, nombre o cédula del TEF) quedó asociado a qué cliente. Ahí se corrige, se desactiva un alias equivocado o se agrega uno a mano. El botón «Aprender del histórico» lo llena con las conciliaciones que ya existen.

## Reglas y límites

- **Solo cruza contra pagos desde julio de 2026** (parámetro `sng_conciliacion_bancaria.fecha_inicio`). Antes de esa fecha los pagos se registraban directo contra la cuenta del banco, sin transitoria, y no hay nada contra qué conciliar.
- **El archivo del BAC no siempre lista todos los movimientos.** Planillas y pagos masivos aparecen solo en su «Cuadro de Resumen». El importador lo detecta y avisa cuánto falta; esos movimientos se registran a mano.
- **Límite del control de duplicados en la importación genérica.** Dos movimientos idénticos el mismo día son legítimos y se cuentan: si el archivo trae tres y el diario ya tiene dos, entra el tercero. Pero un archivo que **no** sea acumulado y traiga un movimiento idéntico a otro ya cargado ese día se toma por repetido y se omite. El aviso y la nota del diario permiten detectarlo; esa línea habría que agregarla a mano.
- **Archivos de más de 2 000 filas** se importan por tandas en el asistente genérico; el control compara cada tanda contra lo ya guardado, incluidas las tandas anteriores del mismo archivo.
- **Suspenso igual a la transitoria.** Si el diario usa como cuenta de suspenso la misma transitoria de sus pagos, las sugerencias de pago se montan pero no aparece el botón Validar. El importador lo avisa; hay que poner en el diario una cuenta de suspenso distinta.
- **Permiso:** grupo «Conciliación bancaria (IA)», asignado a mano, más los permisos normales de contabilidad para usar el widget.

## Cómo está programado

### Importación de BAC y BN (`models/sng_importar.py`)

Hereda `account.journal` y se engancha al importador nativo:

- `_sng_detectar_formato(data)` decide por el contenido: un xlsx con la celda «Producto» en las primeras filas es BAC; un texto cuyo encabezado contiene `fechaMovimiento` es BN.
- `_import_bank_statement()` marca el contexto (`sng_formato_banco`, `sng_sin_barrido`) y `_check_file_format()` evita que esos archivos pasen por el mapeo de columnas.
- `_parse_bank_statement_file()` arma el extracto con `_sng_parse_bac()` o `_sng_parse_bn()`. Valida la cuenta (`_sng_validar_iban`: los dígitos del nombre del diario deben estar en el IBAN del archivo) y la cuenta de suspenso (`_sng_validar_suspense`).
- El identificador de cada línea es `unique_import_id = {BAC|BN}-{referencia}-{fecha}-{monto en céntimos}`. El importador nativo le antepone el diario y descarta las repetidas; además se revisan las líneas del asistente anterior, que no llevan ese prefijo.
- `_create_bank_statements()` calcula las sugerencias en el mismo momento y agrega los avisos del archivo a las notificaciones. Si el cálculo falla, la importación no se cae.

En esas funciones no se debe llamar `uid`, `user`, `cr` ni `context` a una variable local: cuando no hay idioma en el contexto (pruebas, tareas programadas), `_()` busca al usuario en variables con esos nombres y falla.

### Control de duplicados de la importación genérica (`models/sng_importar_generico.py`)

Hereda `base_import.import`, que es el asistente de mapeo de columnas:

- `_parse_import_data()` corre después del nativo y, si es una importación de extracto, llama a `_sng_omitir_lineas_ya_importadas()`.
- La identidad de un movimiento es fecha + monto a dos decimales + descripción sin diferencias de espacios (`_clave`). Se cuentan las líneas que el diario ya tiene en el rango de fechas del archivo y se salta una fila del archivo por cada una.
- Si el archivo trae columna de saldo, el saldo inicial del extracto se corre con el monto omitido, para que empate con el extracto anterior.
- Si no queda ninguna fila nueva, lanza `UserError` y no se crea nada, ni siquiera un extracto vacío.
- `execute_import()` envía el aviso en pantalla y, si la importación quedó hecha, deja la nota en el historial del diario (`_sng_avisar_lineas_omitidas`).

### Sugerencias (`models/sng_matching.py`)

Campos `sng_*` sobre `account.bank.statement.line`: `sng_sugerencia`, `sng_pago_id`, `sng_factura_ids`, `sng_confianza`, `sng_motivo`, `sng_ia`, `sng_ia_pendiente` y los de apoyo para mostrar el pago y los totales.

Orden del cruce para cada línea de crédito:

1. **Heurística sin IA** (`_sng_heuristica`): monto exacto contra pagos con transitoria pendiente dentro de una ventana de fechas, desempatado por cédula («TEF DE:»), teléfono de SINPE, nombre parecido o número de factura en la descripción. Si no hay pago, facturas abiertas con saldo exacto. Si solo se identifica al cliente, queda en «Revisar».
2. **IA** (`_sng_ia_un_lote`): solo para las líneas ambiguas, en lotes de 20. Solo elige entre candidatos reales que le pasa el servidor, y el servidor valida los ids que devuelve.

Cómo se dispara:

- Al importar BAC o BN, en el mismo momento.
- Al crear una línea de crédito por cualquier otra vía (`create`), que dispara el barrido en vez de esperar la hora.
- `_sng_cron_barrido`, cada hora, sobre las líneas sin sugerencia.
- `_sng_cron_ia`, la cola de IA, disparada por lo anterior.

Los cruces de cliente van por SQL directo, porque en esta base `res.partner.company_id` es calculado sin almacenar (`base_multi_company`) y las búsquedas del ORM que lo ordenan o filtran fallan.

### Conciliar y widget nativo

- `accion_sng_conciliar` usa `bank.rec.widget` (`new → _action_add_new_amls → _action_validate`), el mismo motor del widget Enterprise.
- `bank.rec.widget._action_trigger_matching_rules` está sobrescrito: si el motor nativo no montó nada, monta los apuntes de la sugerencia (`_sng_amls_sugeridas`, que se revalidan al abrir). Nunca marca `matching_rules_allow_auto_reconcile`, así que la tarea nativa de conciliación automática no valida una sugerencia de este módulo.
- La insignia y los filtros heredan las vistas Enterprise del widget en `views/sng_bank_rec_widget_views.xml`. Si una actualización de Odoo las mueve, el error queda aislado en ese archivo.

### Aprendizaje (`models/sng_alias.py`)

Modelo `sng.conciliacion.alias`: alias, tipo (alias de SINPE, nombre de TEF, cédula), cliente, aciertos y origen.

- Al validar una conciliación (`_action_validate`) se aprende la asociación entre el texto del banco y el cliente; al deshacerla (`action_undo_reconciliation`) el contador baja.
- Con dos o más aciertos, la sugerencia sale con confianza alta.
- Un alias asociado a tres o más clientes distintos es texto genérico y se desactiva.
- Lo aprendido lo usan la heurística, la IA como candidato extra y `_retrieve_partner`, que autocompleta el cliente en el widget nativo.
- La tabla es global entre compañías: quien paga es la misma persona sin importar a cuál compañía le pague.

### IA y parámetros

| Parámetro | Para qué |
|---|---|
| `sng_ruteros_pagos.anthropic_api_key` | Clave que se usa primero. |
| `sng_conciliacion_bancaria.anthropic_api_key` | Clave de respaldo. |
| `sng_conciliacion_bancaria.anthropic_model` | Modelo; por defecto `claude-opus-4-8`. |
| `sng_conciliacion_bancaria.fecha_inicio` | Desde cuándo se cruza contra pagos; `2026-07-01`. |

Costo estimado: entre 2 y 3 dólares por extracto mensual completo; nada si solo se usan las sugerencias instantáneas.

### Menús y seguridad

- Menú raíz **Conciliación IA**, con **Líneas del extracto** y **Aprendizajes**.
- `security/sng_conciliacion_security.xml`: el grupo «Conciliación bancaria (IA)». Las acciones verifican el grupo con `_sng_verificar_grupo`.

## Pruebas

Nunca sobre `prod_gf`. Necesitan Enterprise y datos reales, así que corren en la copia `test_gf`:

```bash
./odoo18-venv/bin/python3 ./odoo18/odoo-bin -c ./odoo18-test.conf -d test_gf \
  --test-enable --test-tags /sng_conciliacion_bancaria \
  --workers=0 --max-cron-threads=0 --no-http --http-port=8099 --stop-after-init
```

| Archivo | Qué cubre |
|---|---|
| `tests/test_sng_importar.py` | Detección de formato e importación de BAC y BN sin duplicar. |
| `tests/test_sng_importar_generico.py` | Control de duplicados del asistente genérico: reimportación, archivo acumulado, movimientos idénticos, saldo inicial, otro diario y modo de prueba. |
| `tests/test_sng_alias.py` | Aprendizaje y uso de alias. |
| `tests/test_sng_barrido.py` | Barrido automático de sugerencias. |
| `tests/test_sng_widget.py` | Integración con el widget nativo. |

Estado al 2026-12-10 en `test_gf`: 37 pruebas, 32 pasan. Las 5 que fallan ya fallaban antes de agregar el control de duplicados y están sin revisar: cuatro de `test_sng_alias.py` (dos por «no puede eliminar un apunte publicado» y dos en las que la línea no queda conciliada) y `test_sng_barrido.py::test_crear_credito_dispara_barrido`.

## Arreglos hechos fuera del módulo

Quedaron en otros árboles cuando se construyó este módulo:

- `cr_electronic_invoice/models/account_move.py`: en lote, `super().action_post()` publicaba todo el conjunto dentro del ciclo; ahora publica solo el registro.
- Parche al core en `account/models/account_move.py` (`_sng_xmlrpc_partner_replacement`): ordenaba por `res.partner.company_id`, que no está almacenado; ahora ordena en Python.
- La cuenta de suspenso 0.1112 era de tipo «fuera de balance» y bloqueaba crear líneas de extracto; se pasó a activo circulante.
