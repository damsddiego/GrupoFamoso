# -*- coding: utf-8 -*-
import io

from odoo.tests import HttpCase, tagged
from odoo.tools.pdf import PdfFileReader

from .common import CatalogoCommon


@tagged('post_install', '-at_install')
class TestGenerarPdf(CatalogoCommon, HttpCase):
    """PDF real con wkhtmltopdf.

    Es HttpCase porque wkhtmltopdf pide los estilos del reporte al servidor de
    pruebas, y ese servidor solo atiende mientras el registro está en modo test.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_datos()
        cls._producto('Llanta moto 90/90', cls.cia_a, cls.cat_hija, cls.alfa, default_code='LL-01')
        cls._producto('Llanta carro', cls.cia_a, cls.cat_raiz, cls.beta, default_code='LL-02')
        cls._producto('Aceite 4T', cls.cia_a, cls.cat_otra, default_code='AC-01')
        cls._producto('De la otra compañía', cls.cia_b, cls.cat_raiz, cls.alfa)

    def test_generar_pdf(self):
        catalogo = self._catalogo(self.cia_a, agrupar_por='marca')
        catalogo._generar_pdf()
        adjunto = catalogo.pdf_attachment_id
        self.assertEqual(adjunto.mimetype, 'application/pdf')
        self.assertFalse(adjunto.public)
        self.assertEqual((adjunto.res_model, adjunto.res_id), ('sng.catalogo', catalogo.id))
        self.assertFalse(adjunto.access_token)
        # 1 portada + 1 índice + 3 marcas = 5; la numeración del índice depende de esto
        self.assertEqual(len(PdfFileReader(io.BytesIO(adjunto.raw)).pages), 5)
        self.assertEqual(catalogo.pdf_paginas, 5)
        self.assertFalse(catalogo.pdf_pendiente)
        self.assertIn('"pagina": 3', catalogo.pdf_indice)

        # regenerar reutiliza el mismo adjunto
        catalogo._generar_pdf()
        self.assertEqual(catalogo.pdf_attachment_id, adjunto)

    def test_cron_registra_el_error_y_sigue(self):
        malo = self._catalogo(self.cia_a, tag_ids=[(0, 0, {'name': 'CT vacía'})], pdf_pendiente=True)
        bueno = self._catalogo(self.cia_b, pdf_pendiente=True)
        self.env['sng.catalogo']._cron_generar_pdfs()
        self.assertIn('Ningún producto', malo.pdf_error)
        self.assertFalse(malo.pdf_pendiente)
        self.assertTrue(bueno.pdf_attachment_id)
        self.assertFalse(bueno.pdf_pendiente)
