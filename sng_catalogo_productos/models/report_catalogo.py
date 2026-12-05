# -*- coding: utf-8 -*-
from odoo import api, models


class ReportCatalogo(models.AbstractModel):
    _name = 'report.sng_catalogo_productos.report_catalogo'
    _description = 'Catálogo de productos (PDF)'

    @api.model
    def _get_report_values(self, docids, data=None):
        docs = self.env['sng.catalogo'].browse(docids)
        # _generar_pdf pasa los datos ya armados para no calcularlos dos veces
        datos = self.env.context.get('sng_catalogo_datos') or {}
        datos = {doc.id: datos.get(doc.id) or doc._datos_pdf() for doc in docs}
        return {
            'doc_ids': docids,
            'doc_model': 'sng.catalogo',
            'docs': docs,
            'datos': datos,
        }
