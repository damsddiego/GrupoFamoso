# -*- coding: utf-8 -*-
"""
Rutas públicas del catálogo: /catalogo/<id>/<token> (visor) y .../pdf.

Reglas (ver README):
* Lo único que viaja del navegador a la base es el id y el token; ninguno entra
  en un dominio, nombre de campo o ruta de archivo.
* ID inexistente, token incorrecto, catálogo archivado o vencido: el mismo 404.
* Solo se entrega el PDF ya guardado; aquí nunca se generan PDF ni se leen
  productos.
* save_session=False: las visitas anónimas no crean archivos de sesión.
"""
from markupsafe import Markup
from werkzeug.exceptions import NotFound

from odoo import http
from odoo.http import request
from odoo.modules.module import get_manifest
from odoo.tools.image import image_data_uri

# El hash autoriza el <style> que inyecta page-flip 2.0.7 (static/lib/page-flip/VERSION.txt)
CSP_VISOR = '; '.join([
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self' 'sha256-68ovwuVEgP4KP6803CNhdg6S0jCfEydjM4sM/Qdnc5o='",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "worker-src 'self'",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
])
CABECERAS = {
    'X-Robots-Tag': 'noindex, nofollow',
    'Referrer-Policy': 'no-referrer',
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
}
MAX_ID = 2 ** 31 - 1
MAX_LARGO_TOKEN = 100


class CatalogoPublico(http.Controller):

    def _catalogo(self, catalogo_id, token):
        if not 0 < catalogo_id <= MAX_ID or len(token) > MAX_LARGO_TOKEN:
            raise NotFound()
        catalogo = request.env['sng.catalogo'].sudo().with_context(active_test=False).browse(catalogo_id).exists()
        if not catalogo or not catalogo._token_valido(token):
            raise NotFound()
        return catalogo

    @http.route('/catalogo/<int:catalogo_id>/<string:token>', type='http', auth='public',
                methods=['GET', 'HEAD'], save_session=False, sitemap=False)
    def catalogo_visor(self, catalogo_id, token, **kwargs):
        catalogo = self._catalogo(catalogo_id, token)
        adjunto = catalogo.pdf_attachment_id
        compania = catalogo.company_id
        base = f'/catalogo/{catalogo.id}/{token}/pdf?v={adjunto.checksum[:12]}' if adjunto else False
        valores = {
            'titulo': catalogo.name,
            'compania': compania.name,
            'logo': image_data_uri(compania.logo_web) if compania.logo_web else False,
            'url_pdf': base,
            'url_descarga': base and f'{base}&download=1',
            'indice': catalogo.pdf_indice or '[]',
            'banda': catalogo._color_banda(),
            'acento': catalogo._color_acento(),
            'version': get_manifest('sng_catalogo_productos')['version'],
        }
        html = request.env['ir.qweb']._render('sng_catalogo_productos.catalogo_flipbook', valores)
        cabeceras = {
            **CABECERAS,
            'Content-Type': 'text/html; charset=utf-8',
            'Content-Security-Policy': CSP_VISOR,
            'Cache-Control': 'private, no-cache',
        }
        # html es Markup: sumarle un str lo escaparía
        return request.make_response(Markup('<!DOCTYPE html>\n') + html, headers=list(cabeceras.items()))

    @http.route('/catalogo/<int:catalogo_id>/<string:token>/pdf', type='http', auth='public',
                methods=['GET', 'HEAD'], save_session=False, sitemap=False)
    def catalogo_pdf(self, catalogo_id, token, download=None, **kwargs):
        catalogo = self._catalogo(catalogo_id, token)
        adjunto = catalogo.pdf_attachment_id
        if not adjunto:
            raise NotFound()
        stream = request.env['ir.binary']._get_stream_from(
            adjunto, 'raw', filename=catalogo._nombre_archivo(), mimetype='application/pdf')
        respuesta = stream.get_response(as_attachment=bool(download))
        respuesta.headers.update(CABECERAS)
        respuesta.headers['Cache-Control'] = 'private, max-age=3600'
        return respuesta
