from odoo import fields
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCancelarReemplazada(TransactionCase):
    """La rechazada se cancela sola cuando Hacienda acepta su reemplazo."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.sng_cancelar_rechazada_reemplazada = True
        cls.income_account = cls.env["account.account"].create({
            "name": "Ingresos de prueba",
            "code": "TSTRJI",
            "account_type": "income",
            "company_ids": [(6, 0, cls.company.ids)],
        })
        cls.receivable_account = cls.env["account.account"].create({
            "name": "Cuentas por cobrar de prueba",
            "code": "TSTRJR",
            "account_type": "asset_receivable",
            "reconcile": True,
            "company_ids": [(6, 0, cls.company.ids)],
        })
        cls.partner = cls.env["res.partner"].create({
            "name": "Cliente con documento rechazado",
            "customer_rank": 1,
            "property_account_receivable_id": cls.receivable_account.id,
        })

    def _documento(self, move_type="out_invoice"):
        """Documento confirmado sin comprobante: la base de pruebas no firma ni envía."""
        move = self.env["account.move"].create({
            "move_type": move_type,
            "partner_id": self.partner.id,
            "invoice_date": fields.Date.context_today(self.env.user),
            "tipo_documento": "disabled",
            "invoice_line_ids": [(0, 0, {
                "name": "Venta de prueba",
                "quantity": 1.0,
                "price_unit": 1000.0,
                "account_id": self.income_account.id,
                "tax_ids": [(5, 0, 0)],
            })],
        })
        move.action_post()
        return move

    def _rechazada(self, move_type="out_invoice"):
        move = self._documento(move_type)
        move.state_tributacion = "rechazado"
        return move

    def _reemplazo_confirmado(self, rechazada):
        action = rechazada.action_create_replacement_invoice()
        reemplazo = self.env["account.move"].browse(action["res_id"])
        reemplazo.action_post()
        return reemplazo

    def _actividades(self, move):
        return self.env["mail.activity"].search([
            ("res_model", "=", "account.move"), ("res_id", "=", move.id),
        ])

    def test_reemplazo_aceptado_cancela_la_rechazada(self):
        rechazada = self._rechazada()
        reemplazo = self._reemplazo_confirmado(rechazada)
        self.assertEqual(rechazada.state, "posted")

        reemplazo.state_tributacion = "aceptado"

        self.assertEqual(rechazada.state, "cancel")
        self.assertEqual(reemplazo.state, "posted")
        self.assertEqual(rechazada.rejected_invoice_history_ids.state, "accepted")
        self.assertFalse(self._actividades(rechazada))

    def test_nota_de_credito_rechazada_tambien_se_cancela(self):
        rechazada = self._rechazada("out_refund")
        reemplazo = self._reemplazo_confirmado(rechazada)

        reemplazo.state_tributacion = "aceptado"

        self.assertEqual(rechazada.state, "cancel")

    def _aplicar(self, nota_credito, factura):
        (nota_credito.line_ids + factura.line_ids).filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        ).reconcile()

    def test_nc_rechazada_aplicada_pasa_su_aplicacion_al_reemplazo(self):
        factura = self._documento()
        rechazada = self._rechazada("out_refund")
        self._aplicar(rechazada, factura)
        self.assertEqual(factura.amount_residual, 0.0)
        reemplazo = self._reemplazo_confirmado(rechazada)
        self.assertEqual(reemplazo.amount_residual, 1000.0)

        reemplazo.state_tributacion = "aceptado"

        self.assertEqual(rechazada.state, "cancel")
        # La factura sigue saldada, ahora con la nota de crédito vigente.
        self.assertEqual(factura.amount_residual, 0.0)
        self.assertEqual(reemplazo.amount_residual, 0.0)
        aplicada_con = factura.line_ids.matched_credit_ids.credit_move_id.move_id
        self.assertEqual(aplicada_con, reemplazo)
        self.assertFalse(self._actividades(rechazada))

    def test_nc_rechazada_aplicada_y_reemplazo_ya_usado_queda_y_deja_actividad(self):
        factura = self._documento()
        otra_factura = self._documento()
        rechazada = self._rechazada("out_refund")
        self._aplicar(rechazada, factura)
        reemplazo = self._reemplazo_confirmado(rechazada)
        # El reemplazo ya se gastó en otra factura: no alcanza para heredar.
        self._aplicar(reemplazo, otra_factura)

        reemplazo.state_tributacion = "aceptado"

        self.assertEqual(rechazada.state, "posted")
        self.assertEqual(factura.amount_residual, 0.0)
        self.assertEqual(
            factura.line_ids.matched_credit_ids.credit_move_id.move_id, rechazada
        )
        self.assertEqual(len(self._actividades(rechazada)), 1)

    def test_sin_el_check_de_la_compania_no_cancela(self):
        self.company.sng_cancelar_rechazada_reemplazada = False
        rechazada = self._rechazada()
        reemplazo = self._reemplazo_confirmado(rechazada)

        reemplazo.state_tributacion = "aceptado"

        self.assertEqual(rechazada.state, "posted")

    def test_reemplazo_rechazado_no_cancela(self):
        rechazada = self._rechazada()
        reemplazo = self._reemplazo_confirmado(rechazada)

        reemplazo.state_tributacion = "rechazado"

        self.assertEqual(rechazada.state, "posted")

    def test_rechazada_con_cobro_aplicado_queda_y_deja_actividad(self):
        rechazada = self._rechazada()
        # Cobro aplicado a la rechazada: cancelarla lo dejaría sin aplicar.
        por_cobrar = rechazada.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        cobro = self.env["account.move"].create({
            "move_type": "entry",
            "date": fields.Date.context_today(self.env.user),
            "tipo_documento": "disabled",
            "line_ids": [
                (0, 0, {
                    "name": "Cobro", "partner_id": rechazada.partner_id.id,
                    "account_id": por_cobrar.account_id.id, "credit": por_cobrar.debit,
                }),
                (0, 0, {
                    "name": "Cobro", "account_id": self.income_account.id,
                    "debit": por_cobrar.debit,
                }),
            ],
        })
        cobro.action_post()
        (por_cobrar + cobro.line_ids.filtered(
            lambda line: line.account_id == por_cobrar.account_id
        )).reconcile()
        self.assertNotEqual(rechazada.payment_state, "not_paid")
        reemplazo = self._reemplazo_confirmado(rechazada)

        reemplazo.state_tributacion = "aceptado"

        self.assertEqual(rechazada.state, "posted")
        self.assertNotEqual(rechazada.payment_state, "not_paid")
        actividad = self._actividades(rechazada)
        self.assertEqual(len(actividad), 1)
        self.assertIn(reemplazo.name, actividad.note)

    def test_vincular_un_reemplazo_ya_valido_cancela_la_rechazada(self):
        rechazada = self._rechazada()
        reemplazo = self._documento()

        self.env["rejected.invoice.replacement.wizard"].create({
            "rejected_invoice_id": rechazada.id,
            "replacement_invoice_id": reemplazo.id,
        }).action_link_replacement()

        self.assertEqual(rechazada.state, "cancel")
        self.assertEqual(reemplazo.replaces_invoice_id, rechazada)

    def test_reemplazo_en_borrador_no_cancela(self):
        rechazada = self._rechazada()

        rechazada.action_create_replacement_invoice()

        self.assertEqual(rechazada.state, "posted")
