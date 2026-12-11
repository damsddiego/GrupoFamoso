# -*- coding: utf-8 -*-
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

# Orígenes de la generación automática anterior (por frecuencia de visita),
# reemplazada por el cronograma de visitas.
ORIGENES_ANTERIORES = ('no_visitado', 'visita_pendiente', 'frecuencia_televentas')


def migrate(cr, version):
    if not version:
        return

    # Los pendientes que dejó la lógica anterior nunca se trabajaron y
    # bloquean los del cronograma (un cliente con pendiente abierto se
    # omite). Se cancelan, lo que también quita sus actividades del call
    # center; con "Reabrir" vuelven a quedar pendientes.
    env = api.Environment(cr, SUPERUSER_ID, {'tracking_disable': True})
    viejos = env['sng.televentas.seguimiento'].search([
        ('estado', '=', 'pendiente'),
        ('origen', 'in', ORIGENES_ANTERIORES),
    ])
    viejos.write({'estado': 'cancelado'})
    _logger.info(
        'sng_control_visitas: %s pendientes de la generación anterior '
        'cancelados', len(viejos))
