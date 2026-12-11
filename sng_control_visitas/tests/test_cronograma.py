# -*- coding: utf-8 -*-
from datetime import date, datetime

from odoo.tests import tagged

from .common import ControlVisitasCommon


@tagged('post_install', '-at_install', 'sng_control_visitas')
class TestCronograma(ControlVisitasCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Cronograma = cls.env['sng.visita.cronograma']
        cls.ruta_b = cls.env['sng.sales.route'].create({
            'name': 'RUTA B TEST', 'code': 'TESTB'})
        cls.zona_a = cls.env['sng.visita.zona'].create({
            'name': 'ZONA A TEST', 'route_ids': [(6, 0, cls.ruta.ids)]})
        cls.zona_b = cls.env['sng.visita.zona'].create({
            'name': 'ZONA B TEST', 'route_ids': [(6, 0, cls.ruta_b.ids)]})
        # Semanas impares en la zona B, pares en la zona A.
        cls.cronograma = cls.Cronograma.create({
            'company_id': cls.company.id,
            'vendedor_id': cls.agente.id,
            'zona_semana_1': cls.zona_b.id,
            'zona_semana_2': cls.zona_a.id,
            'zona_semana_3': cls.zona_b.id,
            'zona_semana_4': cls.zona_a.id,
        })
        # Lunes 9 de noviembre de 2026: semana 2 del mes (zona A).
        cls.lunes = date(2026, 11, 9)

    def _generar(self, lunes=None):
        return self.Cronograma._sng_generar_pendientes(
            lunes or self.lunes, publicar=False)

    def _pendientes(self, partner):
        return self.Seg.search([('partner_id', '=', partner.id),
                                ('estado', '=', 'pendiente')])

    def test_numero_semana_del_mes(self):
        numero = self.Cronograma._sng_numero_semana
        self.assertEqual(numero(date(2026, 11, 2)), 1)
        self.assertEqual(numero(date(2026, 11, 9)), 2)
        self.assertEqual(numero(date(2026, 11, 23)), 4)
        # La semana del 30-nov tiene el jueves en diciembre: semana 1.
        self.assertEqual(numero(date(2026, 11, 30)), 1)
        self.assertEqual(numero(date(2026, 12, 28)), 5)
        self.assertEqual(self.cronograma._sng_zona_semana(5), self.zona_b)

    def test_lunes_a_evaluar(self):
        evaluar = self.Cronograma._sng_lunes_a_evaluar
        # El cron corre el domingo: la semana que termina ese día.
        self.assertEqual(evaluar(date(2026, 12, 13)), date(2026, 12, 7))
        self.assertEqual(evaluar(date(2026, 12, 14)), date(2026, 12, 7))
        self.assertEqual(evaluar(date(2026, 12, 9)), date(2026, 11, 30))

    def test_no_visitados_pasan_a_televentas(self):
        creados = self._generar()
        self.assertEqual(creados.partner_id, self.cliente | self.cliente2)
        seg = self._pendientes(self.cliente)
        self.assertEqual(len(seg), 1)
        self.assertEqual(seg.origen, 'cronograma')
        self.assertEqual(seg.zona_id, self.zona_a)
        self.assertEqual(seg.semana_visita, self.lunes)
        self.assertEqual(seg.responsable_id, self.natalia)
        self.assertEqual(seg.vendedor_id, self.agente)
        # Semana pasada: televentas la trabaja desde esta semana.
        self.assertEqual(seg.semana, self.Seg._sng_lunes(date.today()))
        self.assertTrue(seg.activity_ids)
        # Sin correo de actividad asignada por cada pendiente.
        self.assertFalse(self.env['mail.mail'].search([
            ('model', '=', 'sng.televentas.seguimiento'),
            ('res_id', 'in', creados.ids)]))
        # Ruta fuera de la zona de la semana.
        self.assertFalse(self._pendientes(self.cliente_tv))

    def test_visitado_en_la_semana_no_pasa(self):
        self._visita(fecha_inicio=datetime(2026, 11, 11, 15, 0))
        creados = self._generar()
        self.assertEqual(creados.partner_id, self.cliente2)

    def test_visita_del_domingo_en_costa_rica_cuenta(self):
        # Domingo 15-nov 20:00 en Costa Rica = lunes 16-nov 02:00 UTC.
        self._visita(fecha_inicio=datetime(2026, 11, 16, 2, 0))
        creados = self._generar()
        self.assertNotIn(self.cliente, creados.partner_id)

    def test_visita_de_otra_semana_no_cuenta(self):
        self._visita(fecha_inicio=datetime(2026, 11, 4, 15, 0))
        creados = self._generar()
        self.assertIn(self.cliente, creados.partner_id)

    def test_semana_de_otra_zona_no_genera(self):
        # Semana 1: el agente recorre la zona B, sin clientes.
        self.assertFalse(self._generar(date(2026, 11, 2)))

    def test_cliente_de_otro_agente_no_pasa(self):
        otro = self.env['res.partner'].create({
            'name': 'Otro Agente', 'is_salesperson': True})
        self.cliente2.assigned_salesperson_id = otro
        creados = self._generar()
        self.assertEqual(creados.partner_id, self.cliente)

    def test_no_duplica(self):
        self._generar()
        self.assertFalse(self._generar())
        self.assertEqual(len(self._pendientes(self.cliente)), 1)

    def test_pendiente_abierto_se_respeta(self):
        self._seguimiento(partner=self.cliente)
        creados = self._generar()
        self.assertEqual(creados.partner_id, self.cliente2)

    def test_cronograma_archivado_no_genera(self):
        self.cronograma.active = False
        self.assertFalse(self._generar())

    def test_asistente(self):
        wiz = self.env['sng.visita.cronograma.generar.wizard'].create({
            'fecha': date(2026, 11, 12)})
        self.assertEqual(wiz.lunes, self.lunes)
        self.assertEqual(wiz.numero_semana, 2)
        action = wiz.action_generar()
        creados = self.Seg.search(action['domain'])
        self.assertEqual(creados.partner_id, self.cliente | self.cliente2)
