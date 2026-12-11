# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo.tests import HttpCase, tagged

from ..controllers.main import CSP_VISOR
from .common import CatalogoCommon

PDF_FALSO = b'%PDF-1.4\n% catalogo de prueba\n%%EOF\n'


@tagged('post_install', '-at_install')
class TestEnlacePublico(CatalogoCommon, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_datos()
        cls._producto('Llanta moto', cls.cia_a, cls.cat_raiz, cls.alfa)
        cls.catalogo = cls._catalogo(cls.cia_a, name='Catálogo Protire', pdf_indice='[{"titulo": "CT Llantas", "pagina": 2}]')
        # El PDF real se prueba en test_catalogo; aquí basta un adjunto
        cls.catalogo.pdf_attachment_id = cls.env['ir.attachment'].create({
            'name': 'catalogo-protire.pdf', 'raw': PDF_FALSO, 'mimetype': 'application/pdf',
            'res_model': 'sng.catalogo', 'res_id': cls.catalogo.id,
        })

    def _url(self, catalogo=None, token=None, sufijo=''):
        catalogo = catalogo or self.catalogo
        return f'/catalogo/{catalogo.id}/{token or catalogo.token_publico}{sufijo}'

    def assertNoEncontrado(self, url):
        respuesta = self.url_open(url, allow_redirects=False)
        self.assertEqual(respuesta.status_code, 404, url)
        self.assertNotIn('Catálogo Protire'.encode(), respuesta.content)

    def test_visor(self):
        respuesta = self.url_open(self._url())
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.headers['Content-Security-Policy'], CSP_VISOR)
        self.assertEqual(respuesta.headers['X-Robots-Tag'], 'noindex, nofollow')
        self.assertEqual(respuesta.headers['Referrer-Policy'], 'no-referrer')
        self.assertEqual(respuesta.headers['X-Frame-Options'], 'DENY')
        self.assertEqual(respuesta.headers['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn('session_id', respuesta.headers.get('Set-Cookie', ''))
        html = respuesta.text
        self.assertTrue(html.startswith('<!DOCTYPE html>'))
        self.assertIn('Catálogo Protire', html)
        self.assertIn(f'data-pdf="/catalogo/{self.catalogo.id}/{self.catalogo.token_publico}/pdf?v=', html)
        # Modo ampliado para celular y estáticos con la versión (los celulares los guardan días)
        self.assertIn('id="cf-zoom"', html)
        self.assertIn('id="cf-ampliar"', html)
        self.assertRegex(html, r'flipbook\.js\?v=18\.0\.\d+\.\d+\.\d+"')
        # Sin scripts ni estilos en línea: la CSP los bloquearía
        self.assertNotRegex(html, r'<script(?![^>]*\bsrc=)[^>]*>')
        self.assertNotIn(' style=', html)
        self.assertNotIn('<style', html)

    def test_visor_sin_pdf_avisa_que_se_prepara(self):
        catalogo = self._catalogo(self.cia_a)
        respuesta = self.url_open(self._url(catalogo))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('se está preparando', respuesta.text)
        self.assertNoEncontrado(self._url(catalogo, sufijo='/pdf'))
        self.assertFalse(catalogo.pdf_attachment_id, 'la ruta pública nunca genera el PDF')

    def test_pdf(self):
        respuesta = self.url_open(self._url(sufijo='/pdf'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.content, PDF_FALSO)
        self.assertEqual(respuesta.headers['Content-Type'], 'application/pdf')
        self.assertTrue(respuesta.headers['Content-Disposition'].startswith('inline'))
        self.assertEqual(respuesta.headers['Cache-Control'], 'private, max-age=3600')
        self.assertEqual(respuesta.headers['X-Robots-Tag'], 'noindex, nofollow')

        descarga = self.url_open(self._url(sufijo='/pdf?download=1'))
        self.assertTrue(descarga.headers['Content-Disposition'].startswith('attachment'))
        self.assertIn('catalogo-protire.pdf', descarga.headers['Content-Disposition'])

    def test_mismo_404_para_todo_enlace_invalido(self):
        token = self.catalogo.token_publico
        self.assertNoEncontrado(self._url(token='x' * len(token)))
        self.assertNoEncontrado(self._url(token='x' * 500))
        self.assertNoEncontrado(f'/catalogo/{self.catalogo.id + 100000}/{token}')
        self.assertNoEncontrado(f'/catalogo/{2 ** 40}/{token}')
        self.assertNoEncontrado(f'/catalogo/0/{token}')
        self.assertNoEncontrado(self._url(token='x' * len(token), sufijo='/pdf'))

        self.catalogo.fecha_vencimiento = self.catalogo._hoy() - timedelta(days=1)
        self.assertNoEncontrado(self._url())
        self.assertNoEncontrado(self._url(sufijo='/pdf'))
        self.catalogo.fecha_vencimiento = False

        self.catalogo.active = False
        self.assertNoEncontrado(self._url())
        self.catalogo.active = True

        self.catalogo.action_regenerar_enlace()
        self.assertNoEncontrado(f'/catalogo/{self.catalogo.id}/{token}')
        self.assertEqual(self.url_open(self._url()).status_code, 200)

    def test_solo_get(self):
        respuesta = self.opener.post(self.base_url() + self._url(), timeout=10)
        self.assertIn(respuesta.status_code, (400, 405))

    def test_el_adjunto_no_es_publico_por_otras_rutas(self):
        adjunto = self.catalogo.pdf_attachment_id
        token = self.catalogo.token_publico
        for url in (
            f'/web/content/{adjunto.id}',
            f'/web/content/{adjunto.id}?access_token={token}',
            f'/web/content/sng.catalogo/{self.catalogo.id}/portada?access_token={token}',
        ):
            respuesta = self.url_open(url, allow_redirects=False)
            self.assertNotEqual(respuesta.status_code, 200, url)
            self.assertNotIn(PDF_FALSO, respuesta.content, url)
