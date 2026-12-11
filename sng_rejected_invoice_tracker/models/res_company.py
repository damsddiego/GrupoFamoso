# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    sng_cancelar_rechazada_reemplazada = fields.Boolean(
        string="Cancelar la rechazada cuando se acepte su reemplazo",
        default=False,
        help="Si está activado, cuando Hacienda acepta el documento de reemplazo el sistema "
             "cancela el documento rechazado al que sustituye. Solo se cancela si el rechazado "
             "no tiene pagos ni conciliaciones; si los tiene, queda intacto y se crea una "
             "actividad para trasladarlos al reemplazo.",
    )
