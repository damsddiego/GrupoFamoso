# Seguimiento de documentos rechazados por Hacienda (`sng_rejected_invoice_tracker`)

## Qué hace

Cuando Hacienda rechaza una factura o una nota de crédito de cliente, el
documento sigue confirmado en Odoo aunque no tiene validez fiscal. Este módulo:

- reúne los rechazados en un menú propio y muestra el motivo del rechazo;
- crea el documento de reemplazo a partir del rechazado, o liga uno que ya
  existe;
- guarda el historial de intentos de reemplazo y lo mantiene al día con la
  respuesta de Hacienda;
- traslada los pagos del rechazado al reemplazo;
- si la compañía lo activa, **cancela el rechazado cuando Hacienda acepta su
  reemplazo**.

La guía paso a paso para quien factura está en `GUIA_USUARIO.md`.

## Cómo se usa

Menú **Facturación → Clientes → Documentos Rechazados Hacienda**, con dos
submenús: «Documentos Rechazados» e «Historial de Reemplazos». En cada factura o
nota de crédito rechazada aparece la pestaña **Reemplazo Hacienda** con:

| Botón | Qué hace |
|---|---|
| Crear Factura de Reemplazo | Copia el rechazado en borrador, sin datos electrónicos, y lo liga como reemplazo. |
| Vincular Factura Existente | Liga un documento ya aceptado (o no electrónico) como reemplazo. |
| Trasladar Pagos al Reemplazo | Quita los pagos del rechazado y los aplica al reemplazo. |
| Ver Historial Completo | Lista de intentos de reemplazo. |

Un rechazado es todo documento `out_invoice` u `out_refund` con
`state_tributacion = 'rechazado'` o con `einvoice_had_rejection` (lo marca
`cr_electronic_invoice` cuando un rechazado se pasa a borrador).

## Cancelado automático al aceptarse el reemplazo

Se activa por compañía con el check **«Cancelar la rechazada cuando se acepte su
reemplazo»** (`res.company.sng_cancelar_rechazada_reemplazada`), en la pestaña de
facturación electrónica de la compañía, grupo «Documentos rechazados». Nace
apagado.

Con el check activo, el rechazado se cancela cuando su reemplazo vigente queda
válido: confirmado y aceptado por Hacienda, o confirmado y no electrónico
(`tipo_documento = 'disabled'`). Eso ocurre en tres momentos:

1. el cron de Hacienda escribe `state_tributacion = 'aceptado'` en el reemplazo;
2. se liga con «Vincular Factura Existente» un reemplazo que ya es válido;
3. se termina de usar «Trasladar Pagos al Reemplazo».

Reglas:

- **Nota de crédito aplicada.** Una nota de crédito queda aplicada a su factura
  al confirmarse, antes de que Hacienda responda. Al cancelarla, esa aplicación
  pasa a la nota de crédito de reemplazo, para que la factura no vuelva a quedar
  con saldo. Se exige mismo cliente, misma moneda y saldo suficiente en el
  reemplazo.
- **Factura con pagos u otros documentos aplicados.** No se cancela sola. Queda
  como está y se crea una actividad para quien hizo el reemplazo. Tras
  «Trasladar Pagos al Reemplazo» se cancela.
- **Período bloqueado.** No se cancela; se crea la actividad.
- **Todo o nada.** Si la cancelación falla por cualquier motivo (por ejemplo, un
  control de otro módulo), no se mueve nada y se crea la actividad con el
  motivo.
- Solo mira el saldo por cobrar. La línea de impuesto que Odoo concilia entre
  una factura y su reversión se suelta al cancelar, igual que al cancelar a mano.
- La cancelación usa `button_cancel`, el mismo camino del botón, y deja un
  mensaje en el historial del rechazado (y del reemplazo, si heredó una
  aplicación).

No toca los rechazados que ya tenían reemplazo aceptado antes de activar el
check: solo actúa cuando ocurre uno de los tres momentos de arriba.

Es distinto del check de `cr_electronic_invoice` «Cancelar automáticamente
documentos rechazados», que cancela en el momento del rechazo, sin esperar
reemplazo, y nunca cancela una nota de crédito hecha desde una factura.

## Cómo está programado

