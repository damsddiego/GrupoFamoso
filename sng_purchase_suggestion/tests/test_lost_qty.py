# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.sng_purchase_suggestion.models.purchase_suggestion_report import (
    PurchaseSuggestionReport,
)


@tagged("post_install", "-at_install")
class TestLostQty(TransactionCase):
    """La demanda perdida (faltantes de ruteros) es solo informativa: se
    muestra en la columna lost_qty pero no altera demanda ni sugerido."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.producto = cls.env["product.product"].create(
            {"name": "Producto sin stock ni ventas", "is_storable": True, "default_code": "LOST-1"}
        )

    def _reporte(self, productos):
        return self.env["purchase.suggestion.report"].create(
            {
                "company_id": self.company.id,
                "product_ids": [(6, 0, productos.ids)],
                "sales_history_months": 3,
                "coverage_months": 2,
            }
        )

    def _generar(self, reporte, mapa):
        with patch.object(
            PurchaseSuggestionReport, "_get_lost_qty_map", autospec=True, return_value=mapa
        ):
            reporte._generate_lines()

    def test_producto_solo_con_demanda_perdida_aparece(self):
        reporte = self._reporte(self.producto)
        self._generar(reporte, {self.producto.id: 7.0})
        linea = reporte.line_ids.filtered(lambda l: l.product_id == self.producto)
        self.assertEqual(len(linea), 1)
        self.assertEqual(linea.lost_qty, 7.0)
        self.assertEqual(linea.demand_qty, 0.0)
        self.assertEqual(linea.suggested_purchase_qty, 0.0)

    def test_demanda_perdida_no_altera_calculo(self):
        otro = self.env["product.product"].create(
            {"name": "Producto con stock", "is_storable": True, "default_code": "LOST-2"}
        )
        stock = self.env["stock.warehouse"].search(
            [("company_id", "=", self.company.id)], limit=1
        ).lot_stock_id
        self.env["stock.quant"]._update_available_quantity(otro, stock, 10.0)

        sin = self._reporte(otro)
        self._generar(sin, {})
        con = self._reporte(otro)
        self._generar(con, {otro.id: 4.0})

        a, b = sin.line_ids, con.line_ids
        self.assertEqual(b.lost_qty, 4.0)
        self.assertEqual(a.demand_qty, b.demand_qty)
        self.assertEqual(a.suggested_purchase_qty, b.suggested_purchase_qty)
        self.assertEqual(a.available_qty, b.available_qty)

    def test_total_lost_qty(self):
        reporte = self._reporte(self.producto)
        self._generar(reporte, {self.producto.id: 7.0})
        self.assertEqual(reporte.total_lost_qty, 7.0)

    def test_gancho_base_vacio(self):
        reporte = self._reporte(self.producto)
        self.assertEqual(reporte._get_lost_qty_map(self.producto), {})
