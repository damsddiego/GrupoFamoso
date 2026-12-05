# -*- coding: utf-8 -*-
{
    'name': 'SNG Ruteros - Faltantes (ventas perdidas por falta de stock)',
    'summary': 'Registra la demanda que los ruteros no pudieron atender por '
               'falta de stock (desde la app app_ruteros y desde los rechazos '
               'de entrega) y la muestra en el Sugerido de Compras.',
    'version': '18.0.1.0.0',
    'category': 'Inventory/Reporting',
    'author': 'SNG',
    'website': 'https://sngcloud.com',
    'depends': ['sale_stock', 'sng_purchase_suggestion'],
    'data': [
        'security/ir.model.access.csv',
        'security/sng_ruteros_faltante_rules.xml',
        'views/sng_ruteros_faltante_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