| Archivo | Contenido |
|---|---|
| `models/account_move.py` | Campos de seguimiento en `account.move`, acciones de la pestaña y el cancelado automático. |
| `models/replacement_history.py` | Modelo `rejected.invoice.replacement.history`: un registro por intento de reemplazo. |
| `models/res_company.py` | El check por compañía. |
| `wizard/link_replacement_wizard.py` | Asistente «Vincular Factura Existente». |
| `views/` | Pestaña en la factura, listas, filtros, menús y el check en la compañía. |
| `security/` | Accesos (facturación lee y escribe; solo el responsable borra) y regla multi-compañía del historial. |
| `migrations/18.0.2.1.0/` | Calcula el motivo de rechazo de los documentos que ya existían. |
| `tests/test_cancelar_reemplazada.py` | Pruebas del cancelado automático. |

### `account.move`

- `rejected_invoice_history_ids`: intentos de reemplazo del rechazado.
- `replaced_by_invoice_id` (calculado): el reemplazo vigente.
- `replaces_invoice_id`: en el reemplazo, apunta al rechazado.
- `fe_replacement_status` (calculado, almacenado): `no_aplica`, `pendiente`,
  `reemplazada`.
- `fe_rejection_detail` (calculado, almacenado): el `DetalleMensaje` del XML de
  respuesta de Hacienda.
- `action_create_replacement_invoice`: copia el documento limpiando los datos
  electrónicos; en notas de crédito conserva la referencia (`invoice_id`,
  código y tipo de documento de referencia, factura no cargada).
- `action_transfer_payments_to_replacement`: mueve solo las conciliaciones que
  vienen de pagos (`origin_payment_id`).
- `write`: cuando cambia `state_tributacion` de un reemplazo, actualiza el estado
  del historial (`accepted` / `rejected`) y, si fue aceptado, llama al cancelado
  automático del rechazado.
- Cancelado automático:
  - `_sng_cancelar_rechazada_reemplazada`: punto de entrada; revisa el check,
    que el documento sea un rechazado y que tenga reemplazo válido; hace todo
    dentro de un `savepoint` para no afectar al cron de Hacienda.
  - `_sng_reemplazo_valido`: el reemplazo vigente, si ya es válido.
  - `_sng_trasladar_aplicacion_nc`: pasa la aplicación de una nota de crédito
    rechazada a su reemplazo.
  - `_sng_bloqueos_cancelar_rechazada`: motivos para no cancelar.
  - `_sng_actividad_cancelar_rechazada`: actividad «Documento rechazado con
    reemplazo aceptado: cancelar», asignada a quien ligó el reemplazo.

### `rejected.invoice.replacement.history`

Un registro por intento: rechazado, reemplazo, número de intento, estado
(`draft`, `linked`, `accepted`, `rejected`, `cancelled`), fecha, usuario y
`is_current`. Solo el intento más reciente es el vigente (`_update_current_flag`).
Al crear o cambiar un registro se sincroniza `replaces_invoice_id` en el
reemplazo, se deja un mensaje en los dos documentos y se llama al cancelado
automático. Un reemplazo ligado fuera de borrador debe estar aceptado por
Hacienda o ser no electrónico.

## Configuración y permisos

- Depende de `account` y `cr_electronic_invoice`.
- El check de cancelado automático se activa compañía por compañía.
- Cancelar por el cron corre como sistema. Al vincular un reemplazo o trasladar
  pagos, la cancelación corre con los permisos del usuario; si no puede
  cancelar, queda la actividad.

## Pruebas

`tests/test_cancelar_reemplazada.py` (etiqueta `post_install`): cancelación al
aceptarse el reemplazo en factura y en nota de crédito, traslado de la
aplicación de una nota de crédito, reemplazo sin saldo suficiente, check
apagado, reemplazo rechazado o en borrador, documento con cobro aplicado y
vinculación de un reemplazo ya válido.

```bash
./odoo18-venv/bin/python3 ./odoo18/odoo-bin -c ./odoo18-test.conf -d test_gf \
  -u sng_rejected_invoice_tracker --test-enable --test-tags /sng_rejected_invoice_tracker \
  --workers=0 --no-http --http-port=8099 --stop-after-init
```

## Límites conocidos

- Solo actúa sobre reemplazos registrados en este módulo. Una nota de crédito
  nueva hecha por fuera no cancela nada hasta que se vincule.
- Una factura rechazada con una nota de crédito aplicada no se cancela sola.
- Un reemplazo no electrónico creado con «Crear Factura de Reemplazo» no dispara
  la cancelación al confirmarse, porque Hacienda nunca lo acepta; hay que
  cancelar el rechazado a mano.
- El reemplazo creado por copia no conserva el vínculo con las líneas de la
  orden de venta.
