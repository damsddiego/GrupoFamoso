# -*- coding: utf-8 -*-
from datetime import datetime, time

from odoo import models


class PurchaseSuggestionReport(models.Model):
    _inherit = 'purchase.suggestion.report'

    def _get_lost_qty_map(self, products):
        """Suma la demanda perdida efectiva (descontando lo recuperado) de los
        faltantes de ruteros de la compañía y el periodo del reporte. Si el
        reporte filtra bodegas, cuentan los faltantes de esas bodegas y los
        que no tienen bodega."""
        self.ensure_one()
        if not products:
            return {}
        domain = [
            ('company_id', '=', self.company_id.id),
            ('product_id', 'in', products.ids),
            ('fecha', '>=', datetime.combine(self.date_from, time.min)),
            ('fecha', '<=', datetime.combine(self.date_to, time.max)),
            ('cantidad_efectiva', '>', 0),
        ]
        if self.warehouse_ids:
            domain += ['|', ('warehouse_id', '=', False),
                       ('warehouse_id', 'in', self.warehouse_ids.ids)]
        grupos = self.env['sng.ruteros.faltante'].sudo().read_group(
            domain, ['product_id', 'cantidad_efectiva:sum'], ['product_id'])
        return {
            g['product_id'][0]: g['cantidad_efectiva']
            for g in grupos if g.get('product_id')
        }
