# -*- coding: utf-8 -*-
"""Libro de Excel del reporte Ventas por marca.

Lógica pura (sin Odoo): recibe el dict que arma el asistente
``sng.comercial.ventas.marca.wizard`` y devuelve el .xlsx con cinco hojas:
Resumen (por marca), Por producto, Por cliente (cliente y marca),
Por vendedor (vendedor y marca) y Detalle (una fila por línea de factura).

``datos``::

    {
        'compania': 'SAASA',
        'periodo': '01/10/2026 al 31/10/2026',
        'marcas': 'ARMOR, MOTUL',          # o 'Todas las marcas'
        'corte': 'Datos de Odoo al ...',
        'aviso': '',                       # advertencia de productos sin marca, o ''
        'lineas': [{
            'fecha': date, 'documento', 'tipo',   # tipo: 'Factura' o 'NC'
            'cliente', 'vendedor', 'marca', 'codigo', 'producto',
            'cantidad',                    # negativa en NC
            'precio', 'descuento',
            'neto',                        # sin IVA, moneda de la compañía; negativo en NC
        }],
    }

«Docs» cuenta documentos distintos (una factura con dos productos de la
misma marca es un documento; una NC es otro).
"""
import io
from collections import defaultdict
from datetime import datetime, time

import xlsxwriter

# Paleta de sngcloud.app, la misma de sell_in_out_xlsx
AZUL = '#016E94'
AZUL_OSCURO = '#045FA0'
ROSA = '#F84E77'
GRIS = '#32373C'
GRIS_SUAVE = '#6B7280'
BORDE = '#D5DDE2'
FUENTE = 'Calibri'

HEAD = 4            # fila de encabezados (índice 0): título, corte, aviso y una en blanco arriba
FIRST = HEAD + 1    # primera fila de datos

MONTO = 'Venta neta (₡, sin IVA)'


def generar(datos):
    salida = io.BytesIO()
    workbook = xlsxwriter.Workbook(salida, {'in_memory': True})
    workbook.set_properties({
        'title': 'Ventas por marca - %s - %s' % (datos['compania'], datos['periodo']),
        'subject': 'Ventas facturadas por marca, producto, cliente y vendedor',
        'author': 'SNG CLOUD',
        'company': 'SNG CLOUD',
    })
    workbook.formats[0].set_font_name(FUENTE)
    workbook.formats[0].set_font_size(10)

    def fmt(**props):
        props.setdefault('font_name', FUENTE)
        props.setdefault('font_size', 10)
        props.setdefault('font_color', GRIS)
        return workbook.add_format(props)

    celda = {'border': 1, 'border_color': BORDE, 'valign': 'vcenter'}
    total = {'bold': True, 'font_color': '#FFFFFF', 'bg_color': AZUL_OSCURO}
    f = {
        'title': fmt(bold=True, font_size=14, font_color='#FFFFFF', bg_color=AZUL, valign='vcenter', indent=1,
                     text_wrap=True),
        'corte': fmt(font_size=9, font_color=GRIS_SUAVE, valign='vcenter', indent=1),
        'aviso': fmt(bold=True, font_color=ROSA, valign='vcenter', indent=1),
        'header': fmt(bold=True, font_color='#FFFFFF', bg_color=AZUL, align='center', text_wrap=True, **celda),
        'text': fmt(**celda),
        'fecha': fmt(num_format='dd/mm/yyyy', **celda),
        'num': fmt(num_format='#,##0.##;[Red]-#,##0.##', **celda),
        'entero': fmt(num_format='#,##0', **celda),
        'pct': fmt(num_format='0.##', **celda),
        'monto': fmt(num_format='₡#,##0.00;[Red]-₡#,##0.00', **celda),
        'total_label': fmt(**total, **celda),
        'total_num': fmt(num_format='#,##0.##;-#,##0.##', **total, **celda),
        'total_monto': fmt(num_format='₡#,##0.00;-₡#,##0.00', **total, **celda),
    }

    lineas = datos['lineas']
    hojas = (
        ('Resumen', ['Marca'], lambda l: (l['marca'],), [22]),
        ('Por producto', ['Marca', 'Código', 'Producto'],
         lambda l: (l['marca'], l['codigo'], l['producto']), [14, 16, 55]),
        ('Por cliente', ['Cliente', 'Marca'], lambda l: (l['cliente'], l['marca']), [50, 16]),
        ('Por vendedor', ['Vendedor', 'Marca'], lambda l: (l['vendedor'], l['marca']), [35, 16]),
    )
    for nombre, claves, clave_de, anchos in hojas:
        ws = workbook.add_worksheet(nombre)
        hoja = '' if nombre == 'Resumen' else nombre
        _encabezado(ws, len(claves) + 2, hoja, datos, f, con_aviso=not hoja)
        _agrupado(ws, lineas, claves, clave_de, anchos, f)
    _detalle(workbook.add_worksheet('Detalle'), datos, f)

    workbook.close()
    return salida.getvalue()


