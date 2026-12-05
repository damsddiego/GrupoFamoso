# -*- coding: utf-8 -*-
"""Libro de Excel del reporte Sell in / Sell out.

Lógica pura (sin Odoo): recibe el dict que arma el asistente
``sng.comercial.sell.wizard`` y devuelve el archivo .xlsx con cinco hojas:
RESUMEN (una fila por mes), BASE DATOS (una fila por producto), POR MES
(producto y mes), TABLA (por pilar y base) y Notas.

``datos``::

    {
        'companias': 'SAASA',                 # texto para los títulos
        'periodo': '01/07/2026 al 30/11/2026',
        'corte': 'Datos de Odoo al ...',
        'meses': ['2026-07', '2026-08'],      # columnas de mes, en orden
        'filas': [{
            'compania', 'codigo', 'descripcion', 'base', 'pilar',
            'volumen',                        # litros por unidad
            'stock', 'transito', 'bodega',
            'ini_mes': {'2026-07': 40.0},     # stock propio al empezar el mes
            'in_mes': {'2026-07': 10.0}, 'out_mes': {...},
            'monto_mes': {'2026-07': 9500.0}, # vendido sin impuestos, moneda de la compañía
            'clientes_mes': {'2026-07': 3},   # clientes distintos que lo compraron en el mes
            'clientes': 5,                    # ... y en todo el periodo
            'proveedores',
        }],
        # Clientes distintos: no se pueden sumar, así que cada nivel viene contado.
        'clientes_grupo': {('MCO', 'MINERAL'): {'meses': {'2026-07': 4}, 'total': 6}},  # (pilar, base)
        'clientes_mes': {'2026-07': 5},
        'clientes_total': 8,
    }
"""
import io
from collections import defaultdict

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio',
         'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')

# Paleta de sngcloud.app
AZUL = '#016E94'
TURQUESA = '#1BAAA0'
AZUL_OSCURO = '#045FA0'
GRIS = '#32373C'
GRIS_SUAVE = '#6B7280'
AZUL_PALIDO = '#E6F1F5'
TURQUESA_PALIDO = '#E8F6F5'
GRIS_PALIDO = '#F3F4F6'
BORDE = '#D5DDE2'
FUENTE = 'Calibri'

HEAD = 3            # fila de encabezados (índice 0)
FIRST = HEAD + 1    # primera fila de datos


def nombre_mes(mes):
    """«Julio 2026» a partir de «2026-07»."""
    anio, numero = mes.split('-')
    return '%s %s' % (MESES[int(numero) - 1].capitalize(), anio)


def _total_mes(fila, clave):
    return sum(fila.get(clave, {}).values())


