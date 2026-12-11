# -*- coding: utf-8 -*-

ROLES_POR_NOMBRE = (
    ('pilar', ('PILAR',)),
    ('base', ('BASE',)),
    ('volumen', ('VOLUMEN',)),
    ('marca', ('MARCA', 'BRAND')),
)


def post_init_hook(env):
    marcar_atributos(env)


def marcar_atributos(env):
    """Marca los atributos PILAR / BASE / VOLUMEN / MARCA que ya existen.

    Se crearon a mano (sin XML ID), así que se buscan por nombre (en cada idioma
    instalado, porque el nombre es traducible) y solo se marcan si no hay
    ambigüedad. Si varios atributos se llaman igual, se queda el único que
    tenga productos (en producción hay un «brand» vacío junto al «Marca» que
    se usa). Al marcar el de volumen, el propio modelo propone los litros de
    cada valor. Lo llaman la instalación y la migración a 18.0.1.3.0.
    """
    Attribute = env['product.attribute'].with_context(active_test=False)
    idiomas = [code for code, _name in env['res.lang'].get_installed()]
    for rol, nombres in ROLES_POR_NOMBRE:
        if Attribute.search_count([('sng_comercial_rol', '=', rol)]):
            continue
        candidatos = Attribute.browse()
        for lang in idiomas:
            for nombre in nombres:
                candidatos |= Attribute.with_context(lang=lang).search([('name', '=ilike', nombre)])
        if len(candidatos) > 1:
            candidatos = candidatos.filtered('attribute_line_ids')
        if len(candidatos) == 1:
            candidatos.sng_comercial_rol = rol
