# -*- coding: utf-8 -*-
import io
from datetime import date

import openpyxl

from odoo.tests import BaseCase, tagged

from ..report import ventas_marca_xlsx


def _linea(documento, tipo, marca, codigo, producto, cantidad, neto, cliente='Cliente 1', vendedor='Vendedor 1'):
    return {
        'fecha': date(2026, 10, 5), 'documento': documento, 'tipo': tipo,
        'cliente': cliente, 'vendedor': vendedor, 'marca': marca, 'codigo': codigo, 'producto': producto,
        'cantidad': cantidad, 'precio': 100.0, 'descuento': 0.0, 'neto': neto,
    }


def _datos(aviso=''):
    return {
        'compania': 'SAASA',
        'periodo': '01/10/2026 al 31/10/2026',
        'marcas': 'ARMOR, MOTUL',
        'corte': 'Datos de Odoo al 11/12/2026 10:00, hora de Costa Rica.',
        'aviso': aviso,
        'lineas': [
            _linea('F1', 'Factura', 'MOTUL', 'M1', 'Motul 1L', 10, 1000.0),
            _linea('F1', 'Factura', 'MOTUL', 'M2', 'Motul 4L', 5, 2000.0, cliente='Cliente 2'),
            _linea('NC1', 'NC', 'MOTUL', 'M1', 'Motul 1L', -2, -200.0, vendedor='Vendedor 2'),
            _linea('F2', 'Factura', 'ARMOR', 'A1', 'Armor 1L', 3, 900.0),
        ],
    }


def _libro(datos):
    return openpyxl.load_workbook(io.BytesIO(ventas_marca_xlsx.generar(datos)))


@tagged('post_install', '-at_install')
class TestVentasMarcaXlsx(BaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.libro = _libro(_datos())

    def _encabezados(self, hoja):
        return [c for c in next(self.libro[hoja].iter_rows(
            min_row=ventas_marca_xlsx.HEAD + 1, max_row=ventas_marca_xlsx.HEAD + 1, values_only=True)) if c]

    def _filas(self, hoja):
        return list(self.libro[hoja].iter_rows(min_row=ventas_marca_xlsx.FIRST + 1, values_only=True))

    def test_hojas(self):
        self.assertEqual(self.libro.sheetnames, ['Resumen', 'Por producto', 'Por cliente', 'Por vendedor', 'Detalle'])

    def test_titulo_legible(self):
        celda = self.libro['Resumen']['A1']
        self.assertEqual(celda.value, 'SAASA — Ventas ARMOR, MOTUL, 01/10/2026 al 31/10/2026')
        self.assertTrue(celda.alignment.wrap_text)
        self.assertEqual(self.libro['Por cliente']['A1'].value,
                         'SAASA — Ventas ARMOR, MOTUL, 01/10/2026 al 31/10/2026 — Por cliente')
        todas = _datos()
        todas['marcas'] = 'Todas las marcas'
        self.assertEqual(_libro(todas)['Resumen']['A1'].value,
                         'SAASA — Ventas de todas las marcas, 01/10/2026 al 31/10/2026')

    def test_resumen_por_marca(self):
        self.assertEqual(self._encabezados('Resumen'), ['Marca', 'Cantidad', 'Docs', 'Venta neta (₡, sin IVA)'])
        motul, armor, total = self._filas('Resumen')
        # MOTUL: F1 y NC1 son dos documentos; la NC resta cantidad y monto.
        self.assertEqual(motul, ('MOTUL', 13, 2, 2800))
        self.assertEqual(armor, ('ARMOR', 3, 1, 900))
        self.assertEqual(total, ('Total', 16, None, 3700))

    def test_aviso_en_resumen(self):
        con_aviso = _libro(_datos(aviso='Hay ventas por ₡500.00 en 1 líneas de productos sin marca.'))
        textos = [c for fila in con_aviso['Resumen'].iter_rows(max_row=ventas_marca_xlsx.HEAD, values_only=True)
                  for c in fila if c]
        self.assertIn('Hay ventas por ₡500.00 en 1 líneas de productos sin marca.', textos)
        sin_aviso = [c for fila in self.libro['Resumen'].iter_rows(max_row=ventas_marca_xlsx.HEAD, values_only=True)
                     for c in fila if c]
        self.assertFalse([t for t in sin_aviso if 'sin marca' in str(t)])

    def test_por_producto(self):
        self.assertEqual(self._encabezados('Por producto'),
                         ['Marca', 'Código', 'Producto', 'Cantidad', 'Docs', 'Venta neta (₡, sin IVA)'])
        filas = self._filas('Por producto')
        self.assertEqual(filas[0], ('MOTUL', 'M2', 'Motul 4L', 5, 1, 2000))
        self.assertEqual(filas[1], ('ARMOR', 'A1', 'Armor 1L', 3, 1, 900))
        self.assertEqual(filas[2], ('MOTUL', 'M1', 'Motul 1L', 8, 2, 800))
        self.assertEqual(filas[3][0], 'Total')

    def test_por_cliente_y_vendedor_agrupan_con_marca(self):
        clientes = {fila[:2]: fila[2:] for fila in self._filas('Por cliente')[:-1]}
        self.assertEqual(clientes, {
            ('Cliente 1', 'MOTUL'): (8, 2, 800), ('Cliente 2', 'MOTUL'): (5, 1, 2000),
            ('Cliente 1', 'ARMOR'): (3, 1, 900)})
        vendedores = {fila[:2]: fila[2:] for fila in self._filas('Por vendedor')[:-1]}
        self.assertEqual(vendedores, {
            ('Vendedor 1', 'MOTUL'): (15, 1, 3000), ('Vendedor 2', 'MOTUL'): (-2, 1, -200),
            ('Vendedor 1', 'ARMOR'): (3, 1, 900)})

    def test_detalle(self):
        self.assertEqual(self._encabezados('Detalle'), [
            'Fecha', 'Documento', 'Tipo', 'Cliente', 'Vendedor', 'Marca', 'Código', 'Producto',
            'Cantidad', 'Precio unit.', 'Desc. %', 'Venta neta (₡)'])
        filas = self._filas('Detalle')
        self.assertEqual(len(filas), 4)
        nc = filas[2]
        self.assertEqual(nc[1:3], ('NC1', 'NC'))
        self.assertEqual(nc[8], -2)
        self.assertEqual(nc[11], -200)
        self.assertEqual(filas[0][0].date(), date(2026, 10, 5))
        self.assertTrue(self.libro['Detalle'].auto_filter.ref)
