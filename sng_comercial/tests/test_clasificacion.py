# -*- coding: utf-8 -*-
from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from ..hooks import marcar_atributos
from .common import ComercialCommon


@tagged('post_install', '-at_install')
class TestClasificacion(ComercialCommon):

    def test_la_plantilla_toma_pilar_base_y_volumen(self):
        template = self._producto('Aceite clasificado', 'COM-CLA-1', self.pilar, self.base, self.vol_5).product_tmpl_id
        self.assertEqual(template.sng_pilar_id, self.pilar)
        self.assertEqual(template.sng_base_id, self.base)
        self.assertEqual(template.sng_volumen_id, self.vol_5)
        self.assertEqual(template.sng_litros_unidad, 5.0)

    def test_la_marca_no_cambia_la_clasificacion(self):
        template = self._producto('Aceite con marca', 'COM-CLA-4', self.pilar, volumen=self.vol_5,
                                  marca=self.marca_a).product_tmpl_id
        self.assertEqual(template.sng_pilar_id, self.pilar)
        self.assertEqual(template.sng_litros_unidad, 5.0)

    def test_sin_atributos_queda_vacia(self):
        template = self._producto('Sin clasificar', 'COM-CLA-2').product_tmpl_id
        self.assertFalse(template.sng_pilar_id)
        self.assertFalse(template.sng_volumen_id)
        self.assertEqual(template.sng_litros_unidad, 0.0)

    def test_cambiar_el_valor_o_los_litros_recalcula(self):
        template = self._producto('Aceite cambia', 'COM-CLA-3', self.pilar, volumen=self.vol_5).product_tmpl_id
        linea_pilar = template.attribute_line_ids.filtered(lambda l: l.attribute_id == self.attr['pilar'])
        linea_pilar.value_ids = [Command.set(self.pilar_b.ids)]
        self.assertEqual(template.sng_pilar_id, self.pilar_b)

        self.vol_5.sng_litros = 4.73
        self.assertAlmostEqual(template.sng_litros_unidad, 4.73, places=3)

        linea_pilar.unlink()
        self.assertFalse(template.sng_pilar_id)

    def test_litros_propuestos_al_crear_el_valor(self):
        self.assertEqual(self.vol_5.sng_litros, 5.0)
        self.assertAlmostEqual(self.vol_400.sng_litros, 0.4, places=3)
        manual = self.env['product.attribute.value'].create({
            'name': 'Tambor test 55 gal', 'attribute_id': self.attr['volumen'].id, 'sng_litros': 208.0})
        self.assertEqual(manual.sng_litros, 208.0)

    def test_un_solo_atributo_por_uso(self):
        with self.assertRaises(ValidationError):
            self.env['product.attribute'].create({
                'name': 'Otro pilar', 'create_variant': 'no_variant', 'sng_comercial_rol': 'pilar'})

    def _atributo_con_productos(self, nombre, con_producto=True):
        attribute = self.env['product.attribute'].create({'name': nombre, 'create_variant': 'no_variant'})
        valor = self.env['product.attribute.value'].create({'name': '%s valor' % nombre, 'attribute_id': attribute.id})
        if con_producto:
            self.env['product.template'].create({
                'name': 'Producto con %s' % nombre,
                'attribute_line_ids': [Command.create({
                    'attribute_id': attribute.id, 'value_ids': [Command.set(valor.ids)]})],
            })
        return attribute

    def test_hook_marca_elige_el_atributo_con_productos(self):
        self.attr['marca'].sng_comercial_rol = False
        marca = self._atributo_con_productos('Marca')
        brand = self._atributo_con_productos('BRAND', con_producto=False)
        marcar_atributos(self.env)
        self.assertEqual(marca.sng_comercial_rol, 'marca')
        self.assertFalse(brand.sng_comercial_rol)

    def test_hook_marca_ambiguo_no_marca(self):
        self.attr['marca'].sng_comercial_rol = False
        marca = self._atributo_con_productos('Marca')
        brand = self._atributo_con_productos('Brand')
        marcar_atributos(self.env)
        self.assertFalse(marca.sng_comercial_rol)
        self.assertFalse(brand.sng_comercial_rol)

    def test_hook_no_cambia_una_marca_ya_configurada(self):
        otra = self._atributo_con_productos('Marca')
        marcar_atributos(self.env)
        self.assertEqual(self.attr['marca'].sng_comercial_rol, 'marca')
        self.assertFalse(otra.sng_comercial_rol)

    def test_marcar_volumen_propone_litros(self):
        self.attr['volumen'].sng_comercial_rol = False
        self.vol_400.sng_litros = 0.0
        self.attr['volumen'].sng_comercial_rol = 'volumen'
        self.assertAlmostEqual(self.vol_400.sng_litros, 0.4, places=3)
