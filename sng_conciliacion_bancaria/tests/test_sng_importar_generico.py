# -*- coding: utf-8 -*-
"""Pruebas del control de duplicados en la importación genérica de extractos
(el asistente de Odoo que mapea columnas de un CSV o Excel).

Cada prueba crea su propio diario de banco, así los datos reales no estorban.
"""
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

OPCIONES = {
    'date_format': '%d/%m/%Y',
    'keep_matches': False,
    'encoding': 'utf-8',
    'fields': [],
    'quoting': '"',
    'bank_stmt_import': True,
    'has_headers': True,
    'limit': 2000,
    'skip': 0,
    'separator': ';',
    'float_thousand_separator': ',',
    'float_decimal_separator': '.',
    'advanced': False,
}

PRIMERA_CARGA = [
    ('02/03/2031', 'GENERICO TRANSFERENCIA UNO', 39844.00),
    ('02/03/2031', 'GENERICO TRANSFERENCIA DOS', 88173.00),
    ('05/03/2031', 'GENERICO COMISION', -1500.50),
]
NUEVAS = [
    ('25/03/2031', 'GENERICO TRANSFERENCIA TRES', 120210.00),
    ('30/03/2031', 'GENERICO PLANILLA', -50000.00),
]


@tagged('post_install', '-at_install')
class TestImportarGenerico(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Linea = cls.env['account.bank.statement.line']
        cls.diario = cls._diario('GEN1')

    @classmethod
    def _diario(cls, codigo):
        return cls.env['account.journal'].create({
            'name': 'Banco genérico %s' % codigo, 'code': codigo, 'type': 'bank'})

    def _importar(self, movimientos, diario=None, con_saldo=None, dryrun=False, archivo='extracto.csv'):
        """Importa por el asistente genérico. ``con_saldo`` es el saldo antes
        de la primera fila: agrega la columna de saldo acumulado."""
        diario = diario or self.diario
        filas = ['fecha;descripcion;monto' + (';saldo' if con_saldo is not None else '')]
        saldo = con_saldo
        for fecha, descripcion, monto in movimientos:
            fila = '%s;%s;%.2f' % (fecha, descripcion, monto)
            if con_saldo is not None:
                saldo += monto
                fila += ';%.2f' % saldo
            filas.append(fila)
        asistente = self.env['base_import.import'].create({
            'res_model': 'account.bank.statement.line',
            'file': '\n'.join(filas).encode('utf-8'),
            'file_name': archivo,
            'file_type': 'text/csv',
        }).with_context(default_journal_id=diario.id)
        columnas = ['date', 'payment_ref', 'amount'] + (['balance'] if con_saldo is not None else [])
        opciones = dict(OPCIONES)
        res = asistente.execute_import(columnas, [], opciones, dryrun=dryrun)
        self.assertFalse(res.get('messages'), res.get('messages'))
        return opciones

    def _lineas(self, diario=None):
        return self.Linea.search([('journal_id', '=', (diario or self.diario).id)], order='date, id')

    def test_reimportar_el_mismo_archivo_no_duplica(self):
        self._importar(PRIMERA_CARGA)
        self.assertEqual(self._lineas().mapped('amount'), [39844.0, 88173.0, -1500.5])
        extractos = self._lineas().statement_id
        self.assertEqual(len(extractos), 1)

        with self.assertRaises(UserError) as error:
            self._importar(PRIMERA_CARGA)
        self.assertIn('ya se había importado', str(error.exception))
        self.assertEqual(len(self._lineas()), 3)
        # Tampoco queda un extracto vacío.
        self.assertEqual(
            self.env['account.bank.statement'].search([('journal_id', '=', self.diario.id)]), extractos)

    def test_archivo_acumulado_carga_solo_lo_nuevo(self):
        self._importar(PRIMERA_CARGA)
        opciones = self._importar(PRIMERA_CARGA + NUEVAS, archivo='mes completo.csv')

        lineas = self._lineas()
        self.assertEqual(lineas.mapped('amount'), [39844.0, 88173.0, -1500.5, 120210.0, -50000.0])
        nuevo = lineas[-1].statement_id
        self.assertEqual(nuevo.line_ids.mapped('payment_ref'), ['GENERICO TRANSFERENCIA TRES', 'GENERICO PLANILLA'])
        self.assertEqual(opciones['sng_omitidas']['cantidad'], 3)
        self.assertEqual(opciones['sng_omitidas']['nuevas'], 2)
        self.assertAlmostEqual(opciones['sng_omitidas']['monto'], 126516.5, places=2)
        # Queda el rastro en el historial del diario.
        nota = self.diario.message_ids[0].body
        self.assertIn('mes completo.csv', nota)
        self.assertIn('3 líneas del archivo ya estaban importadas', nota)

    def test_movimientos_identicos_se_cuentan(self):
        """Dos SINPE iguales el mismo día son legítimos: no se toman como
        repetidos entre sí, solo contra lo que el diario ya tiene."""
        sinpe = ('10/03/2031', 'GENERICO SINPE Sin_Descripcion', 5000.00)
        self._importar([sinpe, sinpe])
        self.assertEqual(self._lineas().mapped('amount'), [5000.0, 5000.0])

        # El acumulado trae un tercero idéntico: entra solo ese.
        opciones = self._importar([sinpe, sinpe, sinpe])
        self.assertEqual(self._lineas().mapped('amount'), [5000.0, 5000.0, 5000.0])
        self.assertEqual(opciones['sng_omitidas']['cantidad'], 2)

    def test_descripcion_con_espacios_distintos_es_la_misma(self):
        self._importar([('02/03/2031', 'GENERICO  PAGO   FACTURA', 1000.00)])
        with self.assertRaises(UserError):
            self._importar([('02/03/2031', ' GENERICO PAGO FACTURA ', 1000.00)])
        # Otra fecha, otro monto u otra descripción sí son movimientos nuevos.
        self._importar([
            ('03/03/2031', 'GENERICO PAGO FACTURA', 1000.00),
            ('03/03/2031', 'GENERICO PAGO FACTURA', 1000.01),
            ('03/03/2031', 'GENERICO PAGO FACTURA B', 1000.00),
        ])
        self.assertEqual(len(self._lineas()), 4)

    def test_saldo_inicial_se_corre_con_lo_omitido(self):
        self._importar(PRIMERA_CARGA, con_saldo=1000.0)
        primero = self._lineas().statement_id
        self.assertAlmostEqual(primero.balance_start, 1000.0, places=2)
        self.assertAlmostEqual(primero.balance_end_real, 127516.5, places=2)

        self._importar(PRIMERA_CARGA + NUEVAS, con_saldo=1000.0)
        segundo = self._lineas()[-1].statement_id
        # Arranca donde terminó el anterior, no en el saldo de la primera fila del archivo.
        self.assertAlmostEqual(segundo.balance_start, 127516.5, places=2)
        self.assertAlmostEqual(segundo.balance_end_real, 197726.5, places=2)
        self.assertAlmostEqual(segundo.balance_end, 197726.5, places=2)

    def test_otro_diario_no_cuenta_como_repetido(self):
        self._importar(PRIMERA_CARGA)
        otro = self._diario('GEN2')
        opciones = self._importar(PRIMERA_CARGA, diario=otro)
        self.assertEqual(len(self._lineas(otro)), 3)
        self.assertNotIn('sng_omitidas', opciones)

    def test_probar_no_guarda_pero_avisa(self):
        self._importar(PRIMERA_CARGA)
        mensajes = len(self.diario.message_ids)
        opciones = self._importar(PRIMERA_CARGA + NUEVAS, dryrun=True)
        self.assertEqual(opciones['sng_omitidas']['cantidad'], 3)
        self.assertEqual(len(self._lineas()), 3)
        self.assertEqual(len(self.diario.message_ids), mensajes)