def generar(datos):
    salida = io.BytesIO()
    workbook = xlsxwriter.Workbook(salida, {'in_memory': True})
    workbook.set_properties({
        'title': 'Sell in / Sell out - %s' % datos['periodo'],
        'subject': 'Compras recibidas y ventas facturadas en unidades y litros',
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
    numero = '#,##0.##;[Red]-#,##0.##'
    moneda = '₡#,##0.00;[Red]-₡#,##0.00'
    f = {
        'title': fmt(bold=True, font_size=16, font_color='#FFFFFF', bg_color=AZUL, valign='vcenter', indent=1),
        'corte': fmt(font_size=9, font_color=GRIS_SUAVE, valign='vcenter', indent=1),
        'header': fmt(bold=True, font_color='#FFFFFF', bg_color=AZUL, align='center', text_wrap=True, **celda),
        'header_in': fmt(bold=True, font_color='#FFFFFF', bg_color=TURQUESA, align='center', text_wrap=True, **celda),
        'header_ini': fmt(bold=True, font_color='#FFFFFF', bg_color=GRIS_SUAVE, align='center', text_wrap=True, **celda),
        'header_out': fmt(bold=True, font_color='#FFFFFF', bg_color=AZUL_OSCURO, align='center', text_wrap=True, **celda),
        'text': fmt(**celda),
        'text_bold': fmt(bold=True, **celda),
        'num': fmt(num_format=numero, **celda),
        'in': fmt(num_format=numero, bg_color=TURQUESA_PALIDO, **celda),
        'out': fmt(num_format=numero, bg_color=AZUL_PALIDO, **celda),
        'ini': fmt(num_format=numero, bg_color=GRIS_PALIDO, **celda),
        'monto': fmt(num_format=moneda, bg_color=AZUL_PALIDO, **celda),
        'total_label': fmt(bold=True, font_color='#FFFFFF', bg_color=AZUL_OSCURO, **celda),
        'total_num': fmt(bold=True, font_color='#FFFFFF', bg_color=AZUL_OSCURO,
                         num_format='#,##0.##;-#,##0.##', **celda),
        'total_monto': fmt(bold=True, font_color='#FFFFFF', bg_color=AZUL_OSCURO,
                           num_format='₡#,##0.00;-₡#,##0.00', **celda),
        'note': fmt(text_wrap=True, valign='top'),
        'note_title': fmt(bold=True, font_color=AZUL, valign='top'),
    }

    # Se crean en el orden en que se leen.
    hojas = {nombre: workbook.add_worksheet(nombre)
             for nombre in ('RESUMEN', 'BASE DATOS', 'POR MES', 'TABLA', 'Notas')}
    _hoja_resumen(hojas['RESUMEN'], datos, f)
    _hoja_base(hojas['BASE DATOS'], datos, f)
    _hoja_por_mes(hojas['POR MES'], datos, f)
    _hoja_tabla(hojas['TABLA'], datos, f)
    _hoja_notas(hojas['Notas'], datos, f)

    workbook.close()
    return salida.getvalue()


def _encabezado(ws, ultima_col, titulo, subtitulo, f):
    ws.set_row(0, 34)
    ws.merge_range(0, 0, 0, ultima_col, titulo, f['title'])
    ws.merge_range(1, 0, 1, ultima_col, subtitulo, f['corte'])


def _fila_total(ws, fila, ultima_col, sumas, f, montos=()):
    """Fila de totales: ``sumas`` es {columna: valor}; se escribe como SUBTOTAL
    para que respete los filtros. ``montos`` son las columnas en moneda."""
    ws.write(fila, 0, 'Total', f['total_label'])
    for col in range(1, ultima_col + 1):
        if col in sumas:
            letra = xl_col_to_name(col)
            ws.write_formula(fila, col, '=SUBTOTAL(109,%s%d:%s%d)' % (letra, FIRST + 1, letra, fila),
                             f['total_monto' if col in montos else 'total_num'], sumas[col])
        else:
            ws.write_blank(fila, col, None, f['total_label'])


def _hoja_resumen(ws, datos, f):
    """Una fila por mes: inventario inicial, sell in, sell out, monto y a
    cuántos clientes se les vendió."""
    filas = datos['filas']
    clientes_mes = datos.get('clientes_mes', {})
    columnas = [
        ('MES', 18, 'header'), ('INV. INICIAL LITROS', 14, 'header_ini'),
        ('SELL IN UNIDADES', 12, 'header_in'), ('SELL IN LITROS', 12, 'header_in'),
        ('SELL OUT UNIDADES', 12, 'header_out'), ('SELL OUT LITROS', 12, 'header_out'),
        ('SELL OUT MONTO', 18, 'header_out'), ('CLIENTES', 10, 'header_out'),
        ('MONTO POR CLIENTE', 16, 'header_out'), ('LITROS POR CLIENTE', 12, 'header_out'),
    ]
    ultima = len(columnas) - 1
    _encabezado(ws, ultima, 'Resumen por mes · %s · %s' % (datos['companias'], datos['periodo']), datos['corte'], f)
    ws.set_row(HEAD, 32)
    for col, (titulo, ancho, estilo) in enumerate(columnas):
        ws.set_column(col, col, ancho)
        ws.write(HEAD, col, titulo, f[estilo])

    def por_cliente(fila_excel, letra, valor, clientes, celda):
        return ('=IF(H%d>0,%s%d/H%d,"")' % (fila_excel, letra, fila_excel, fila_excel), f[celda],
                valor / clientes if clientes else '')

    totales = [0.0] * 5
    r = FIRST
    for mes in datos['meses']:
        inicial = sum(x.get('ini_mes', {}).get(mes, 0.0) * x['volumen'] for x in filas)
        qty_in = sum(x['in_mes'].get(mes, 0.0) for x in filas)
        litros_in = sum(x['in_mes'].get(mes, 0.0) * x['volumen'] for x in filas)
        qty_out = sum(x['out_mes'].get(mes, 0.0) for x in filas)
        litros_out = sum(x['out_mes'].get(mes, 0.0) * x['volumen'] for x in filas)
        monto = sum(x.get('monto_mes', {}).get(mes, 0.0) for x in filas)
        clientes = clientes_mes.get(mes, 0)
        ws.write_string(r, 0, nombre_mes(mes), f['text_bold'])
        ws.write_number(r, 1, inicial, f['ini'])
        ws.write_number(r, 2, qty_in, f['in'])
        ws.write_number(r, 3, litros_in, f['in'])
        ws.write_number(r, 4, qty_out, f['out'])
        ws.write_number(r, 5, litros_out, f['out'])
        ws.write_number(r, 6, monto, f['monto'])
        ws.write_number(r, 7, clientes, f['out'])
        ws.write_formula(r, 8, *por_cliente(r + 1, 'G', monto, clientes, 'monto'))
        ws.write_formula(r, 9, *por_cliente(r + 1, 'F', litros_out, clientes, 'out'))
        for i, valor in enumerate((qty_in, litros_in, qty_out, litros_out, monto)):
            totales[i] += valor
        r += 1
    ws.write(r, 0, 'Total', f['total_label'])
    ws.write_blank(r, 1, None, f['total_label'])   # el inventario inicial no se suma entre meses
    for i, valor in enumerate(totales):
        letra = xl_col_to_name(2 + i)
        ws.write_formula(r, 2 + i, '=SUM(%s%d:%s%d)' % (letra, FIRST + 1, letra, r),
                         f['total_monto' if i == 4 else 'total_num'], valor)
    clientes_total = datos.get('clientes_total', 0)
    ws.write_number(r, 7, clientes_total, f['total_num'])
    ws.write_formula(r, 8, '=IF(H%d>0,G%d/H%d,"")' % (r + 1, r + 1, r + 1), f['total_monto'],
                     totales[4] / clientes_total if clientes_total else '')
    ws.write_formula(r, 9, '=IF(H%d>0,F%d/H%d,"")' % (r + 1, r + 1, r + 1), f['total_num'],
                     totales[3] / clientes_total if clientes_total else '')
    ws.merge_range(r + 1, 0, r + 1, ultima,
                   'Clientes del total = clientes distintos de todo el periodo; no es la suma de los meses.', f['corte'])
    ws.freeze_panes(FIRST, 1)


def _hoja_base(ws, datos, f):
    filas = datos['filas']
    # (título, ancho, clave o fórmula, formato de encabezado, formato de celda)
    columnas = [
        ('CÓDIGO', 10, 'codigo', 'header', 'text'),
        ('BASE', 15, 'base', 'header', 'text'),
        ('PILAR', 9, 'pilar', 'header', 'text'),
        ('DESCRIPCIÓN', 58, 'descripcion', 'header', 'text'),
        ('VOLUMEN (L)', 9, 'volumen', 'header', 'num'),
        ('STOCK', 10, 'stock', 'header', 'num'),
        ('TRÁNSITO', 10, 'transito', 'header', 'num'),
        ('BODEGA GRUPO', 10, 'bodega', 'header', 'num'),
        ('TOTAL', 10, '=F{r}+G{r}+H{r}', 'header', 'num'),
        ('TOTAL LITROS', 12, '=I{r}*E{r}', 'header', 'num'),
        ('SELL IN UNIDADES', 11, 'sell_in', 'header_in', 'in'),
        ('SELL IN LITROS', 12, '=K{r}*E{r}', 'header_in', 'in'),
        ('SELL OUT UNIDADES', 11, 'sell_out', 'header_out', 'out'),
        ('SELL OUT LITROS', 12, '=M{r}*E{r}', 'header_out', 'out'),
        ('SELL OUT MONTO', 16, 'sell_out_monto', 'header_out', 'monto'),
        ('CLIENTES', 10, 'clientes', 'header_out', 'out'),
        ('PROVEEDOR', 40, 'proveedores', 'header', 'text'),
        ('COMPAÑÍA', 30, 'compania', 'header', 'text'),
    ]
    ultima = len(columnas) - 1
    _encabezado(ws, ultima, 'Sell in / Sell out · %s · %s' % (datos['companias'], datos['periodo']),
                datos['corte'], f)
    ws.set_row(HEAD, 32)
    for col, (titulo, ancho, _clave, estilo, _celda) in enumerate(columnas):
        ws.set_column(col, col, ancho)
        ws.write(HEAD, col, titulo, f[estilo])

    sumas = defaultdict(float)
    for offset, fila in enumerate(filas):
        r = FIRST + offset
        total = fila['stock'] + fila['transito'] + fila['bodega']
        valores = dict(fila, sell_in=_total_mes(fila, 'in_mes'), sell_out=_total_mes(fila, 'out_mes'),
                       sell_out_monto=_total_mes(fila, 'monto_mes'), clientes=fila.get('clientes', 0))
        calculados = {
            8: total,
            9: total * fila['volumen'],
            11: valores['sell_in'] * fila['volumen'],
            13: valores['sell_out'] * fila['volumen'],
        }
        for col, (_titulo, _ancho, clave, _estilo, celda) in enumerate(columnas):
            if clave.startswith('='):
                valor = calculados[col]
                ws.write_formula(r, col, clave.format(r=r + 1), f[celda], valor)
            else:
                valor = valores[clave]
                if isinstance(valor, str):
                    ws.write_string(r, col, valor, f[celda])
                    continue
                ws.write_number(r, col, valor, f[celda])
            if 5 <= col <= 14:
                sumas[col] += valor
    last = FIRST + len(filas) - 1
    # Los clientes no se totalizan: un mismo cliente compra varios productos.
    _fila_total(ws, last + 1, ultima, {col: sumas[col] for col in range(5, 15)}, f, montos=(14,))
    ws.autofilter(HEAD, 0, last, ultima)
    ws.freeze_panes(FIRST, 1)


def _hoja_por_mes(ws, datos, f):
    columnas = [
        ('MES', 16), ('CÓDIGO', 10), ('DESCRIPCIÓN', 58), ('BASE', 15), ('PILAR', 9), ('VOLUMEN (L)', 9),
        ('INV. INICIAL UNIDADES', 11), ('INV. INICIAL LITROS', 12),
        ('SELL IN UNIDADES', 11), ('SELL IN LITROS', 12), ('SELL OUT UNIDADES', 11), ('SELL OUT LITROS', 12),
        ('SELL OUT MONTO', 16), ('PRECIO PROMEDIO', 13), ('CLIENTES', 10),
        ('COMPAÑÍA', 30),
    ]
    ultima = len(columnas) - 1
    _encabezado(ws, ultima, 'Sell in / Sell out por mes · %s · %s' % (datos['companias'], datos['periodo']),
                'Una fila por producto y mes. El inventario inicial es el stock propio al empezar el mes, '
                'antes de su sell in y sell out; no se suma entre meses. Clientes = clientes distintos que '
                'compraron el producto en el mes.', f)
    ws.set_row(HEAD, 32)
    for col, (titulo, ancho) in enumerate(columnas):
        ws.set_column(col, col, ancho)
        estilo = {6: 'header_ini', 7: 'header_ini', 8: 'header_in', 9: 'header_in',
                  10: 'header_out', 11: 'header_out', 12: 'header_out', 13: 'header_out',
                  14: 'header_out'}.get(col, 'header')
        ws.write(HEAD, col, titulo, f[estilo])

    sumas = defaultdict(float)
    r = FIRST
    for mes in datos['meses']:
        for fila in datos['filas']:
            qty_in, qty_out = fila['in_mes'].get(mes, 0.0), fila['out_mes'].get(mes, 0.0)
            inicial = fila.get('ini_mes', {}).get(mes, 0.0)
            monto = fila.get('monto_mes', {}).get(mes, 0.0)
            ws.write_string(r, 0, nombre_mes(mes), f['text'])
            ws.write_string(r, 1, fila['codigo'], f['text'])
            ws.write_string(r, 2, fila['descripcion'], f['text'])
            ws.write_string(r, 3, fila['base'], f['text'])
            ws.write_string(r, 4, fila['pilar'], f['text'])
            ws.write_number(r, 5, fila['volumen'], f['num'])
            ws.write_number(r, 6, inicial, f['ini'])
            ws.write_formula(r, 7, '=G%d*F%d' % (r + 1, r + 1), f['ini'], inicial * fila['volumen'])
            ws.write_number(r, 8, qty_in, f['in'])
            ws.write_formula(r, 9, '=I%d*F%d' % (r + 1, r + 1), f['in'], qty_in * fila['volumen'])
            ws.write_number(r, 10, qty_out, f['out'])
            ws.write_formula(r, 11, '=K%d*F%d' % (r + 1, r + 1), f['out'], qty_out * fila['volumen'])
            ws.write_number(r, 12, monto, f['monto'])
            # Precio promedio por unidad; sin ventas netas en el mes queda vacío.
            ws.write_formula(r, 13, '=IF(K%d>0,M%d/K%d,"")' % (r + 1, r + 1, r + 1), f['monto'],
                             monto / qty_out if qty_out > 0 else '')
            ws.write_number(r, 14, fila.get('clientes_mes', {}).get(mes, 0), f['out'])
            ws.write_string(r, 15, fila['compania'], f['text'])
            sumas[8] += qty_in
            sumas[9] += qty_in * fila['volumen']
            sumas[10] += qty_out
            sumas[11] += qty_out * fila['volumen']
            sumas[12] += monto
            r += 1
    # El inventario inicial no se totaliza: sumarlo entre meses no significa nada.
    _fila_total(ws, r, ultima, {col: sumas[col] for col in range(8, 13)}, f, montos=(12,))
    ws.autofilter(HEAD, 0, r - 1, ultima)
    ws.freeze_panes(FIRST, 2)


def _hoja_tabla(ws, datos, f):
    """Por PILAR → BASE: litros de inventario de hoy, inventario inicial de
    cada mes, sell in y sell out por mes y total, y monto vendido."""
    meses = datos['meses']
    grupos = defaultdict(list)
    for fila in datos['filas']:
        grupos[(fila['pilar'], fila['base'] or '(sin base)')].append(fila)
    claves = sorted(grupos)

    titulos = ['PILAR', 'BASE', 'LITROS INVENTARIO']
    titulos += ['INV. INICIAL L %s' % nombre_mes(mes) for mes in meses]
    titulos += ['SELL IN L %s' % nombre_mes(mes) for mes in meses] + ['SELL IN L TOTAL']
    titulos += ['SELL OUT L %s' % nombre_mes(mes) for mes in meses] + ['SELL OUT L TOTAL']
    titulos += ['SELL OUT ₡ %s' % nombre_mes(mes) for mes in meses] + ['SELL OUT ₡ TOTAL']
    titulos += ['CLIENTES %s' % nombre_mes(mes) for mes in meses] + ['CLIENTES TOTAL']
    ultima = len(titulos) - 1
    _encabezado(ws, ultima, 'Litros por pilar y base · %s · %s' % (datos['companias'], datos['periodo']),
                'Inventario = stock + tránsito + bodega grupo de hoy, en litros. Inv. inicial = stock propio '
                'al empezar cada mes. Sell in y sell out en litros por mes; el monto vendido va sin impuestos. '
                'Clientes = clientes distintos; su total no es la suma de las filas.', f)
    ws.set_row(HEAD, 42)
    ws.set_column(0, 1, 15)
    ws.set_column(2, ultima, 12)
    inicio_in = 3 + len(meses)
    inicio_out = inicio_in + len(meses) + 1
    inicio_monto = inicio_out + len(meses) + 1
    inicio_clientes = inicio_monto + len(meses) + 1
    ws.set_column(inicio_monto, inicio_clientes - 1, 16)
    for col, titulo in enumerate(titulos):
        estilo = ('header' if col < 3 else 'header_ini' if col < inicio_in
                  else 'header_in' if col < inicio_out else 'header_out')
        ws.write(HEAD, col, titulo, f[estilo])

    sumas = defaultdict(float)
    r = FIRST
    pilar_previo = None
    for pilar, base in claves:
        filas = grupos[(pilar, base)]
        ws.write_string(r, 0, pilar if pilar != pilar_previo else '', f['text_bold'])
        pilar_previo = pilar
        ws.write_string(r, 1, base, f['text'])
        inventario = sum((x['stock'] + x['transito'] + x['bodega']) * x['volumen'] for x in filas)
        ws.write_number(r, 2, inventario, f['num'])
        sumas[2] += inventario
        col = 3
        for mes in meses:
            litros = sum(x.get('ini_mes', {}).get(mes, 0.0) * x['volumen'] for x in filas)
            ws.write_number(r, col, litros, f['ini'])
            sumas[col] += litros
            col += 1
        for clave, celda in (('in_mes', 'in'), ('out_mes', 'out'), ('monto_mes', 'monto')):
            en_litros = clave != 'monto_mes'   # el monto ya viene en moneda
            total = 0.0
            for mes in meses:
                valor = sum(x.get(clave, {}).get(mes, 0.0) * (x['volumen'] if en_litros else 1.0) for x in filas)
                ws.write_number(r, col, valor, f[celda])
                sumas[col] += valor
                total += valor
                col += 1
            if meses:
                rango = '%s%d:%s%d' % (xl_col_to_name(col - len(meses)), r + 1, xl_col_to_name(col - 1), r + 1)
                ws.write_formula(r, col, '=SUM(%s)' % rango, f[celda], total)
            else:
                ws.write_number(r, col, 0, f[celda])
            sumas[col] += total
            col += 1
        # Clientes distintos del grupo: vienen contados, no salen de sumar productos.
        clientes = datos.get('clientes_grupo', {}).get((pilar, '' if base == '(sin base)' else base), {})
        for mes in meses:
            ws.write_number(r, col, clientes.get('meses', {}).get(mes, 0), f['out'])
            col += 1
        ws.write_number(r, col, clientes.get('total', 0), f['out'])
        r += 1
    ws.write(r, 0, 'Total', f['total_label'])
    ws.write_blank(r, 1, None, f['total_label'])
    for offset, mes in enumerate(meses):
        ws.write_number(r, inicio_clientes + offset, datos.get('clientes_mes', {}).get(mes, 0), f['total_num'])
    ws.write_number(r, ultima, datos.get('clientes_total', 0), f['total_num'])
    for col in range(2, inicio_clientes):
        letra = xl_col_to_name(col)
        ws.write_formula(r, col, '=SUM(%s%d:%s%d)' % (letra, FIRST + 1, letra, r),
                         f['total_monto' if col >= inicio_monto else 'total_num'], sumas[col])
    ws.freeze_panes(FIRST, 2)


def _hoja_notas(ws, datos, f):
    ws.hide_gridlines(2)
    ws.set_column(0, 0, 24)
    ws.set_column(1, 1, 100)
    _encabezado(ws, 1, 'Cómo leer este reporte', datos['corte'], f)
    notas = [
        ('Productos', 'Productos con valor en el atributo de pilar, de las compañías: %s.' % datos['companias']),
        ('Periodo', 'Del %s. %s' % (datos['periodo'], datos['corte'])),
        ('Sell in', 'Compras recibidas: cantidades que entraron a bodega desde órdenes de compra, menos '
                    'devoluciones a proveedor. Mes = fecha de recepción (hora de Costa Rica).'),
        ('Sell out', 'Cantidades facturadas desde órdenes de venta: facturas de cliente publicadas menos notas '
                     'de crédito publicadas, solo líneas ligadas a una orden de venta. Mes = fecha de la factura.'),
        ('Monto vendido', 'Subtotal de las líneas facturadas: sin impuestos y con los descuentos ya aplicados, '
                          'en la moneda de la compañía. Las notas de crédito restan. '
                          'Precio promedio = monto ÷ unidades vendidas del mes.'),
        ('Clientes', 'Clientes distintos con al menos una factura en el mes (sucursales y contactos de una misma '
                     'empresa cuentan como un cliente; las notas de crédito no suman clientes). No se pueden '
                     'sumar: un cliente compra varios productos y en varios meses. Por eso cada total de '
                     'clientes viene contado aparte y en BASE DATOS y POR MES la fila Total queda vacía.'),
        ('Litros', 'Cantidad × VOLUMEN (litros por unidad del valor del atributo de volumen: '
                   '1L = 1, 400 ml = 0.4, estañón = 208).'),
        ('Inventario inicial', 'Stock propio de la compañía en ubicaciones internas al empezar cada mes (o al '
                               'inicio del periodo, si empieza a medio mes), antes del sell in y sell out de '
                               'ese mes. No incluye tránsito ni bodega del grupo. Inicial + sell in − sell out '
                               'no da exacto el inicial del mes siguiente: el sell out va por fecha de factura '
                               'y el stock sale al entregar, y además hay ajustes, devoluciones y traslados.'),
        ('Inventario', 'STOCK es el inventario actual en ubicaciones internas de la compañía. TRÁNSITO es lo '
                       'pendiente de recibir en órdenes de compra confirmadas. BODEGA GRUPO es el stock de la '
                       'compañía bodega del grupo para la misma referencia interna. Son datos al momento de '
                       'generar el archivo, no del periodo.'),
    ]
    for offset, (titulo, texto) in enumerate(notas):
        ws.set_row(HEAD + offset, 60)
        ws.write(HEAD + offset, 0, titulo, f['note_title'])
        ws.write(HEAD + offset, 1, texto, f['note'])
