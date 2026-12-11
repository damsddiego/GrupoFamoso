# -*- coding: utf-8 -*-
"""
Catálogo de productos que se comparte por enlace público (flipbook) y en PDF.

El PDF se genera solo desde el backend (botón o cron) y queda guardado como
adjunto privado. La ruta pública (controllers/main.py) únicamente valida el
token y entrega ese adjunto: nunca consulta productos ni dispara wkhtmltopdf.

product.template solo tiene company_id (product_multi_company no está
instalado), así que el catálogo toma los productos de su compañía exacta. Los
productos sin compañía no entran: se verían en los catálogos de todas.
"""
import base64
import io
import json
import logging
import math
import re
import secrets
import unicodedata
from datetime import datetime, timedelta

import pytz
# odoo.tools.image hace Image.preinit() y solo deja BMP/GIF/JPEG/PNG; muchas fotos
# de producto son WebP (todas las de SAASA), así que hay que registrar su lector.
from PIL import Image, WebPImagePlugin  # noqa: F401

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.modules import module as odoo_module
from odoo.tools import consteq
from odoo.tools.pdf import PdfFileReader

_logger = logging.getLogger(__name__)

PRODUCTOS_POR_PAGINA = 6
PRODUCTOS_POR_FILA = 2
SECCIONES_POR_PAGINA_INDICE = 28
LARGO_NOMBRE = 90
LARGO_DESCRIPCION = 170
TZ_DEFECTO = 'America/Costa_Rica'
MAX_PRODUCTOS_DEFECTO = 600
MAX_MB_DEFECTO = 60
COLOR_HEX = re.compile(r'#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?')


def _nuevo_token():
    # 256 bits; se compara con consteq en _token_valido
    return secrets.token_urlsafe(32)


def _color(valor, defecto):
    """Color hexadecimal validado: va dentro de CSS en el PDF y en el visor."""
    return valor if valor and COLOR_HEX.fullmatch(valor) else defecto


def _recortar(texto, largo):
    texto = ' '.join((texto or '').split())
    return texto if len(texto) <= largo else texto[:largo - 1].rstrip() + '…'


def _imagen_jpeg(datos_b64, lado):
    """Imagen base64 → data URI JPEG con fondo blanco y lado máximo `lado`.

    Las fotos van incrustadas en el HTML del reporte para no depender de que
    wkhtmltopdf pueda descargarlas por HTTP (report.url). JPEG en vez de PNG
    baja varias veces el peso del PDF.
    """
    if not datos_b64:
        return False
    try:
        imagen = Image.open(io.BytesIO(base64.b64decode(datos_b64)))
        imagen.thumbnail((lado, lado))
        if imagen.mode in ('RGBA', 'LA', 'P'):
            imagen = imagen.convert('RGBA')
            fondo = Image.new('RGB', imagen.size, (255, 255, 255))
            fondo.paste(imagen, mask=imagen.getchannel('A'))
            imagen = fondo
        elif imagen.mode != 'RGB':
            imagen = imagen.convert('RGB')
        salida = io.BytesIO()
        imagen.save(salida, 'JPEG', quality=82, optimize=True)
    except Exception:  # imagen dañada o formato que PIL no abre (SVG)
        _logger.warning('Catálogo: no se pudo procesar una imagen', exc_info=True)
        return False
    return 'data:image/jpeg;base64,' + base64.b64encode(salida.getvalue()).decode()


