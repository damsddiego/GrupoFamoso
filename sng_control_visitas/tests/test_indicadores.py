# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import ControlVisitasCommon


@tagged('post_install', '-at_install', 'sng_control_visitas')
class TestIndicadoresCliente(ControlVisitasCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.metric = cls.env['regalarte.customer.metric'].create({
            'partner_id': cls.cliente.id,
            'company_id': cls.company.id,
            'currency_id': cls.company.currency_id.id,
            'customer_previous_month_sales': 150000.0,
            'customer_current_month_sales': 20000.0,
            'customer_quarterly_avg_sales': 120000.0,
            'customer_dpp_days': 35.5,
            'customer_monthly_collection_avg': 90000.0,
        })
        cls.otra_company = cls.env['res.company'].create({'name': 'Otra Cía Test'})

    def test_muestra_indicadores_de_la_compania(self):
        seg = self._seguimiento()
        self.assertEqual(seg.metric_id, self.metric)
        self.assertEqual(seg.metric_venta_mes_anterior, 150000.0)
        self.assertEqual(seg.metric_venta_mes_actual, 20000.0)
        self.assertEqual(seg.metric_promedio_trimestral, 120000.0)
        self.assertEqual(seg.metric_dpp_dias, 35.5)
        self.assertEqual(seg.metric_cobranza_mensual, 90000.0)

    def test_contacto_usa_indicadores_del_cliente_comercial(self):
        contacto = self.env['res.partner'].create({
            'name': 'Contacto Uno', 'parent_id': self.cliente.id})
        seg = self._seguimiento(partner=contacto)
        self.assertEqual(seg.metric_id, self.metric)

    def test_otra_compania_no_mezcla(self):
        seg = self._seguimiento(company_id=self.otra_company.id,
                                responsable_id=False)
        self.assertFalse(seg.metric_id)
        self.assertEqual(seg.metric_venta_mes_anterior, 0.0)

    def test_sin_indicadores(self):
        seg = self._seguimiento(partner=self.cliente2)
        self.assertFalse(seg.metric_id)
        self.assertEqual(seg.metric_dpp_dias, 0.0)

    def test_televentas_sin_permisos_contables_los_ve(self):
        self.assertFalse(self.natalia.has_group('account.group_account_readonly'))
        seg = self._seguimiento().with_user(self.natalia)
        seg.invalidate_recordset()
        self.assertEqual(seg.metric_venta_mes_anterior, 150000.0)
        self.assertEqual(seg.metric_dpp_dias, 35.5)
        datos = seg.web_read({'metric_venta_mes_anterior': {},
                              'metric_actualizacion': {}})
        self.assertEqual(datos[0]['metric_venta_mes_anterior'], 150000.0)
