# -*- coding: utf-8 -*-
import base64

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def descargar(wizard, nombre, contenido):
    """Guarda ``contenido`` como adjunto del asistente y devuelve la acción
    que lo descarga. Borra antes los archivos que el mismo usuario generó con
    ese asistente, para no acumular adjuntos."""
    Attachment = wizard.env['ir.attachment']
    Attachment.search([
        ('res_model', '=', wizard._name),
        ('create_uid', '=', wizard.env.uid),
    ]).unlink()
    adjunto = Attachment.create({
        'name': nombre,
        'type': 'binary',
        'datas': base64.b64encode(contenido),
        'mimetype': XLSX,
        'res_model': wizard._name,
        'res_id': wizard.id,
    })
    return {
        'type': 'ir.actions.act_url',
        'url': '/web/content/%d?download=true' % adjunto.id,
        'target': 'download',
    }
