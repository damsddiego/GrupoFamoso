# -*- coding: utf-8 -*-
from datetime import datetime
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..models.sng_comercial_sell_report import ZONA_HORARIA
from ..report import ventas_marca_xlsx
from .descarga import descargar

SIN_MARCA = '(sin marca)'
SIN_VENDEDOR = '(sin vendedor)'


class SngComercialVentasMarcaWizard(models.TransientModel):
    _name = 'sng.comercial.ventas.marca.wizard'
    _description = 'Descargar ventas por marca'

    # Tope de líneas de factura por descarga: el libro se arma en el worker y
    # producción corta a los 60 s de CPU. Medido en una copia de producción:
    # ~0,25 ms por línea (un mes de GF, 16.700 líneas, 4 s), así que el tope
    # deja unos 30 s, cerca de siete meses de GF.
    _LIMITE_LINEAS = 120000

    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True,
        default=lambda self: self.env.company,
        domain=lambda self: [('id', 'in', self.env.companies.ids)])
    date_from = fields.Date(
        string='Desde', required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date(
        string='Hasta', required=True, default=lambda self: fields.Date.context_today(self))
    marca_ids = fields.Many2many(
        'product.attribute.value', string='Marcas',
        domain=[('attribute_id.sng_comercial_rol', '=', 'marca')],
        help='Vacío = todas las marcas.')

    @api.constrains('date_from', 'date_to')
    def _check_fechas(self):
        for wizard in self:
            if wizard.date_to < wizard.date_from:
                raise ValidationError(_('La fecha final no puede ser anterior a la inicial.'))

    def _marca(self, product):
        """Marca de la variante; si la variante no la trae (atributo que no
        crea variantes), la de la línea de la plantilla."""
        valor = product.product_template_attribute_value_ids.filtered(
            lambda v: v.attribute_id.sng_comercial_rol == 'marca')[:1].product_attribute_value_id
        if not valor:
            valor = product.product_tmpl_id.attribute_line_ids.filtered(
                lambda l: l.attribute_id.sng_comercial_rol == 'marca').value_ids[:1]
        return valor.name or SIN_MARCA

    def _vendedor(self, move):
        """Vendedor de la factura (o el asignado al cliente) si está instalado
        sng_invoice_report; este módulo no depende de él."""
        if 'effective_salesperson_id' not in move._fields:
            return SIN_VENDEDOR
        return move.effective_salesperson_id.name or SIN_VENDEDOR

    def _todas_las_lineas(self):
        """Todas las líneas del periodo, sin filtrar por marca.

        Se leen con sudo, como el Sell out (que lee por SQL): el grupo Comercial
        no necesita permisos de Facturación. El límite es la compañía, que tiene
        que estar entre las permitidas del usuario.
        """
        self.ensure_one()
        company = self.company_id & self.env.companies
        Line = self.env['account.move.line'].sudo().with_context(active_test=False)
        dominio = [
            ('move_id.company_id', '=', company.id),
            ('move_id.move_type', 'in', ('out_invoice', 'out_refund')),
            ('parent_state', '=', 'posted'),
            ('display_type', '=', 'product'),
            ('move_id.invoice_date', '>=', self.date_from),
            ('move_id.invoice_date', '<=', self.date_to),
        ]
        total = Line.search_count(dominio)
        if total > self._LIMITE_LINEAS:
            raise UserError(_(
                'El periodo tiene %(n)s líneas de factura y el máximo por descarga es %(max)s. '
                'Reduce el periodo (por ejemplo, un trimestre a la vez).',
                n='{:,}'.format(total), max='{:,}'.format(self._LIMITE_LINEAS)))
        lineas = Line.search(dominio, order='date, move_name, id')
        # Marca y vendedor se calculan una vez por producto y por factura.
        marcas, vendedores = {}, {}
        resultado = []
        for linea in lineas:
            move, product = linea.move_id, linea.product_id
            if product.id not in marcas:
                marcas[product.id] = self._marca(product)
            if move.id not in vendedores:
                vendedores[move.id] = self._vendedor(move)
            signo = -1 if move.move_type == 'out_refund' else 1
            resultado.append({
                'fecha': move.invoice_date,
                'documento': move.name,
                'tipo': 'NC' if signo < 0 else 'Factura',
                'cliente': move.partner_id.name or '',
                'vendedor': vendedores[move.id],
                'marca': marcas[product.id],
                'codigo': product.default_code or '',
                'producto': product.name or linea.name or '',
                'cantidad': signo * linea.quantity,
                'precio': linea.price_unit,
                'descuento': linea.discount,
                'neto': -linea.balance,
            })
        resultado.sort(key=lambda l: (l['fecha'], l['documento']))
        return resultado

    def _filtrar(self, lineas):
        if not self.marca_ids:
            return lineas
        marcas = set(self.marca_ids.mapped('name'))
        return [l for l in lineas if l['marca'] in marcas]

    def _lineas(self):
        return self._filtrar(self._todas_las_lineas())

    def _aviso(self, todas):
        sin_marca = [l for l in todas if l['marca'] == SIN_MARCA]
        if not sin_marca:
            return ''
        if self.marca_ids:
            return _('%(n)s líneas del periodo no tienen marca y quedaron fuera de este reporte.',
                     n=len(sin_marca))
        return _('Hay ventas por ₡%(neto)s en %(n)s líneas de productos sin marca. '
                 'Asígnales el atributo Marca para que salgan en su marca.',
                 neto='{:,.2f}'.format(sum(l['neto'] for l in sin_marca)), n=len(sin_marca))

    def _datos(self):
        self.ensure_one()
        todas = self._todas_las_lineas()
        generado = datetime.now(ZoneInfo(ZONA_HORARIA))
        corte = 'Datos de Odoo al %s, hora de Costa Rica.' % generado.strftime('%d/%m/%Y %H:%M')
        if self.date_to >= generado.date():
            corte += ' El periodo aún no cierra.'
        return {
            'compania': self.company_id.name,
            'periodo': '%s al %s' % (self.date_from.strftime('%d/%m/%Y'), self.date_to.strftime('%d/%m/%Y')),
            'marcas': ', '.join(sorted(self.marca_ids.mapped('name'))) or 'Todas las marcas',
            'corte': corte,
            'aviso': self._aviso(todas),
            'lineas': self._filtrar(todas),
        }

    def _excel(self):
        """(nombre, contenido) del libro de Excel."""
        self.ensure_one()
        datos = self._datos()
        if not datos['lineas']:
            raise UserError(_('No hay ventas de esas marcas en la compañía y el periodo elegidos.'))
        nombre = 'Ventas por marca %s %s a %s.xlsx' % (
            self.company_id.name, self.date_from.isoformat(), self.date_to.isoformat())
        return nombre, ventas_marca_xlsx.generar(datos)

    def action_descargar_excel(self):
        self.ensure_one()
        return descargar(self, *self._excel())
