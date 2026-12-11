# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api

from odoo.addons.sng_comercial.hooks import marcar_atributos


def migrate(cr, version):
    """18.0.1.3.0 agrega el uso «marca»: marca el atributo Marca/Brand existente."""
    marcar_atributos(api.Environment(cr, SUPERUSER_ID, {}))
