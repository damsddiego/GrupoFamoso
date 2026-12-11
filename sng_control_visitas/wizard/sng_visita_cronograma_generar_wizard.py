# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class SngVisitaCronogramaGenerarWizard(models.TransientModel):
    _name = 'sng.visita.cronograma.generar.wizard'
    _description = 'Pasar a televentas los no visitados de una semana'

    fecha = fields.Date(
        string='Semana', required=True,
        default=lambda self: self.env['sng.visita.cronograma']
        ._sng_lunes_a_evaluar(fields.Date.context_today(self)),
        help='Cualquier día de la semana a revisar (lunes a domingo).')
    lunes = fields.Date(string='Desde', compute='_compute_semana')
    domingo = fields.Date(string='Hasta', compute='_compute_semana')
    numero_semana = fields.Integer(
        string='Semana del mes', compute='_compute_semana')

    @api.depends('fecha')
    def _compute_semana(self):
        Cronograma = self.env['sng.visita.cronograma']
        Seg = self.env['sng.televentas.seguimiento']
        for wiz in self:
            lunes = Seg._sng_lunes(wiz.fecha) if wiz.fecha else False
            wiz.lunes = lunes
            wiz.domingo = lunes and fields.Date.add(lunes, days=6)
            wiz.numero_semana = (
                Cronograma._sng_numero_semana(lunes) if lunes else 0)

    def action_generar(self):
        self.ensure_one()
        creados = self.env['sng.visita.cronograma']._sng_generar_pendientes(
            self.lunes)
        action = self.env['ir.actions.actions']._for_xml_id(
            'sng_control_visitas.action_sng_televentas_seguimiento')
        action['domain'] = [('id', 'in', creados.ids)]
        action['context'] = {}
        action['display_name'] = _(
            'No visitados semana del %s', self.lunes.strftime('%d/%m/%Y'))
        return action
