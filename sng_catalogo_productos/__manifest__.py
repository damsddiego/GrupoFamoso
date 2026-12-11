# -*- coding: utf-8 -*-
{
    'name': 'SNG - Catálogo de productos (flipbook + PDF)',
    'version': '18.0.1.1.0',
    'category': 'Sales',
    'summary': 'Catálogo de productos con fotos que se comparte por enlace como revista y se descarga en PDF',
    'description': """
Catálogo de productos
=====================
Genera un catálogo en PDF con foto, código, nombre, marca y descripción de los
productos de una compañía, agrupado por categoría o por marca. No lleva precios.

* El PDF se genera de noche (o a pedido) y queda guardado.
* Se comparte con un enlace público con token: se hojea como revista
  (PDF.js + page-flip) y se descarga en PDF.
* El enlace se puede regenerar, archivar o poner con fecha de vencimiento.
* La ruta pública solo entrega el PDF guardado: nunca consulta productos ni genera.
    """,
    'license': 'LGPL-3',
    'author': 'SNG',
    'depends': [
        'mail',
        'sale',
        'stock',
        'droggol_theme_common',
    ],
    'data': [
        'security/ir.model.access.csv',
        'security/ir_rule.xml',
        'report/catalogo_report.xml',
        'report/catalogo_template.xml',
        'views/sng_catalogo_views.xml',
        'views/catalogo_flipbook_templates.xml',
        'data/ir_cron.xml',
    ],
    'installable': True,
    'application': False,
}
