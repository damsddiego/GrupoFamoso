# -*- coding: utf-8 -*-
import logging
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)

TZ_DEFECTO = 'America/Costa_Rica'


class SngVisitaZona(models.Model):
    """Zona del cronograma de visitas: un grupo de rutas del sistema.

    El cronograma de gerencia habla de zonas ("ZONA SUR", "CARRETERA /
    COSTANERA") que agrupan varias rutas (`sng.sales.route`). Una ruta puede
    estar en varias zonas: el agente del cronograma separa a quién le toca.
    """

    _name = 'sng.visita.zona'
    _description = 'Zona de visita'
    _order = 'name'

    name = fields.Char(string='Zona', required=True)
    route_ids = fields.Many2many(
        'sng.sales.route', string='Rutas',
        help='Rutas de clientes que el agente recorre cuando le toca esta '
             'zona.')
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('name_uniq', 'unique(name)', 'Ya existe una zona con ese nombre.'),
    ]


class SngVisitaCronograma(models.Model):
    """Cronograma mensual de visitas: qué zona recorre cada agente en la
    semana 1, 2, 3 y 4 del mes, por compañía.

    Cada domingo los clientes de la zona de la semana que no tuvieron visita
    registrada en la app pasan a Seguimiento de televentas.
    """

    _name = 'sng.visita.cronograma'
    _description = 'Cronograma de visitas por agente'
    _order = 'company_id, sequence, id'

    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True, index=True,
        default=lambda self: self.env.company)
    vendedor_id = fields.Many2one(
        'res.partner', string='Agente', required=True, index=True,
        domain="[('is_salesperson', '=', True)]")
    zona_semana_1 = fields.Many2one('sng.visita.zona', string='Semana 1')
    zona_semana_2 = fields.Many2one('sng.visita.zona', string='Semana 2')
    zona_semana_3 = fields.Many2one('sng.visita.zona', string='Semana 3')
    zona_semana_4 = fields.Many2one('sng.visita.zona', string='Semana 4')
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('agente_compania_uniq', 'unique(company_id, vendedor_id)',
         'El agente ya tiene cronograma en esta compañía.'),
    ]

    # ------------------------------------------------------------- semanas

    @staticmethod
    def _sng_numero_semana(lunes):
        """Número de semana del mes (1 a 5) de la semana que empieza `lunes`.

        La semana es del mes en que cae su jueves: así la semana que arranca
        el lunes 30 de noviembre es la semana 1 de diciembre.
        """
        jueves = lunes + timedelta(days=3)
        return (jueves.day - 1) // 7 + 1

    @staticmethod
    def _sng_lunes_a_evaluar(hoy):
        """Lunes de la última semana que ya terminó o termina hoy (domingo)."""
        fecha = hoy - timedelta(days=6)
        return fecha - timedelta(days=fecha.weekday())

    def _sng_zona_semana(self, numero):
        """Zona de la semana; la semana 5 repite la 1 (el patrón alterna)."""
        self.ensure_one()
        return self['zona_semana_%s' % (1 if numero == 5 else numero)]

    # ---------------------------------------------------------- generación

    @api.model
    def _sng_generar_pendientes(self, lunes, publicar=True):
        """Pasa a televentas los clientes que tocaba visitar en la semana que
        empieza `lunes` y no tienen visita registrada en la app.

        A un cliente le toca visita si su agente en la compañía es el del
        cronograma y su ruta está en la zona de esa semana. Visitado es
        cualquier visita real al cliente en esa compañía entre el lunes y el
        domingo. No se crea otro pendiente si el cliente ya tiene uno
        abierto en la compañía, así que repetir la semana no duplica.
        """
        self = self.with_context(tz=self.env.user.tz or TZ_DEFECTO)
        Seg = self.env['sng.televentas.seguimiento']
        Linea = self.env['sng.control.visitas.linea']
        Visita = self.env['sng.ruteros.visita']
        lunes = Seg._sng_lunes(lunes)
        domingo = lunes + timedelta(days=6)
        numero = self._sng_numero_semana(lunes)
        hoy = fields.Date.context_today(self)
        semana_tv = max(lunes + timedelta(days=7), Seg._sng_lunes(hoy))

        creados = Seg.browse()
        for company in self.search([]).company_id:
            lineas = self.search([('company_id', '=', company.id)])
            # (agente, ruta) -> zona de esta semana
            asignacion = {}
            for linea in lineas:
                zona = linea._sng_zona_semana(numero)
                for ruta in zona.route_ids:
                    asignacion[(linea.vendedor_id.id, ruta.id)] = zona
            if not asignacion:
                continue

            partners, _ultimas = Linea._sng_clientes_maestros(company)
            esperados = {}  # partner_id -> zona
            for partner in partners.with_company(company):
                zona = asignacion.get((partner.assigned_salesperson_id.id,
                                       partner.sales_route_id.id))
                if zona:
                    esperados[partner.id] = zona

            visitados = set()
            for v in Visita.search([
                    ('company_id', '=', company.id),
                    ('partner_id', '!=', False),
                    ('fecha_inicio', '>=', fields.Datetime.to_datetime(
                        lunes - timedelta(days=1))),
                    ('fecha_inicio', '<', fields.Datetime.to_datetime(
                        domingo + timedelta(days=2))),
            ]):
                if lunes <= v._sng_fecha_visita() <= domingo \
                        and v._es_visita_real():
                    visitados.add(v.partner_id.commercial_partner_id.id)

            con_pendiente = set(Seg.search([
                ('company_id', '=', company.id),
                ('estado', '=', 'pendiente'),
                ('partner_id', 'in', list(esperados)),
            ]).partner_id.ids)

            vals_list = [{
                'partner_id': pid,
                'company_id': company.id,
                'origen': 'cronograma',
                'semana': semana_tv,
                'semana_visita': lunes,
                'zona_id': zona.id,
            } for pid, zona in esperados.items()
                if pid not in visitados and pid not in con_pendiente]
            # Sin correo de "actividad asignada": son cientos por semana y
            # el call center los ve en su bandeja de actividades.
            nuevos = Seg.with_context(mail_activity_quick_update=True).create(
                vals_list) if vals_list else Seg
            creados |= nuevos
            _logger.info(
                'sng_control_visitas: cronograma %s semana %s (%s del mes): '
                '%s clientes esperados, %s visitados, %s ya con pendiente, '
                '%s pendientes nuevos', company.name, lunes, numero,
                len(esperados), len(visitados & set(esperados)),
                len(con_pendiente), len(nuevos))
            if publicar:
                Linea._sng_publicar(company, self._sng_html_resumen(
                    company, lunes, numero, esperados, visitados, nuevos))
        return creados

    def _sng_html_resumen(self, company, lunes, numero, esperados,
                          visitados, nuevos):
        por_agente = {}
        for seg in nuevos:
            nombre = seg.vendedor_id.name or _('Sin agente')
            por_agente[nombre] = por_agente.get(nombre, 0) + 1
        items = Markup('').join(
            Markup('<li>%s: %s</li>') % (nombre, n)
            for nombre, n in sorted(por_agente.items()))
        return Markup('<p><b>%s</b><br/>%s</p><ul>%s</ul>') % (
            _('📞 Cronograma de visitas — %(comp)s — semana del %(desde)s '
              '(semana %(n)s del mes)', comp=company.name,
              desde=lunes.strftime('%d/%m/%Y'), n=numero),
            _('%(esperados)s clientes tocaba visitar, %(visitados)s '
              'visitados, %(nuevos)s pasan a televentas.',
              esperados=len(esperados),
              visitados=len(visitados & set(esperados)),
              nuevos=len(nuevos)),
            items)
