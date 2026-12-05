# -*- coding: utf-8 -*-
from datetime import date, datetime

from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestFaltante(TransactionCase):
    """Faltantes de ruteros: creación idempotente por uuid (reemplaza la
    cantidad), monto, recuperación por entrega y suma para el Sugerido."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.otra_compania = cls.env["res.company"].create({"name": "Otra compañía faltantes"})
        cls.producto = cls.env["product.product"].create(
            {"name": "Batería prueba", "is_storable": True, "default_code": "FAL-1"}
        )
        cls.cliente = cls.env["res.partner"].create({"name": "Cliente faltante"})
        cls.Faltante = cls.env["sng.ruteros.faltante"]
        cls.bodega = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        )

    def _vals(self, **extra):
        vals = {
            "sng_uuid": "f-1-2-3-20261205",
            "fecha": datetime(2026, 12, 5, 15, 0),
            "company_id": self.company.id,
            "product_id": self.producto.id,
            "partner_id": self.cliente.id,
            "cantidad_perdida": 5.0,
            "cantidad_disponible": 1.0,
            "precio_unitario": 1000.0,
            "origen": "tableta",
            "pantalla": "venta",
            "sng_from_app": True,
        }
        vals.update(extra)
        return vals

    def test_create_idempotente_actualiza(self):
        a = self.Faltante.create(self._vals(cantidad_perdida=5.0))
        b = self.Faltante.create(self._vals(cantidad_perdida=3.0))
        self.assertEqual(a, b)
        self.assertEqual(self.Faltante.search_count([("sng_uuid", "=", "f-1-2-3-20261205")]), 1)
        self.assertEqual(a.cantidad_perdida, 3.0)

    def test_create_lote_mezclado(self):
        existente = self.Faltante.create(self._vals())
        recs = self.Faltante.create(
            [self._vals(cantidad_perdida=2.0), self._vals(sng_uuid="f-otro", cantidad_perdida=4.0)]
        )
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0], existente)
        self.assertEqual(existente.cantidad_perdida, 2.0)
        self.assertEqual(recs[1].cantidad_perdida, 4.0)

    def test_monto_perdido(self):
        f = self.Faltante.create(self._vals(cantidad_perdida=3.0, precio_unitario=1000.0))
        self.assertEqual(f.monto_perdido, 3000.0)

    def _orden(self, pedido):
        return self.env["sale.order"].create(
            {
                "partner_id": self.cliente.id,
                "company_id": self.company.id,
                "order_line": [(0, 0, {"product_id": self.producto.id, "product_uom_qty": pedido})],
            }
        )

    def test_entrega_parcial_de_lo_disponible_no_recupera(self):
        # Pidió 10, había 6: se pierden 4. La oficina entrega solo los 6.
        orden = self._orden(10.0)
        f = self.Faltante.create(
            self._vals(sng_uuid="r-2-1", origen="rechazo_odoo", sale_order_id=orden.id,
                       cantidad_perdida=4.0, precio_unitario=100.0)
        )
        orden.order_line.qty_delivered = 6.0
        f.invalidate_recordset()
        self.assertEqual(f.cantidad_recuperada, 0.0)
        self.assertEqual(f.cantidad_efectiva, 4.0)
        self.assertEqual(f.monto_perdido, 400.0)
        # Llegó stock y se entregaron 8: se recuperan 2
        orden.order_line.qty_delivered = 8.0
        f.invalidate_recordset()
        self.assertEqual(f.cantidad_recuperada, 2.0)
        self.assertEqual(f.cantidad_efectiva, 2.0)
        self.assertEqual(f.monto_perdido, 200.0)

    def test_ids_inexistentes_no_rompen(self):
        f = self.Faltante.create(self._vals(partner_id=2147483000, sale_order_id=2147483000))
        self.assertFalse(f.partner_id)
        self.assertFalse(f.sale_order_id)

    def test_recuperado_por_entrega(self):
        orden = self._orden(5.0)  # no había nada: se pierden las 5
        f = self.Faltante.create(
            self._vals(sng_uuid="r-1-1", origen="rechazo_odoo", pantalla="sincronizacion",
                       sale_order_id=orden.id, cantidad_perdida=5.0)
        )
        self.assertEqual(f.cantidad_efectiva, 5.0)
        orden.order_line.qty_delivered = 2.0
        f.invalidate_recordset()
        self.assertEqual(f.cantidad_recuperada, 2.0)
        self.assertEqual(f.cantidad_efectiva, 3.0)
        orden.order_line.qty_delivered = 9.0
        f.invalidate_recordset()
        self.assertEqual(f.cantidad_recuperada, 5.0)
        self.assertEqual(f.cantidad_efectiva, 0.0)

    def test_lost_qty_map_filtra(self):
        self.Faltante.create(self._vals(sng_uuid="a", cantidad_perdida=4.0))
        self.Faltante.create(self._vals(sng_uuid="b", cantidad_perdida=1.0,
                                        warehouse_id=self.bodega.id))
        # Otra compañía, fuera de rango: no suman
        self.Faltante.create(self._vals(sng_uuid="c", company_id=self.otra_compania.id))
        self.Faltante.create(self._vals(sng_uuid="d", fecha=datetime(2025, 1, 10, 12, 0)))
        reporte = self.env["purchase.suggestion.report"].create(
            {
                "company_id": self.company.id,
                "sales_history_months": 1,
                "coverage_months": 1,
                "date_to": date(2026, 12, 31),
            }
        )
        self.assertEqual(reporte._get_lost_qty_map(self.producto), {self.producto.id: 5.0})

        otra_bodega = self.env["stock.warehouse"].create(
            {"name": "Bodega B", "code": "BFB", "company_id": self.company.id}
        )
        reporte.warehouse_ids = [(6, 0, otra_bodega.ids)]
        # Con filtro de bodega: cuentan los de esa bodega y los sin bodega
        self.assertEqual(reporte._get_lost_qty_map(self.producto), {self.producto.id: 4.0})