def _encabezado(ws, ultima_col, hoja, datos, f, con_aviso=False):
    """Título «<compañía> — Ventas <marcas>, <periodo>» (más la hoja, salvo en
    Resumen). Va con ajuste de línea porque el nombre legal de la compañía es
    largo y una celda combinada no se desborda."""
    marcas = datos['marcas']
    if marcas == 'Todas las marcas':
        marcas = 'de todas las marcas'
    titulo = '%s — Ventas %s, %s' % (datos['compania'], marcas, datos['periodo'])
    if hoja:
        titulo += ' — %s' % hoja
    ws.set_row(0, 44)
    ws.merge_range(0, 0, 0, ultima_col, titulo, f['title'])
    ws.merge_range(1, 0, 1, ultima_col, datos['corte'], f['corte'])
    if con_aviso and datos.get('aviso'):
        ws.merge_range(2, 0, 2, ultima_col, datos['aviso'], f['aviso'])


def _agrupado(ws, lineas, claves, clave_de, anchos, f):
    """Una fila por clave con cantidad, documentos distintos y neto, ordenada
    por neto descendente, y la fila Total al final."""
    grupos = defaultdict(lambda: [0.0, set(), 0.0])
    for linea in lineas:
        grupo = grupos[clave_de(linea)]
        grupo[0] += linea['cantidad']
        grupo[1].add(linea['documento'])
        grupo[2] += linea['neto']

    n = len(claves)
    ws.write_row(HEAD, 0, claves + ['Cantidad', 'Docs', MONTO], f['header'])
    ws.set_row(HEAD, 30)
    for col, ancho in enumerate(anchos):
        ws.set_column(col, col, ancho)
    ws.set_column(n, n + 1, 12)
    ws.set_column(n + 2, n + 2, 20)

    fila = FIRST
    for clave, (cantidad, docs, neto) in sorted(grupos.items(), key=lambda kv: (-kv[1][2], kv[0])):
        ws.write_row(fila, 0, clave, f['text'])
        ws.write_number(fila, n, cantidad, f['num'])
        ws.write_number(fila, n + 1, len(docs), f['entero'])
        ws.write_number(fila, n + 2, neto, f['monto'])
        fila += 1

    ws.write(fila, 0, 'Total', f['total_label'])
    for col in range(1, n):
        ws.write_blank(fila, col, None, f['total_label'])
    ws.write_number(fila, n, sum(l['cantidad'] for l in lineas), f['total_num'])
    ws.write_blank(fila, n + 1, None, f['total_label'])
    ws.write_number(fila, n + 2, sum(l['neto'] for l in lineas), f['total_monto'])
    ws.freeze_panes(FIRST, 0)


def _detalle(ws, datos, f):
    columnas = [
        ('Fecha', 'fecha', 12, 'fecha'), ('Documento', 'documento', 22, 'text'), ('Tipo', 'tipo', 9, 'text'),
        ('Cliente', 'cliente', 36, 'text'), ('Vendedor', 'vendedor', 30, 'text'), ('Marca', 'marca', 14, 'text'),
        ('Código', 'codigo', 16, 'text'), ('Producto', 'producto', 50, 'text'),
        ('Cantidad', 'cantidad', 11, 'num'), ('Precio unit.', 'precio', 14, 'monto'),
        ('Desc. %', 'descuento', 9, 'pct'), ('Venta neta (₡)', 'neto', 16, 'monto'),
    ]
    _encabezado(ws, len(columnas) - 1, 'Detalle', datos, f)
    ws.write_row(HEAD, 0, [c[0] for c in columnas], f['header'])
    ws.set_row(HEAD, 30)
    for col, (_titulo, _campo, ancho, _formato) in enumerate(columnas):
        ws.set_column(col, col, ancho)

    fila = FIRST
    for linea in datos['lineas']:
        for col, (_titulo, campo, _ancho, formato) in enumerate(columnas):
            valor = linea[campo]
            if formato == 'fecha':
                ws.write_datetime(fila, col, datetime.combine(valor, time()), f['fecha'])
            elif formato == 'text':
                ws.write_string(fila, col, valor or '', f['text'])
            else:
                ws.write_number(fila, col, valor or 0.0, f[formato])
        fila += 1
    ws.autofilter(HEAD, 0, max(fila - 1, HEAD), len(columnas) - 1)
    ws.freeze_panes(FIRST, 0)

