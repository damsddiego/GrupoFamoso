# -*- coding: utf-8 -*-
"""Control de duplicados en la importación genérica de extractos.

Cuando el archivo no es del BAC ni del Banco Nacional, el Importar del diario
abre el asistente de Odoo que mapea las columnas de un CSV o Excel. Ese camino
no pone ``unique_import_id`` ni revisa si la línea ya existe: reimportar un
archivo, o uno que cubra fechas ya cargadas, creaba todo de nuevo.

Aquí se quitan del archivo las líneas que el diario ya tiene, comparando
fecha + monto + descripción. Se cuentan repeticiones: si el archivo trae dos
movimientos idénticos y el diario ya tiene uno, entra solo el segundo. Así un
archivo acumulado del mes carga únicamente lo nuevo.

Límite conocido: un archivo que NO sea acumulado y traiga un movimiento
idéntico a otro ya cargado ese mismo día se toma como repetido. Queda el aviso
en pantalla y en el historial del diario para detectarlo.
"""
from collections import Counter

from odoo import _, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_round


def _clave(fecha, monto, descripcion):
    """Identidad de un movimiento: fecha, monto a dos decimales y descripción
    sin diferencias de espacios."""
    return (fields.Date.to_date(fecha), float_round(float(monto or 0.0), 2),
            ' '.join(str(descripcion or '').split()))


class BaseImport(models.TransientModel):
    _inherit = 'base_import.import'

    def _parse_import_data(self, data, import_fields, options):
        data = super()._parse_import_data(data, import_fields, options)
        journal_id = self._context.get('default_journal_id')
        if not journal_id or not options.get('bank_stmt_import'):
            return data
        return self._sng_omitir_lineas_ya_importadas(
            data, import_fields, options, journal_id)

    def _sng_omitir_lineas_ya_importadas(self, data, import_fields, options,
                                         journal_id):
        """Devuelve solo las filas que el diario todavía no tiene y deja en
        ``options['sng_omitidas']`` el resumen de las que se saltaron."""
        if not data or 'date' not in import_fields \
                or 'amount' not in import_fields:
            return data
        i_fecha = import_fields.index('date')
        i_monto = import_fields.index('amount')
        i_desc = import_fields.index('payment_ref') \
            if 'payment_ref' in import_fields else None

        claves = []
        for fila in data:
            try:
                claves.append(_clave(
                    fila[i_fecha], fila[i_monto],
                    fila[i_desc] if i_desc is not None else ''))
            except (TypeError, ValueError):
                claves.append(None)  # fila ilegible: que la valide Odoo
        fechas = [clave[0] for clave in claves if clave and clave[0]]
        if not fechas:
            return data

        existentes = Counter()
        lineas = self.env['account.bank.statement.line'].sudo().search_read(
            [('journal_id', '=', journal_id),
             ('date', '>=', min(fechas)), ('date', '<=', max(fechas))],
            ['date', 'amount', 'payment_ref'])
        for linea in lineas:
            existentes[_clave(
                linea['date'], linea['amount'], linea['payment_ref'])] += 1

        nuevas, omitidas = [], []
        for fila, clave in zip(data, claves):
            if clave and existentes[clave] > 0:
                existentes[clave] -= 1
                omitidas.append(clave)
            else:
                nuevas.append(fila)
        if not omitidas:
            return data
        if not nuevas:
            raise UserError(_(
                'Este archivo ya se había importado: sus %(n)s líneas ya '
                'existen en este diario (del %(desde)s al %(hasta)s), así '
                'que no se duplicó nada.',
                n=len(omitidas),
                desde=min(fechas).strftime('%d/%m/%Y'),
                hasta=max(fechas).strftime('%d/%m/%Y')))

        monto_omitido = sum(clave[1] for clave in omitidas)
        # El saldo inicial se calculó con la primera fila del archivo; las
        # filas saltadas ya están en extractos anteriores.
        valores = options.get('statement_vals') or {}
        if 'balance_start' in valores:
            valores['balance_start'] += monto_omitido
        options['sng_omitidas'] = {
            'cantidad': len(omitidas),
            'nuevas': len(nuevas),
            'monto': monto_omitido,
            'desde': min(clave[0] for clave in omitidas),
            'hasta': max(clave[0] for clave in omitidas),
        }
        return nuevas

    def execute_import(self, fields, columns, options, dryrun=False):
        res = super().execute_import(fields, columns, options, dryrun=dryrun)
        omitidas = options.get('sng_omitidas')
        if omitidas and options.get('bank_stmt_import'):
            self._sng_avisar_lineas_omitidas(
                omitidas, registrar=not dryrun and bool(res.get('ids')))
        return res

    def _sng_avisar_lineas_omitidas(self, omitidas, registrar):
        """Aviso en pantalla y, si la importación quedó hecha, nota en el
        historial del diario."""
        mensaje = _(
            '%(cantidad)s líneas del archivo ya estaban importadas en este '
            'diario (del %(desde)s al %(hasta)s) y se omitieron para no '
            'duplicarlas. Líneas nuevas: %(nuevas)s.',
            cantidad=omitidas['cantidad'], nuevas=omitidas['nuevas'],
            desde=omitidas['desde'].strftime('%d/%m/%Y'),
            hasta=omitidas['hasta'].strftime('%d/%m/%Y'))
        self.env.user._bus_send('simple_notification', {
            'type': 'warning',
            'title': _('Líneas ya importadas'),
            'message': mensaje,
            'sticky': True,
        })
        if registrar:
            diario = self.env['account.journal'].browse(
                self._context.get('default_journal_id'))
            diario.message_post(body=_(
                'Importación de «%(archivo)s»: %(mensaje)s',
                archivo=self.file_name or '', mensaje=mensaje))
