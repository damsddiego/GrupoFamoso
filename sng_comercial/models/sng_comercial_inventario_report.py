# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.tools import SQL

from .sng_comercial_sell_report import ZONA_HORARIA


class SngComercialInventarioReport(models.Model):
    _name = 'sng.comercial.inventario.report'
    _description = 'Inventario comercial'
    _auto = False
    _rec_name = 'product_id'
    _order = 'company_id, default_code, id'

    company_id = fields.Many2one('res.company', string='Compañía', readonly=True)
    product_id = fields.Many2one('product.product', string='Producto', readonly=True)
    product_tmpl_id = fields.Many2one('product.template', string='Plantilla de producto', readonly=True)
    default_code = fields.Char(string='Código', readonly=True)
    categ_id = fields.Many2one('product.category', string='Categoría', readonly=True)
    pilar_id = fields.Many2one('product.attribute.value', string='Pilar', readonly=True)
    base_id = fields.Many2one('product.attribute.value', string='Base', readonly=True)
    volumen_id = fields.Many2one('product.attribute.value', string='Volumen', readonly=True)
    litros_unidad = fields.Float(string='Litros por unidad', readonly=True, aggregator=None)
    stock = fields.Float(string='Stock', readonly=True)
    transito = fields.Float(string='Tránsito', readonly=True)
    bodega_grupo = fields.Float(string='Bodega grupo', readonly=True)
    total = fields.Float(string='Total', readonly=True)
    total_litros = fields.Float(string='Total litros', readonly=True)

    @property
    def _table_query(self) -> SQL:
        """Una fila por producto con pilar y compañía. Un producto compartido
        (sin compañía) solo sale en las compañías donde tiene stock o tránsito."""
        return SQL(
            """
            SELECT pp.id * 1000 + c.id                                AS id,
                   c.id                                               AS company_id,
                   pp.id                                              AS product_id,
                   pp.product_tmpl_id                                 AS product_tmpl_id,
                   pp.default_code                                    AS default_code,
                   pt.categ_id                                        AS categ_id,
                   pt.sng_pilar_id                                    AS pilar_id,
                   pt.sng_base_id                                     AS base_id,
                   pt.sng_volumen_id                                  AS volumen_id,
                   COALESCE(pt.sng_litros_unidad, 0)                  AS litros_unidad,
                   COALESCE(s.qty, 0)                                 AS stock,
                   COALESCE(t.qty, 0)                                 AS transito,
                   COALESCE(b.qty, 0)                                 AS bodega_grupo,
                   COALESCE(s.qty, 0) + COALESCE(t.qty, 0) + COALESCE(b.qty, 0) AS total,
                   (COALESCE(s.qty, 0) + COALESCE(t.qty, 0) + COALESCE(b.qty, 0))
                       * COALESCE(pt.sng_litros_unidad, 0)            AS total_litros
              FROM product_product pp
              JOIN product_template pt ON pt.id = pp.product_tmpl_id
              JOIN uom_uom pu          ON pu.id = pt.uom_id
              JOIN res_company c       ON c.id = pt.company_id OR pt.company_id IS NULL
              /* Stock propio en ubicaciones internas */
              LEFT JOIN LATERAL (
                    SELECT SUM(q.quantity) AS qty
                      FROM stock_quant q
                      JOIN stock_location sl ON sl.id = q.location_id
                     WHERE q.product_id = pp.id
                       AND q.company_id = c.id
                       AND sl.usage = 'internal'
                   ) s ON TRUE
              /* Tránsito: pendiente de recibir en órdenes de compra confirmadas */
              LEFT JOIN LATERAL (
                    SELECT SUM((pol.product_qty - pol.qty_received) / lu.factor * pu.factor) AS qty
                      FROM purchase_order_line pol
                      JOIN purchase_order po ON po.id = pol.order_id
                      JOIN uom_uom lu        ON lu.id = pol.product_uom
                     WHERE pol.product_id = pp.id
                       AND po.company_id = c.id
                       AND po.state = 'purchase'
                       AND pol.product_qty > pol.qty_received
                   ) t ON TRUE
              /* Bodega del grupo: misma referencia interna en la compañía bodega */
              LEFT JOIN LATERAL (
                    SELECT SUM(q.quantity) AS qty
                      FROM stock_quant q
                      JOIN stock_location sl  ON sl.id = q.location_id
                      JOIN product_product p2 ON p2.id = q.product_id
                     WHERE c.sng_comercial_bodega_company_id IS NOT NULL
                       AND q.company_id = c.sng_comercial_bodega_company_id
                       AND sl.usage = 'internal'
                       AND p2.default_code = pp.default_code
                   ) b ON TRUE
             WHERE pp.active
               AND pt.active
               AND pt.sng_pilar_id IS NOT NULL
               AND (pt.company_id IS NOT NULL
                    OR COALESCE(s.qty, 0) <> 0
                    OR COALESCE(t.qty, 0) <> 0)
            """
        )

    @api.model
    def _stock_a_fechas(self, companies, fechas):
        """Stock propio de los productos con pilar al empezar cada fecha, antes
        de los movimientos de ese día: {(company_id, product_id, fecha): cantidad}.

        No hay foto histórica del inventario, así que se reconstruye sumando los
        movimientos hechos anteriores a la fecha (hora de Costa Rica) que entran
        o salen de ubicaciones internas. Solo devuelve los productos que tuvieron
        algún movimiento antes de la fecha.
        """
        if not companies or not fechas:
            return {}
        self.env.flush_all()
        self.env.cr.execute(SQL(
            """
            SELECT m.company_id, m.product_id, f.fecha,
                   SUM(CASE WHEN ld.usage = 'internal' THEN 1 ELSE -1 END
                       * m.quantity / mu.factor * pu.factor)
              FROM stock_move m
              JOIN unnest(%(fechas)s::date[]) AS f(fecha)
                   ON (m.date AT TIME ZONE 'UTC' AT TIME ZONE %(tz)s) < f.fecha
              JOIN stock_location ls   ON ls.id = m.location_id
              JOIN stock_location ld   ON ld.id = m.location_dest_id
              JOIN product_product pp  ON pp.id = m.product_id
              JOIN product_template pt ON pt.id = pp.product_tmpl_id
              JOIN uom_uom mu          ON mu.id = m.product_uom
              JOIN uom_uom pu          ON pu.id = pt.uom_id
             WHERE m.state = 'done'
               AND m.company_id IN %(companias)s
               AND pt.sng_pilar_id IS NOT NULL
               AND (ls.usage = 'internal') <> (ld.usage = 'internal')
             GROUP BY m.company_id, m.product_id, f.fecha
            """,
            fechas=list(fechas), tz=ZONA_HORARIA, companias=tuple(companies.ids),
        ))
        return {(company_id, product_id, fecha): cantidad
                for company_id, product_id, fecha, cantidad in self.env.cr.fetchall()}
