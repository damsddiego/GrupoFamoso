# -*- coding: utf-8 -*-
import io

import openpyxl

from odoo.tests import BaseCase, tagged

from ..report import sell_in_out_xlsx


def _datos():
    return {
        'companias': 'SAASA',
        'periodo': '01/07/2026 al 31/08/2026',
        'corte': 'Datos de Odoo al 01/09/2026 08:00, hora de Costa Rica.',
        'meses': ['2026-07', '2026-08'],
        'filas': [
            {'compania': 'SAASA', 'codigo': 'A1', 'descripcion': 'Aceite 1L', 'base': 'MINERAL', 'pilar': 'MCO',
             'volumen': 1.0, 'stock': 10.0, 'transito': 5.0, 'bodega': 100.0,
             'ini_mes': {'2026-07': 20.0, '2026-08': 60.0},
             'in_mes': {'2026-07': 50.0, '2026-08': 20.0}, 'out_mes': {'2026-07': 8.0, '2026-08': 12.0},
             'monto_mes': {'2026-07': 8000.0, '2026-08': 12600.0},
             'clientes_mes': {'2026-07': 3, '2026-08': 4}, 'clientes': 5,
             'proveedores': 'GF'},
            {'compania': 'SAASA', 'codigo': 'A2', 'descripcion': 'Aceite estañón', 'base': 'MINERAL', 'pilar': 'MCO',
             'volumen': 208.0, 'stock': 2.0, 'transito': 0.0, 'bodega': 0.0,
             'ini_mes': {'2026-08': 1.0},
             'in_mes': {'2026-08': 3.0}, 'out_mes': {'2026-08': 1.0},
             'monto_mes': {'2026-08': 150000.0},
             'clientes_mes': {'2026-08': 1}, 'clientes': 1,
             'proveedores': 'Motul'},
            {'compania': 'SAASA', 'codigo': 'C1', 'descripcion': 'Limpiador 400 ml', 'base': '', 'pilar': 'MC CARE',
             'volumen': 0.4, 'stock': 30.0, 'transito': 0.0, 'bodega': 0.0,
             'ini_mes': {'2026-07': 40.0, '2026-08': 30.0},
             'in_mes': {}, 'out_mes': {'2026-07': 10.0},
             'monto_mes': {'2026-07': 25000.0},
             'clientes_mes': {'2026-07': 2}, 'clientes': 2,
             'proveedores': ''},
        ],
        'clientes_grupo': {
            ('MCO', 'MINERAL'): {'meses': {'2026-07': 3, '2026-08': 4}, 'total': 5},
            ('MC CARE', ''): {'meses': {'2026-07': 2}, 'total': 2},
        },
        'clientes_mes': {'2026-07': 4, '2026-08': 4},
        'clientes_total': 6,
    }


