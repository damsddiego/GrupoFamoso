# -*- coding: utf-8 -*-
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class SngRuterosFaltante(models.Model):
    """Demanda que un rutero no pudo atender por falta de stock.

    Llega desde la app app_ruteros:
    - origen 'tableta': el vendedor confirmó la cantidad que faltó cuando la
      app bloqueó por stock (un registro por vendedor, cliente, producto y día).
    - origen 'rechazo_odoo': la entrega de una venta de la app fue rechazada
      por stock negativo (un registro por orden y producto).
    """
    _name = 'sng.ruteros.faltante'
    _description = 'Faltante de rutero (venta perdida por falta de stock)'
    _order = 'fecha desc, id desc'

    # Generado por la tableta: clave de idempotencia. Si llega de nuevo, se
    # REEMPLAZAN los datos (el vendedor corrigió la cantidad o un reintento
    # midió de nuevo).
    sng_uuid = fields.Char(string='UUID app', required=True, index=True, copy=False)
    fecha = fields.Datetime(string='Fecha', required=True, default=fields.Datetime.now, index=True)
    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True, index=True,
        default=lambda self: self.env.company)
    warehouse_id = fields.Many2one('stock.warehouse', string='Bodega', index=True)
    product_id = fields.Many2one('product.product', string='Producto', required=True, index=True)
    categ_id = fields.Many2one(
        related='product_id.categ_id', string='Categoría', store=True)
    cantidad_perdida = fields.Float(
        string='Cantidad perdida', digits='Product Unit of Measure', required=True)
    cantidad_disponible = fields.Float(
        string='Disponible en el momento', digits='Product Unit of Measure')
    precio_unitario = fields.Float(
        string='Precio unitario', digits='Product Price',
        help='Sin IVA, con el descuento del cliente y sin promociones.')
    monto_perdido = fields.Float(
        string='Monto perdido', compute='_compute_monto', store=True, digits='Account',
        help='Demanda perdida (descontado lo recuperado) por el precio unitario.')
    partner_id = fields.Many2one('res.partner', string='Cliente', index=True)
    vendedor_id = fields.Many2one('res.partner', string='Vendedor', index=True)
    origen = fields.Selection(
        [('tableta', 'Tableta'), ('rechazo_odoo', 'Rechazo de Odoo')],
        string='Origen', required=True, default='tableta', index=True)
    pantalla = fields.Selection(
        [('venta', 'Venta'), ('variantes', 'Variantes'), ('catalogo', 'Catálogo'),
         ('sincronizacion', 'Sincronización')],
        string='Pantalla')
    sale_order_id = fields.Many2one('sale.order', string='Orden', index=True)
    sng_from_app = fields.Boolean(string='Desde la app', default=False)
    cantidad_recuperada = fields.Float(
        string='Cantidad recuperada', digits='Product Unit of Measure',
        compute='_compute_recuperado', store=True,
        help='Lo que se terminó entregando de la orden rechazada.')
    cantidad_efectiva = fields.Float(
        string='Demanda perdida', digits='Product Unit of Measure',
        compute='_compute_recuperado', store=True,
        help='Cantidad perdida menos lo recuperado (nunca menor que 0).')

    _sql_constraints = [
        ('sng_uuid_unico', 'unique(sng_uuid)', 'Ya existe un faltante con ese UUID.'),
    ]

    @api.depends('cantidad_efectiva', 'precio_unitario')
    def _compute_monto(self):
        for rec in self:
            rec.monto_perdido = rec.cantidad_efectiva * rec.precio_unitario

    @api.depends('cantidad_perdida', 'product_id', 'sale_order_id.order_line.qty_delivered',
                 'sale_order_id.order_line.product_uom_qty', 'sale_order_id.order_line.product_id')
    def _compute_recuperado(self):
        for rec in self:
            recuperada = 0.0
            if rec.sale_order_id:
                lineas = rec.sale_order_id.order_line.filtered(
                    lambda l: l.product_id == rec.product_id)
                pedido = sum(lineas.mapped('product_uom_qty'))
                entregado = sum(lineas.mapped('qty_delivered'))
                # Solo cuenta como recuperado lo entregado por encima de lo
                # que sí había (pedido − perdida): entregar lo disponible y
                # cerrar sin pendiente NO recupera la pérdida.
                recuperada = min(max(entregado - (pedido - rec.cantidad_perdida), 0.0),
                                 rec.cantidad_perdida)
            rec.cantidad_recuperada = recuperada
            rec.cantidad_efectiva = max(rec.cantidad_perdida - recuperada, 0.0)

    # Ligas opcionales: la app manda IDs tal como los conoce; si ya no existen
    # aquí (contacto fusionado, orden borrada) se quitan en vez de violar la FK
    # y perder el faltante.
    _LIGAS_OPCIONALES = {
        'partner_id': 'res.partner',
        'vendedor_id': 'res.partner',
        'sale_order_id': 'sale.order',
        'warehouse_id': 'stock.warehouse',
    }

    def _sng_sanear_ligas(self, vals):
        for campo, modelo in self._LIGAS_OPCIONALES.items():
            valor = vals.get(campo)
            if valor and not self.env[modelo].sudo().browse(valor).exists():
                _logger.info('sng.ruteros.faltante: %s=%s no existe, se omite', campo, valor)
                vals[campo] = False
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        """Crear o actualizar por sng_uuid. Devuelve los registros en el
        mismo orden que vals_list."""
        resultado = [None] * len(vals_list)
        por_crear = {}  # uuid (o clave única) -> (posiciones, vals)
        for pos, vals in enumerate(vals_list):
            vals = self._sng_sanear_ligas(dict(vals))
            uuid = (vals.get('sng_uuid') or '').strip()
            # sudo: el uuid es global; la regla multicompañía no debe esconder
            # el existente y provocar un duplicado.
            existente = self.sudo().search([('sng_uuid', '=', uuid)], limit=1) if uuid else self.browse()
            if existente:
                existente.write({k: v for k, v in vals.items() if k != 'sng_uuid'})
                resultado[pos] = existente.id
            elif uuid in por_crear:
                # Mismo uuid repetido en el lote: gana el último
                por_crear[uuid][0].append(pos)
                por_crear[uuid][1].update(vals)
            else:
                por_crear[uuid or ('sin-uuid', pos)] = ([pos], vals)
        if por_crear:
            grupos = list(por_crear.values())
            nuevos = super().create([v for _, v in grupos])
            for (posiciones, _), rec in zip(grupos, nuevos):
                for pos in posiciones:
                    resultado[pos] = rec.id
        return self.browse(resultado)
