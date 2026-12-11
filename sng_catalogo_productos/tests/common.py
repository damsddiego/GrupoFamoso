# -*- coding: utf-8 -*-
import base64
import io

from PIL import Image

from odoo import Command


def imagen_png(color=(200, 30, 30, 255), formato='PNG'):
    """Imagen chica con transparencia, como las fotos reales de producto (PNG o WebP)."""
    salida = io.BytesIO()
    Image.new('RGBA', (64, 48), color).save(salida, formato)
    return base64.b64encode(salida.getvalue())


class CatalogoCommon:
    """Dos compañías nuevas, para que los productos reales de la copia no se mezclen."""

    @classmethod
    def _preparar_datos(cls):
        env = cls.env
        cls.cia_a = env['res.company'].create({'name': 'Catálogo Cía A', 'primary_color': '#af0000', 'secondary_color': '#505050'})
        cls.cia_b = env['res.company'].create({'name': 'Catálogo Cía B'})

        Categoria = env['product.category']
        cls.cat_raiz = Categoria.create({'name': 'CT Llantas'})
        cls.cat_hija = Categoria.create({'name': 'CT Moto', 'parent_id': cls.cat_raiz.id})
        cls.cat_otra = Categoria.create({'name': 'CT Aceites'})

        cls.atributo_marca = env['product.attribute'].create({
            'name': 'CT Marca', 'display_type': 'radio_image', 'dr_is_brand': True, 'create_variant': 'no_variant',
            'value_ids': [Command.create({'name': 'Alfa'}), Command.create({'name': 'Beta'})],
        })
        cls.alfa, cls.beta = cls.atributo_marca.value_ids
        cls.foto = imagen_png()

    @classmethod
    def _producto(cls, nombre, compania, categoria, marca=None, foto=True, **valores):
        vals = {
            'name': nombre,
            'company_id': compania.id if compania else False,
            'categ_id': categoria.id,
            'type': 'consu',
            'sale_ok': True,
            'image_1920': cls.foto if foto else False,
            **valores,
        }
        if marca:
            vals['attribute_line_ids'] = [Command.create({
                'attribute_id': cls.atributo_marca.id, 'value_ids': [Command.set(marca.ids)],
            })]
        return cls.env['product.template'].create(vals)

    @classmethod
    def _catalogo(cls, compania, **valores):
        return cls.env['sng.catalogo'].create({
            'name': 'Catálogo de prueba',
            'company_id': compania.id,
            'atributo_marca_id': cls.atributo_marca.id,
            **valores,
        })