@tagged('post_install', '-at_install')
class TestSellInOutXlsx(BaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        contenido = sell_in_out_xlsx.generar(_datos())
        # data_only: se leen los valores guardados junto a cada fórmula.
        cls.libro = openpyxl.load_workbook(io.BytesIO(contenido), data_only=True)

    def _filas(self, hoja):
        return list(self.libro[hoja].iter_rows(min_row=sell_in_out_xlsx.FIRST + 1, values_only=True))

    def test_hojas(self):
        self.assertEqual(self.libro.sheetnames, ['RESUMEN', 'BASE DATOS', 'POR MES', 'TABLA', 'Notas'])
        self.assertIn('SAASA', self.libro['BASE DATOS']['A1'].value)
        self.assertIn('01/07/2026 al 31/08/2026', self.libro['BASE DATOS']['A1'].value)

    def test_resumen_por_mes(self):
        julio, agosto, total, nota = self._filas('RESUMEN')
        # mes, inicial L, sell in u, sell in L, sell out u, sell out L, monto, clientes, monto/cliente, litros/cliente
        self.assertEqual(julio, ('Julio 2026', 36, 50, 50, 18, 12, 33000, 4, 8250, 3))
        self.assertEqual(agosto, ('Agosto 2026', 280, 23, 644, 13, 220, 162600, 4, 40650, 55))
        # El inventario inicial no se suma; los clientes del total son los distintos del periodo.
        self.assertEqual(total[:9], ('Total', None, 73, 694, 31, 232, 195600, 6, 32600))
        self.assertAlmostEqual(total[9], 232 / 6, places=6)
        self.assertIn('no es la suma de los meses', nota[0])

    def test_base_datos(self):
        filas = self._filas('BASE DATOS')
        self.assertEqual(len(filas), 4)  # 3 productos + total
        a1, a2, c1, total = filas
        # código, base, pilar, descripción, volumen, stock, tránsito, bodega, total, litros,
        # sell in u, sell in L, sell out u, sell out L, sell out monto, clientes, proveedor, compañía
        self.assertEqual(a1[:4], ('A1', 'MINERAL', 'MCO', 'Aceite 1L'))
        self.assertEqual(a1[4:14], (1, 10, 5, 100, 115, 115, 70, 70, 20, 20))
        self.assertEqual(a2[8:14], (2, 416, 3, 624, 1, 208))
        self.assertEqual(c1[8:14], (30, 12, 0, 0, 10, 4))
        self.assertEqual(total[0], 'Total')
        self.assertEqual(total[5:14], (42, 5, 100, 147, 543, 73, 694, 31, 232))
        self.assertEqual((a1[14], a2[14], c1[14], total[14]), (20600, 150000, 25000, 195600))
        # Clientes distintos por producto; no se totalizan.
        self.assertEqual((a1[15], a2[15], c1[15], total[15]), (5, 1, 2, None))
        self.assertEqual(a1[16:18], ('GF', 'SAASA'))

    def test_por_mes(self):
        filas = self._filas('POR MES')
        self.assertEqual(len(filas), 7)  # 3 productos × 2 meses + total
        # inventario inicial unidades / litros, sell in unidades / litros, sell out unidades / litros
        self.assertEqual(filas[0][:2], ('Julio 2026', 'A1'))
        self.assertEqual(filas[0][6:12], (20, 20, 50, 50, 8, 8))
        # monto vendido y precio promedio por unidad
        self.assertEqual(filas[0][12:14], (8000, 1000))
        self.assertEqual((filas[0][14], filas[1][14], filas[4][14], filas[-1][14]), (3, 0, 1, None))
        self.assertEqual(filas[0][15], 'SAASA')
        self.assertEqual(filas[1][:2], ('Julio 2026', 'A2'))
        self.assertEqual(filas[1][6:8], (0, 0))
        self.assertEqual(filas[1][12], 0)
        self.assertIn(filas[1][13], (None, ''))   # sin ventas no hay precio promedio
        self.assertEqual(filas[4][:2], ('Agosto 2026', 'A2'))
        self.assertEqual(filas[4][6:12], (1, 208, 3, 624, 1, 208))
        # El inventario inicial no se totaliza entre meses.
        self.assertEqual(filas[-1][6:12], (None, None, 73, 694, 31, 232))
        self.assertEqual(filas[-1][12:14], (195600, None))

    def test_tabla_por_pilar_y_base(self):
        filas = self._filas('TABLA')
        self.assertEqual(len(filas), 3)  # MC CARE/(sin base), MCO/MINERAL, total
        care, mco, total = filas
        encabezados = next(self.libro['TABLA'].iter_rows(
            min_row=sell_in_out_xlsx.HEAD + 1, max_row=sell_in_out_xlsx.HEAD + 1, values_only=True))
        self.assertEqual(encabezados[2:5], ('LITROS INVENTARIO', 'INV. INICIAL L Julio 2026', 'INV. INICIAL L Agosto 2026'))
        # inventario de hoy, inicial jul, inicial ago
        self.assertEqual(care[:5], ('MC CARE', '(sin base)', 12, 16, 12))
        # inventario, inicial jul, inicial ago, in jul, in ago, in total, out jul, out ago, out total
        self.assertEqual(mco[:2], ('MCO', 'MINERAL'))
        self.assertEqual(mco[2:11], (531, 20, 268, 50, 644, 694, 8, 220, 228))
        self.assertEqual(total[2:11], (543, 36, 280, 50, 644, 694, 12, 220, 232))
        # monto vendido jul, ago y total
        self.assertEqual(encabezados[11:14], ('SELL OUT ₡ Julio 2026', 'SELL OUT ₡ Agosto 2026', 'SELL OUT ₡ TOTAL'))
        self.assertEqual(care[11:14], (25000, 0, 25000))
        self.assertEqual(mco[11:14], (8000, 162600, 170600))
        self.assertEqual(total[11:14], (33000, 162600, 195600))
        # clientes distintos jul, ago y total: el total no es la suma de las filas
        self.assertEqual(encabezados[14:], ('CLIENTES Julio 2026', 'CLIENTES Agosto 2026', 'CLIENTES TOTAL'))
        self.assertEqual(care[14:], (2, 0, 2))
        self.assertEqual(mco[14:], (3, 4, 5))
        self.assertEqual(total[14:], (4, 4, 6))

    def test_datos_de_versiones_anteriores(self):
        """Un dict sin inventario inicial, monto ni clientes no rompe el libro."""
        datos = _datos()
        for fila in datos['filas']:
            fila.pop('ini_mes')
            fila.pop('monto_mes')
            fila.pop('clientes_mes')
            fila.pop('clientes')
        for clave in ('clientes_grupo', 'clientes_mes', 'clientes_total'):
            datos.pop(clave)
        libro = openpyxl.load_workbook(io.BytesIO(sell_in_out_xlsx.generar(datos)), data_only=True)
        primera = next(libro['POR MES'].iter_rows(min_row=sell_in_out_xlsx.FIRST + 1, values_only=True))
        self.assertEqual(primera[6:13], (0, 0, 50, 50, 8, 8, 0))
        self.assertEqual(primera[14], 0)