class SngCatalogo(models.Model):
    _name = 'sng.catalogo'
    _description = 'Catálogo de productos'
    _inherit = ['mail.thread']
    _order = 'company_id, name'

    name = fields.Char('Nombre', required=True, tracking=True)
    active = fields.Boolean('Activo', default=True, tracking=True)
    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True, tracking=True,
        default=lambda self: self.env.company)
    descripcion = fields.Text('Texto de portada')
    portada = fields.Image('Imagen de portada', max_width=1600, max_height=1600)

    agrupar_por = fields.Selection(
        [('categoria', 'Categoría'), ('marca', 'Marca')],
        string='Agrupar por', required=True, default='categoria', tracking=True)
    nivel_categoria = fields.Integer(
        'Nivel de categoría', default=1,
        help='1 agrupa por la categoría raíz; 2 por el segundo nivel, y así. '
             'Los productos de las subcategorías quedan dentro de su sección.')
    atributo_marca_id = fields.Many2one(
        'product.attribute', string='Atributo de marca',
        default=lambda self: self._default_atributo_marca())

    categ_ids = fields.Many2many('product.category', string='Categorías', help='Vacío: todas.')
    incluir_subcategorias = fields.Boolean('Incluir subcategorías', default=True)
    marca_value_ids = fields.Many2many(
        'product.attribute.value', string='Marcas',
        domain="[('attribute_id', '=', atributo_marca_id)]", help='Vacío: todas.')
    tag_ids = fields.Many2many('product.tag', string='Etiquetas', help='Vacío: todas.')
    solo_con_foto = fields.Boolean('Solo con foto', default=True)
    solo_con_existencia = fields.Boolean('Solo con existencia')
    product_count = fields.Integer('Productos', compute='_compute_product_count')

    token_publico = fields.Char('Token', copy=False, readonly=True, default=lambda self: _nuevo_token())
    fecha_vencimiento = fields.Date(
        'Vence el', tracking=True,
        help='Desde el día siguiente el enlace responde «no encontrado». Vacío: no vence.')
    url_publica = fields.Char('Enlace público', compute='_compute_url_publica')

    pdf_attachment_id = fields.Many2one('ir.attachment', string='PDF', copy=False, readonly=True, ondelete='set null')
    pdf_fecha = fields.Datetime('PDF generado', copy=False, readonly=True)
    pdf_paginas = fields.Integer('Páginas', copy=False, readonly=True)
    pdf_mb = fields.Float('Tamaño (MB)', digits=(16, 1), copy=False, readonly=True)
    pdf_indice = fields.Text('Índice', copy=False, readonly=True)
    pdf_pendiente = fields.Boolean('PDF pendiente', copy=False, readonly=True)
    pdf_error = fields.Text('Error del último PDF', copy=False, readonly=True)

    _sql_constraints = [
        ('token_publico_unico', 'unique(token_publico)', 'El token del catálogo debe ser único.'),
    ]

    @api.model
    def _default_atributo_marca(self):
        return self.env['product.attribute'].search([('dr_is_brand', '=', True)], limit=1)

    @api.constrains('nivel_categoria')
    def _check_nivel_categoria(self):
        if any(c.nivel_categoria < 1 for c in self):
            raise ValidationError(_('El nivel de categoría debe ser 1 o mayor.'))

    @api.constrains('agrupar_por', 'atributo_marca_id')
    def _check_atributo_marca(self):
        if any(c.agrupar_por == 'marca' and not c.atributo_marca_id for c in self):
            raise ValidationError(_('Para agrupar por marca hay que indicar el atributo de marca.'))

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        if default and 'name' in default:
            return vals_list
        return [dict(vals, name=_('%s (copia)', c.name)) for c, vals in zip(self, vals_list)]

    # ------------------------------------------------------------------
    # Productos
    # ------------------------------------------------------------------

    def _dominio_productos(self):
        self.ensure_one()
        domain = [
            ('company_id', '=', self.company_id.id),
            ('sale_ok', '=', True),
            ('type', '=', 'consu'),
        ]
        if self.categ_ids:
            operador = 'child_of' if self.incluir_subcategorias else 'in'
            domain.append(('categ_id', operador, self.categ_ids.ids))
        if self.marca_value_ids:
            domain.append(('attribute_line_ids.value_ids', 'in', self.marca_value_ids.ids))
        if self.tag_ids:
            domain.append(('product_tag_ids', 'in', self.tag_ids.ids))
        if self.solo_con_existencia:
            domain.append(('qty_available', '>', 0))
        if self.solo_con_foto:
            domain.append(('image_1920', '!=', False))
        return domain

    def _productos(self):
        """Productos del catálogo, vistos solo desde su compañía."""
        self.ensure_one()
        return self.env['product.template'].with_context(
            allowed_company_ids=[self.company_id.id], active_test=True,
        ).search(self._dominio_productos(), order='name, default_code, id')

    @api.depends('company_id', 'categ_ids', 'incluir_subcategorias', 'marca_value_ids',
                 'tag_ids', 'solo_con_foto', 'solo_con_existencia')
    def _compute_product_count(self):
        for catalogo in self:
            if not catalogo.company_id:
                catalogo.product_count = 0
                continue
            catalogo.product_count = self.env['product.template'].with_context(
                allowed_company_ids=[catalogo.company_id.id],
            ).search_count(catalogo._dominio_productos())

    def _marca_de(self, producto):
        linea = producto.attribute_line_ids.filtered(lambda l: l.attribute_id == self.atributo_marca_id)
        return linea.value_ids[:1]

    def _seccion_de(self, producto):
        """(clave, valor) de la sección del producto: categoría del nivel elegido o marca."""
        if self.agrupar_por == 'marca':
            marca = self._marca_de(producto)
            return marca.id or 0, marca
        categoria = producto.categ_id
        ancestros = [int(i) for i in (categoria.parent_path or '').split('/') if i]
        if len(ancestros) > self.nivel_categoria:
            categoria = categoria.browse(ancestros[self.nivel_categoria - 1])
        return categoria.id or 0, categoria

    # ------------------------------------------------------------------
    # Datos del PDF
    # ------------------------------------------------------------------

    def _lang(self):
        lang = self.company_id.partner_id.lang
        return lang if lang and self.env['res.lang']._get_data(code=lang) else 'es_CR'

    def _hoy(self):
        tz = pytz.timezone(self.company_id.partner_id.tz or TZ_DEFECTO)
        return datetime.now(tz).date()

    def _color_banda(self):
        return _color(self.company_id.secondary_color, '#1f2937')

    def _color_acento(self):
        return _color(self.company_id.primary_color, '#0f766e')

    def _max_productos(self):
        return int(self.env['ir.config_parameter'].sudo().get_param(
            'sng_catalogo.max_productos', MAX_PRODUCTOS_DEFECTO))

    def _datos_pdf(self):
        """Todo lo que pinta report/catalogo_template.xml, ya paginado.

        Las páginas se numeran aquí (portada, índice, secciones de 6 productos)
        y el índice guardado en pdf_indice usa esos mismos números.
        """
        self.ensure_one()
        lang = self._lang()
        catalogo = self.with_context(lang=lang)
        productos = catalogo._productos()
        if not productos:
            raise UserError(_('Ningún producto cumple los filtros del catálogo «%s».', self.name))
        maximo = self._max_productos()
        if len(productos) > maximo:
            raise UserError(_(
                'El catálogo «%(nombre)s» tiene %(n)s productos y el máximo es %(max)s. '
                'Divídalo por categoría o por marca.',
                nombre=self.name, n=len(productos), max=maximo))

        grupos = {}
        for producto in productos:
            clave, valor = catalogo._seccion_de(producto)
            grupos.setdefault(clave, (valor, []))[1].append(producto)

        sin_seccion = _('Otras marcas') if self.agrupar_por == 'marca' else _('Otros productos')
        secciones = []
        for clave, (valor, lista) in grupos.items():
            if self.agrupar_por == 'marca':
                titulo = valor.name if valor else sin_seccion
                imagen = _imagen_jpeg(valor.dr_image, 400) if valor else False
            else:
                titulo = valor.complete_name if valor else sin_seccion
                imagen = False
            lista.sort(key=lambda p: (p.categ_id.complete_name or '', p.name or '', p.default_code or ''))
            secciones.append({'clave': clave, 'titulo': titulo, 'imagen': imagen, 'productos': lista})
        secciones.sort(key=lambda s: (not s['clave'], s['titulo'].lower()))

        paginas_indice = math.ceil(len(secciones) / SECCIONES_POR_PAGINA_INDICE) if len(secciones) > 1 else 0
        numero = 2 + paginas_indice
        for seccion in secciones:
            seccion['pagina'] = numero
            seccion['grupos'] = []
            lista = seccion.pop('productos')
            for i in range(0, len(lista), PRODUCTOS_POR_PAGINA):
                tarjetas = [catalogo._tarjeta(p) for p in lista[i:i + PRODUCTOS_POR_PAGINA]]
                seccion['grupos'].append({
                    'numero': numero,
                    'filas': [tarjetas[j:j + PRODUCTOS_POR_FILA] for j in range(0, len(tarjetas), PRODUCTOS_POR_FILA)],
                })
                numero += 1

        indice = [{'titulo': s['titulo'], 'pagina': s['pagina']} for s in secciones]
        compania = self.company_id
        return {
            'lang': lang,
            'titulo': self.name,
            'descripcion': _recortar(self.descripcion, 400),
            'compania': compania.name,
            'contacto': ' · '.join(filter(None, [compania.phone, compania.email, compania.website])),
            'fecha': self._hoy().strftime('%d/%m/%Y'),
            'logo': _imagen_jpeg(compania.logo, 600),
            'portada': _imagen_jpeg(self.portada, 1600),
            'banda': self._color_banda(),
            'acento': self._color_acento(),
            'paginas_indice': [indice[i:i + SECCIONES_POR_PAGINA_INDICE]
                               for i in range(0, len(indice), SECCIONES_POR_PAGINA_INDICE)] if paginas_indice else [],
            'secciones': secciones,
            'indice': indice,
            'total_paginas': numero - 1,
            'total_productos': len(productos),
        }

    def _tarjeta(self, producto):
        marca = self._marca_de(producto)
        return {
            'codigo': producto.default_code or '',
            'nombre': _recortar(producto.name, LARGO_NOMBRE),
            'marca': marca.name or '',
            'descripcion': _recortar(producto.description_sale, LARGO_DESCRIPCION),
            'foto': _imagen_jpeg(producto.image_512, 512),
        }

    def _nombre_archivo(self):
        texto = unicodedata.normalize('NFKD', self.name or '').encode('ascii', 'ignore').decode()
        return (re.sub(r'[^A-Za-z0-9]+', '-', texto).strip('-').lower() or 'catalogo') + '.pdf'

    def _generar_pdf(self):
        """Renderiza el PDF y lo guarda en el adjunto privado del catálogo."""
        self.ensure_one()
        datos = self._datos_pdf()
        reporte = self.env.ref('sng_catalogo_productos.action_report_catalogo')
        pdf, _tipo = self.env['ir.actions.report'].with_context(
            lang=datos['lang'], sng_catalogo_datos={self.id: datos}, force_report_rendering=True,
        )._render_qweb_pdf(reporte, res_ids=self.ids)

        paginas = len(PdfFileReader(io.BytesIO(pdf)).pages)
        if paginas != datos['total_paginas']:
            # El índice usa la numeración calculada; si wkhtmltopdf partió una
            # página en dos, los números del índice quedarían corridos.
            _logger.warning('Catálogo %s: el PDF tiene %s páginas y se esperaban %s',
                            self.id, paginas, datos['total_paginas'])
        megas = len(pdf) / 1024 / 1024
        maximo_mb = float(self.env['ir.config_parameter'].sudo().get_param('sng_catalogo.max_mb', MAX_MB_DEFECTO))
        if megas > maximo_mb:
            raise UserError(_(
                'El PDF de «%(nombre)s» pesa %(mb).1f MB y el máximo es %(max)s MB. '
                'Divídalo por categoría o por marca.', nombre=self.name, mb=megas, max=maximo_mb))

        valores_adjunto = {
            'name': self._nombre_archivo(),
            'raw': pdf,
            'mimetype': 'application/pdf',
            'res_model': self._name,
            'res_id': self.id,
            'public': False,
        }
        if self.pdf_attachment_id:
            self.pdf_attachment_id.sudo().write(valores_adjunto)
        else:
            self.pdf_attachment_id = self.env['ir.attachment'].sudo().create(valores_adjunto)
        self.write({
            'pdf_fecha': fields.Datetime.now(),
            'pdf_paginas': paginas,
            'pdf_mb': megas,
            'pdf_indice': json.dumps(datos['indice'], ensure_ascii=False),
            'pdf_pendiente': False,
            'pdf_error': False,
        })

    @api.model
    def _cron_generar_pdfs(self):
        """Genera los PDF pendientes. De madrugada (hora de Costa Rica) marca
        antes como pendientes todos los catálogos vigentes, para que reflejen
        los cambios de productos del día."""
        ahora_cr = datetime.now(pytz.timezone(TZ_DEFECTO))
        if ahora_cr.hour < 5:
            hace_12_horas = fields.Datetime.now() - timedelta(hours=12)
            self.search([
                ('pdf_pendiente', '=', False),
                '|', ('fecha_vencimiento', '=', False), ('fecha_vencimiento', '>=', ahora_cr.date()),
                '|', ('pdf_fecha', '=', False), ('pdf_fecha', '<', hace_12_horas),
            ]).write({'pdf_pendiente': True})

        pendientes = self.search([('pdf_pendiente', '=', True)])
        for hechos, catalogo in enumerate(pendientes, start=1):
            try:
                with self.env.cr.savepoint():
                    catalogo._generar_pdf()
            except Exception as error:
                _logger.exception('Catálogo %s: no se pudo generar el PDF', catalogo.id)
                catalogo.write({'pdf_pendiente': False, 'pdf_error': str(error)})
                catalogo.message_post(body=_('No se pudo generar el PDF: %s', error))
            self.env['ir.cron']._notify_progress(done=hechos, remaining=len(pendientes) - hechos)
            if not odoo_module.current_test:
                self.env.cr.commit()

    # ------------------------------------------------------------------
    # Enlace público
    # ------------------------------------------------------------------

    def _base_publica(self):
        base = self.env['ir.config_parameter'].sudo().get_param('sng_catalogo.base_url') or ''
        return base.strip().rstrip('/')

    @api.depends('token_publico')
    def _compute_url_publica(self):
        base = self._base_publica()
        for catalogo in self:
            catalogo.url_publica = (
                f'{base}/catalogo/{catalogo.id}/{catalogo.token_publico}'
                if base and catalogo.id and catalogo.token_publico else False)

    def _token_valido(self, token):
        """El enlace sirve si el token coincide y el catálogo está activo y vigente."""
        self.ensure_one()
        if not (self.active and self.token_publico and isinstance(token, str) and token):
            return False
        if not consteq(self.token_publico, token):
            return False
        return not (self.fecha_vencimiento and self.fecha_vencimiento < self._hoy())

    # ------------------------------------------------------------------
    # Botones
    # ------------------------------------------------------------------

    def action_generar_pdf(self):
        """No genera en la petición: marca pendiente y despierta el cron."""
        self.write({'pdf_pendiente': True, 'pdf_error': False})
        self.env.ref('sng_catalogo_productos.ir_cron_generar_pdf').sudo()._trigger()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'info',
                'message': _('El PDF se está generando. Estará listo en unos minutos.'),
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def action_regenerar_enlace(self):
        for catalogo in self:
            catalogo.token_publico = _nuevo_token()
            catalogo.message_post(body=_('Enlace regenerado: el anterior dejó de funcionar.'))

    def action_abrir_en_linea(self):
        self.ensure_one()
        if not self.url_publica:
            raise UserError(_(
                'Falta la dirección pública de los catálogos: configure el parámetro '
                'del sistema sng_catalogo.base_url (p. ej. https://catalogos.sngcloud.app).'))
        return {'type': 'ir.actions.act_url', 'url': self.url_publica, 'target': 'new'}

    def action_descargar_pdf(self):
        self.ensure_one()
        if not self.pdf_attachment_id:
            raise UserError(_('Este catálogo todavía no tiene PDF.'))
        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/{self.pdf_attachment_id.id}?download=true',
            'target': 'self',
        }

    def action_ver_productos(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Productos del catálogo'),
            'res_model': 'product.template',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self._productos().ids)],
            'context': {'create': False},
        }
