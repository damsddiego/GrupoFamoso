# -*- coding: utf-8 -*-
import base64
import io
from unittest.mock import patch

import openpyxl

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import ComercialCommon


@tagged('post_install', '-at_install')
class TestVentasMarcaWizard(ComercialCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.p_motul = cls._producto('Motul asistente 1L', 'COM-VM-1', marca=cls.marca_a)
        cls.p_armor = cls._producto('Armor asistente 1L', 'COM-VM-2', marca=cls.marca_b)
        cls.p_sin = cls._producto('Sin marca asistente', 'COM-VM-3')
        cls.f_inicio = cls._facturar(cls.p_motul, 10, '2032-10-01')
        cls.nc = cls._facturar(cls.p_motul, 2, '2032-10-15', refund=True)
        cls.f_armor = cls._facturar(cls.p_armor, 3, '2032-10-15')
        cls.f_sin = cls._facturar(cls.p_sin, 4, '2032-10-15')
        cls.f_fin = cls._facturar(cls.p_motul, 5, '2032-10-31')
        # Fuera: otro mes, borrador y otra compañía.
        cls._facturar(cls.p_motul, 100, '2032-11-01')
        cls._facturar(cls.p_motul, 200, '2032-10-20', publicar=False)
        # La compañía «bodega» de ComercialCommon no tiene plan de cuentas.
        cls.otra = cls.setup_other_company(name='Comercial ventas marca otra')['company']
        otro = cls._producto('Motul otra compañía', 'COM-VM-4', marca=cls.marca_a, company=cls.otra)
        cls._facturar(otro, 300, '2032-10-20', company=cls.otra, con_ov=False)
        cls.Wizard = cls.env['sng.comercial.ventas.marca.wizard']

    def _wizard(self, marcas=None, desde='2032-10-01', hasta='2032-10-31'):
        return self.Wizard.create({
            'company_id': self.company.id,
            'date_from': desde,
            'date_to': hasta,
            'marca_ids': [Command.set((marcas or self.env['product.attribute.value']).ids)],
        })

    def _por_codigo(self, lineas):
        return {(l['codigo'], l['documento']): l for l in lineas}

    def test_lineas_del_periodo(self):
        lineas = self._wizard()._lineas()
        self.assertEqual(sorted(l['documento'] for l in lineas), sorted(
            (self.f_inicio | self.nc | self.f_armor | self.f_sin | self.f_fin).mapped('name')))
        nc = self._por_codigo(lineas)[('COM-VM-1', self.nc.name)]
        self.assertEqual(nc['tipo'], 'NC')
        self.assertEqual(nc['cantidad'], -2)
        self.assertEqual(nc['neto'], -200)
        self.assertEqual(nc['marca'], 'MARCA TEST A')
        factura = self._por_codigo(lineas)[('COM-VM-2', self.f_armor.name)]
        self.assertEqual((factura['tipo'], factura['cantidad'], factura['neto'], factura['precio']),
                         ('Factura', 3, 300, 100))
        self.assertEqual(self._por_codigo(lineas)[('COM-VM-3', self.f_sin.name)]['marca'], '(sin marca)')

    def test_filtro_de_marcas(self):
        wizard = self._wizard(self.marca_a)
        lineas = wizard._lineas()
        self.assertEqual({l['codigo'] for l in lineas}, {'COM-VM-1'})
        self.assertEqual(sum(l['neto'] for l in lineas), 1300)
        self.assertEqual(wizard._datos()['aviso'],
                         '1 líneas del periodo no tienen marca y quedaron fuera de este reporte.')
        self.assertEqual(wizard._datos()['marcas'], 'MARCA TEST A')

    def test_sin_filtro_avisa_sin_marca(self):
        datos = self._wizard()._datos()
        self.assertEqual(datos['marcas'], 'Todas las marcas')
        self.assertEqual(datos['aviso'], 'Hay ventas por ₡400.00 en 1 líneas de productos sin marca. '
                                         'Asígnales el atributo Marca para que salgan en su marca.')

    def test_variante_toma_su_marca(self):
        self.attr['marca'].sng_comercial_rol = False
        con_variantes = self.env['product.attribute'].create({
            'name': 'Marca con variantes test', 'create_variant': 'always', 'sng_comercial_rol': 'marca'})
        uno, dos = self.env['product.attribute.value'].create([
            {'name': 'VARIANTE UNO', 'attribute_id': con_variantes.id},
            {'name': 'VARIANTE DOS', 'attribute_id': con_variantes.id}])
        template = self.env['product.template'].create({
            'name': 'Plantilla dos marcas', 'default_code': 'COM-VM-5', 'type': 'consu',
            'company_id': self.company.id, 'taxes_id': [Command.clear()],
            'attribute_line_ids': [Command.create({
                'attribute_id': con_variantes.id, 'value_ids': [Command.set((uno | dos).ids)]})],
        })
        self.assertEqual(len(template.product_variant_ids), 2)
        for variante in template.product_variant_ids:
            self._facturar(variante, 1, '2032-10-10')
        marcas = sorted(l['marca'] for l in self._wizard()._lineas() if l['producto'] == 'Plantilla dos marcas')
        self.assertEqual(marcas, ['VARIANTE DOS', 'VARIANTE UNO'])

    def test_neto_en_moneda_de_la_compania(self):
        dolares = self.setup_other_currency('EUR', rates=[('2032-01-01', 0.5)])
        factura = self._facturar(self.p_armor, 1, '2032-10-12', currency=dolares)
        linea = factura.invoice_line_ids
        self.assertNotEqual(linea.price_subtotal, -linea.balance)
        resultado = self._por_codigo(self._wizard()._lineas())[('COM-VM-2', factura.name)]
        self.assertEqual(resultado['neto'], -linea.balance)

    def test_producto_archivado_sigue_saliendo(self):
        self.p_armor.product_tmpl_id.active = False
        lineas = self._wizard()._lineas()
        armor = self._por_codigo(lineas)[('COM-VM-2', self.f_armor.name)]
        self.assertEqual(armor['marca'], 'MARCA TEST B')

    def test_vendedor(self):
        Move = self.env['account.move']
        if 'effective_salesperson_id' not in Move._fields:
            linea = self._por_codigo(self._wizard()._lineas())[('COM-VM-2', self.f_armor.name)]
            self.assertEqual(linea['vendedor'], '(sin vendedor)')
            return
        vendedor = self.env['res.partner'].create({'name': 'Vendedor test VM', 'is_salesperson': True})
        self.f_armor.salesperson_id = vendedor
        linea = self._por_codigo(self._wizard()._lineas())[('COM-VM-2', self.f_armor.name)]
        self.assertEqual(linea['vendedor'], 'Vendedor test VM')

    def test_sin_ventas_avisa(self):
        with self.assertRaises(UserError):
            self._wizard(desde='2025-01-01', hasta='2025-01-31')._excel()

    def test_periodo_demasiado_grande(self):
        wizard = self._wizard()
        with patch.object(type(wizard), '_LIMITE_LINEAS', 3):
            with self.assertRaisesRegex(UserError, 'Reduce el periodo'):
                wizard._excel()

    def test_descarga(self):
        wizard = self._wizard()
        accion = wizard.action_descargar_excel()
        self.assertEqual(accion['type'], 'ir.actions.act_url')
        self.assertIn('download=true', accion['url'])
        adjunto = self.env['ir.attachment'].search([('res_model', '=', wizard._name), ('res_id', '=', wizard.id)])
        self.assertEqual(len(adjunto), 1)
        self.assertIn('Ventas por marca', adjunto.name)
        libro = openpyxl.load_workbook(io.BytesIO(base64.b64decode(adjunto.datas)))
        self.assertEqual(len(libro.sheetnames), 5)

    def test_fechas_invertidas(self):
        with self.assertRaises(ValidationError):
            self._wizard(desde='2032-11-01', hasta='2032-10-01')

    def test_menu_y_acceso(self):
        usuario = self.env['res.users'].create({
            'name': 'Usuario comercial VM', 'login': 'comercial_vm_test',
            'company_id': self.company.id, 'company_ids': [Command.set(self.company.ids)],
            'groups_id': [Command.set([self.env.ref('base.group_user').id,
                                       self.env.ref('sng_comercial.group_sng_comercial_user').id])],
        })
        menu = self.env.ref('sng_comercial.menu_sng_comercial_ventas_marca_wizard')
        self.assertIn(menu.id, self.env['ir.ui.menu'].with_user(usuario)._visible_menu_ids())
        wizard = self.Wizard.with_user(usuario).create({'company_id': self.company.id})
        self.assertTrue(wizard._lineas() is not None)

    def test_compania_no_permitida_no_se_lee(self):
        usuario = self.env['res.users'].create({
            'name': 'Usuario comercial VM 2', 'login': 'comercial_vm_test_2',
            'company_id': self.company.id, 'company_ids': [Command.set(self.company.ids)],
            'groups_id': [Command.set([self.env.ref('base.group_user').id,
                                       self.env.ref('sng_comercial.group_sng_comercial_user').id])],
        })
        wizard = self.Wizard.create({'company_id': self.otra.id, 'date_from': '2032-10-01', 'date_to': '2032-10-31'})
        self.assertTrue(wizard._lineas())
        self.assertEqual(wizard.with_user(usuario)._lineas(), [])
