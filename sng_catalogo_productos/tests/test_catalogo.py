# -*- coding: utf-8 -*-
import base64
from datetime import timedelta

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from .common import CatalogoCommon, imagen_png


@tagged('post_install', '-at_install')
class TestCatalogo(CatalogoCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._preparar_datos()
        cls.p_moto = cls._producto('Llanta moto 90/90', cls.cia_a, cls.cat_hija, cls.alfa, default_code='LL-01')
        cls.p_raiz = cls._producto('Llanta carro', cls.cia_a, cls.cat_raiz, cls.beta, default_code='LL-02')
        cls.p_aceite = cls._producto('Aceite 4T', cls.cia_a, cls.cat_otra, default_code='AC-01')
        cls.p_sin_foto = cls._producto('Sin foto', cls.cia_a, cls.cat_otra, foto=False)
        cls.p_cia_b = cls._producto('De la otra compañía', cls.cia_b, cls.cat_raiz, cls.alfa)
        cls.p_compartido = cls._producto('Sin compañía', False, cls.cat_raiz, cls.alfa)
        cls.p_servicio = cls._producto('Servicio', cls.cia_a, cls.cat_raiz, type='service')
        cls.p_no_vendible = cls._producto('Repuesto interno', cls.cia_a, cls.cat_raiz, sale_ok=False)

    def test_solo_productos_vendibles_de_su_compania(self):
        catalogo = self._catalogo(self.cia_a, solo_con_foto=False)
        self.assertEqual(catalogo._productos(), self.p_moto | self.p_raiz | self.p_aceite | self.p_sin_foto)
        self.assertEqual(catalogo.product_count, 4)
        self.assertEqual(self._catalogo(self.cia_b)._productos(), self.p_cia_b)

    def test_filtros(self):
        catalogo = self._catalogo(self.cia_a, categ_ids=[(6, 0, self.cat_raiz.ids)])
        self.assertEqual(catalogo._productos(), self.p_moto | self.p_raiz)
        catalogo.incluir_subcategorias = False
        self.assertEqual(catalogo._productos(), self.p_raiz)

        catalogo = self._catalogo(self.cia_a, marca_value_ids=[(6, 0, self.alfa.ids)])
        self.assertEqual(catalogo._productos(), self.p_moto)

        self.assertNotIn(self.p_sin_foto, self._catalogo(self.cia_a)._productos())

    def test_solo_con_existencia(self):
        self.p_aceite.is_storable = True
        almacen = self.env['stock.warehouse'].search([('company_id', '=', self.cia_a.id)], limit=1)
        self.env['stock.quant'].with_company(self.cia_a)._update_available_quantity(
            self.p_aceite.product_variant_id, almacen.lot_stock_id, 5)
        catalogo = self._catalogo(self.cia_a, solo_con_existencia=True)
        self.assertEqual(catalogo._productos(), self.p_aceite)

    def test_secciones_por_categoria_y_nivel(self):
        catalogo = self._catalogo(self.cia_a)
        datos = catalogo._datos_pdf()
        self.assertEqual([s['titulo'] for s in datos['secciones']], ['CT Aceites', 'CT Llantas'])
        # portada (1) + índice (2): la primera sección empieza en la 3
        self.assertEqual(datos['indice'], [{'titulo': 'CT Aceites', 'pagina': 3}, {'titulo': 'CT Llantas', 'pagina': 4}])
        self.assertEqual(datos['total_paginas'], 4)

        catalogo.nivel_categoria = 2
        titulos = [s['titulo'] for s in catalogo._datos_pdf()['secciones']]
        self.assertEqual(titulos, ['CT Aceites', 'CT Llantas', 'CT Llantas / CT Moto'])

    def test_secciones_por_marca(self):
        catalogo = self._catalogo(self.cia_a, agrupar_por='marca')
        datos = catalogo._datos_pdf()
        self.assertEqual([s['titulo'] for s in datos['secciones']], ['Alfa', 'Beta', 'Otras marcas'])
        tarjeta = datos['secciones'][0]['grupos'][0]['filas'][0][0]
        self.assertEqual(tarjeta['marca'], 'Alfa')
        self.assertEqual(tarjeta['codigo'], 'LL-01')
        self.assertTrue(tarjeta['foto'].startswith('data:image/jpeg;base64,'))

    def test_foto_webp(self):
        # Odoo solo precarga BMP/GIF/JPEG/PNG en PIL; las fotos de SAASA son WebP
        webp = imagen_png(formato='WEBP')
        self.assertEqual(base64.b64decode(webp)[8:12], b'WEBP')
        self.p_aceite.image_1920 = webp
        self.assertEqual(self.p_aceite.image_512[:4], b'UklG', 'Odoo guarda el WebP tal cual')
        tarjeta = self._catalogo(self.cia_a)._tarjeta(self.p_aceite)
        self.assertTrue(tarjeta['foto'].startswith('data:image/jpeg;base64,'))

    def test_seis_productos_por_pagina(self):
        for i in range(6):
            self._producto(f'Aceite extra {i}', self.cia_a, self.cat_otra)
        datos = self._catalogo(self.cia_a, categ_ids=[(6, 0, self.cat_otra.ids)])._datos_pdf()
        # una sola sección: sin índice; 7 productos = 2 páginas tras la portada
        self.assertEqual(datos['paginas_indice'], [])
        grupos = datos['secciones'][0]['grupos']
        self.assertEqual([g['numero'] for g in grupos], [2, 3])
        self.assertEqual([len(f) for f in grupos[0]['filas']], [2, 2, 2])
        self.assertEqual([len(f) for f in grupos[1]['filas']], [1])
        self.assertEqual(datos['total_paginas'], 3)

    def test_maximo_de_productos_y_sin_productos(self):
        self.env['ir.config_parameter'].sudo().set_param('sng_catalogo.max_productos', 2)
        with self.assertRaisesRegex(UserError, 'máximo es 2'):
            self._catalogo(self.cia_a)._datos_pdf()
        with self.assertRaisesRegex(UserError, 'Ningún producto'):
            self._catalogo(self.cia_a, tag_ids=[(0, 0, {'name': 'CT vacía'})])._datos_pdf()

    def test_sin_precios_y_texto_escapado(self):
        self.p_moto.write({'name': '<script>alert(1)</script> Llanta', 'list_price': 98765.43})
        catalogo = self._catalogo(self.cia_a)
        reporte = self.env.ref('sng_catalogo_productos.action_report_catalogo')
        html = self.env['ir.actions.report']._render_qweb_html(reporte, catalogo.ids)[0].decode()
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt; Llanta', html)
        self.assertNotIn('98765', html)
        self.assertNotIn('98,765', html)

    def test_token(self):
        catalogo = self._catalogo(self.cia_a)
        token = catalogo.token_publico
        self.assertGreaterEqual(len(token), 43)
        self.assertTrue(catalogo._token_valido(token))
        self.assertFalse(catalogo._token_valido(token[:-1] + ('A' if token[-1] != 'A' else 'B')))
        self.assertFalse(catalogo._token_valido(''))
        self.assertFalse(catalogo._token_valido(None))

        catalogo.fecha_vencimiento = catalogo._hoy()
        self.assertTrue(catalogo._token_valido(token), 'vence al terminar el día')
        catalogo.fecha_vencimiento = catalogo._hoy() - timedelta(days=1)
        self.assertFalse(catalogo._token_valido(token))
        catalogo.fecha_vencimiento = False

        catalogo.active = False
        self.assertFalse(catalogo._token_valido(token))
        catalogo.active = True

        catalogo.action_regenerar_enlace()
        self.assertNotEqual(catalogo.token_publico, token)
        self.assertFalse(catalogo._token_valido(token))

        self.assertNotEqual(catalogo.copy().token_publico, catalogo.token_publico)

    def test_enlace_usa_la_direccion_publica(self):
        catalogo = self._catalogo(self.cia_a)
        self.env['ir.config_parameter'].sudo().set_param('sng_catalogo.base_url', '')
        catalogo.invalidate_recordset(['url_publica'])
        self.assertFalse(catalogo.url_publica)
        with self.assertRaisesRegex(UserError, 'sng_catalogo.base_url'):
            catalogo.action_abrir_en_linea()

        self.env['ir.config_parameter'].sudo().set_param('sng_catalogo.base_url', 'https://catalogos.example.com/')
        catalogo.invalidate_recordset(['url_publica'])
        self.assertEqual(catalogo.url_publica,
                         f'https://catalogos.example.com/catalogo/{catalogo.id}/{catalogo.token_publico}')

    def test_permisos_vendedor_y_multicompania(self):
        catalogo_a = self._catalogo(self.cia_a)
        catalogo_b = self._catalogo(self.cia_b)
        vendedor = new_test_user(self.env, login='ct_vendedor', groups='sales_team.group_sale_salesman',
                                 company_id=self.cia_a.id, company_ids=[(6, 0, self.cia_a.ids)])
        como_vendedor = self.env['sng.catalogo'].with_user(vendedor)
        self.assertEqual(como_vendedor.search([('id', 'in', (catalogo_a | catalogo_b).ids)]), catalogo_a)
        self.assertTrue(catalogo_a.with_user(vendedor).token_publico)
        with self.assertRaises(AccessError):
            catalogo_a.with_user(vendedor).action_regenerar_enlace()
        with self.assertRaises(AccessError):
            catalogo_a.with_user(vendedor).action_generar_pdf()
        with self.assertRaises(AccessError):
            como_vendedor.create({'name': 'No', 'company_id': self.cia_a.id})
