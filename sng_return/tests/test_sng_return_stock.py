from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase


class TestSngReturnStock(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.env.user.write({
            "groups_id": [(4, cls.env.ref("sng_return.group_sng_return_supervisor").id)]
        })
        cls.company.payment_method_default_id = cls.env.ref(
            "cr_electronic_invoice.PaymentMethods_1"
        )
        cls.income_account = cls.env["account.account"].create({
            "name": "Ingresos de prueba",
            "code": "TSTINC",
            "account_type": "income",
            "company_ids": [(6, 0, cls.company.ids)],
        })
        cls.receivable_account = cls.env["account.account"].create({
            "name": "Cuentas por cobrar de prueba",
            "code": "TSTREC",
            "account_type": "asset_receivable",
            "reconcile": True,
            "company_ids": [(6, 0, cls.company.ids)],
        })
        cls.env["account.journal"].create({
            "name": "Ventas de prueba",
            "code": "TSAL",
            "type": "sale",
            "company_id": cls.company.id,
            "default_account_id": cls.income_account.id,
        })
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)],
            limit=1,
        )
        cls.partner = cls.env["res.partner"].create({
            "name": "Cliente devolución",
            "customer_rank": 1,
            "property_account_receivable_id": cls.receivable_account.id,
        })
        cls.product = cls.env["product.product"].create({
            "name": "Producto retornable",
            "is_storable": True,
            "list_price": 100.0,
            "invoice_policy": "order",
            "property_account_income_id": cls.income_account.id,
        })
        # cr_electronic_invoice exige codigo CABYS para publicar facturas. Con el
        # modulo "cabys" instalado el campo cabys_code es related readonly de
        # cabys_product_id, por lo que se asigna desde el catalogo.
        template = cls.product.product_tmpl_id
        if "cabys_product_id" in template._fields:
            template.cabys_product_id = cls.env["cabys.producto"].search([], limit=1)
        if not cls.product.cabys_code and not template._fields["cabys_code"].related:
            template.cabys_code = "8399000000000"
        cls.reason = cls.env["sng.return.reason"].create({
            "name": "Producto no requerido",
        })
        cls.other_company = cls.env["res.company"].create({
            "name": "Otra compañía para devoluciones",
        })
        cls.other_company_product = cls.env["product.product"].sudo().with_company(
            cls.other_company
        ).create({
            "name": "Producto de otra compañía",
            "company_id": cls.other_company.id,
            "is_storable": True,
        })
        # Otros modulos custom pueden bloquear la confirmacion de la venta si
        # no hay stock disponible, por lo que se carga inventario inicial.
        cls.env["stock.quant"].with_context(inventory_mode=True).create({
            "product_id": cls.product.id,
            "location_id": cls.warehouse.lot_stock_id.id,
            "inventory_quantity": 10.0,
        }).action_apply_inventory()
        cls.sale_order = cls.env["sale.order"].create({
            "partner_id": cls.partner.id,
            "warehouse_id": cls.warehouse.id,
            "order_line": [(0, 0, {
                "product_id": cls.product.id,
                "product_uom_qty": 2.0,
                "price_unit": 100.0,
            })],
        })
        cls.sale_order.action_confirm()
        cls.invoice = cls.sale_order._create_invoices()

    def _create_return(self):
        return self.env["sng.return"].create({
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "reason_id": self.reason.id,
            "line_ids": [(0, 0, {
                "product_id": self.product.id,
                "quantity": 1.0,
                "invoice_id": self.invoice.id,
            })],
        })

    def test_confirmation_creates_pending_receipt(self):
        customer_return = self._create_return()

        action = customer_return.action_confirm()

        self.assertEqual(customer_return.state, "draft")
        self.assertEqual(action["res_model"], "sng.return.confirm.wizard")

        wizard = self.env[action["res_model"]].browse(action["res_id"])
        wizard.warehouse_id = self.warehouse
        wizard.action_confirm()

        self.assertEqual(customer_return.state, "confirmed")
        self.assertEqual(customer_return.warehouse_id, self.warehouse)
        self.assertTrue(customer_return.picking_id)
        self.assertEqual(customer_return.picking_id.sng_return_id, customer_return)
        self.assertEqual(
            customer_return.picking_id.location_id,
            self.partner.property_stock_customer,
        )
        self.assertEqual(
            customer_return.picking_id.location_dest_id,
            customer_return.location_dest_id,
        )
        self.assertEqual(customer_return.picking_id.move_ids.product_id, self.product)
        self.assertEqual(customer_return.picking_id.move_ids.product_uom_qty, 1.0)
        self.assertEqual(customer_return.receipt_state, "pending")
        self.assertFalse(customer_return.receipt_complete)

    def test_cross_company_product_is_rejected_on_nested_create(self):
        with self.assertRaisesRegex(ValidationError, "pertenece a"), self.env.cr.savepoint():
            self.env["sng.return"].create({
                "name": "TEST/CROSS-COMPANY",
                "partner_id": self.partner.id,
                "company_id": self.company.id,
                "reason_id": self.reason.id,
                "line_ids": [(0, 0, {
                    "product_id": self.other_company_product.id,
                    "quantity": 1.0,
                })],
            })

    def test_cross_company_product_is_rejected_on_line_write(self):
        customer_return = self._create_return()

        with self.assertRaisesRegex(ValidationError, "pertenece a"), self.env.cr.savepoint():
            customer_return.line_ids.write({
                "product_id": self.other_company_product.id,
            })

    def test_company_change_is_rejected_when_lines_are_incompatible(self):
        customer_return = self._create_return()

        with self.assertRaisesRegex(ValidationError, "pertenece a"):
            customer_return.write({"company_id": self.other_company.id})

        self.assertEqual(customer_return.company_id, self.company)

    def test_credit_note_requires_completed_receipt(self):
        customer_return = self._create_return()
        customer_return._confirm_with_warehouse(self.warehouse)

        with self.assertRaisesRegex(UserError, "recibir completamente"):
            customer_return.action_generate_credit_note()

        picking = customer_return.picking_id
        picking.move_ids.quantity = picking.move_ids.product_uom_qty
        picking.button_validate()
        customer_return.invalidate_recordset(["receipt_complete", "receipt_state"])

        self.assertEqual(customer_return.receipt_state, "done")
        self.assertTrue(customer_return.receipt_complete)

        action = customer_return.action_generate_credit_note()
        credit_note = self.env["account.move"].browse(action["res_id"])

        self.assertEqual(credit_note.sng_return_id, customer_return)
        self.assertEqual(credit_note.sng_return_warehouse_id, self.warehouse)
        self.assertEqual(
            credit_note.sng_return_location_id,
            customer_return.location_dest_id,
        )
        self.assertEqual(credit_note.sng_return_picking_id, picking)
        if "return_location_id" in credit_note._fields:
            self.assertEqual(
                credit_note.return_location_id,
                customer_return.location_dest_id,
            )
        if "stock_return_picking_id" in credit_note._fields:
            self.assertEqual(credit_note.stock_return_picking_id, picking)

        with self.assertRaisesRegex(UserError, "nota de crédito activa"):
            customer_return.line_ids.invoice_id = False

    def test_invoice_can_be_selected_after_confirmation(self):
        customer_return = self._create_return()
        customer_return.line_ids.invoice_id = False
        customer_return._confirm_with_warehouse(self.warehouse)

        self.assertEqual(customer_return.state, "confirmed")

        customer_return.line_ids.invoice_id = self.invoice

        self.assertEqual(customer_return.line_ids.invoice_id, self.invoice)
        with self.assertRaisesRegex(UserError, "solo puede modificar la factura"):
            customer_return.line_ids.quantity = 2.0

    def test_only_manager_can_select_invoice(self):
        customer_return = self._create_return()
        customer_return.line_ids.invoice_id = False
        supervisor = self.env["res.users"].create({
            "name": "Supervisor sin gerencia",
            "login": "supervisor-no-manager",
            "company_id": self.company.id,
            "company_ids": [(6, 0, self.company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("sng_return.group_sng_return_supervisor").id,
            ])],
        })
        manager = self.env["res.users"].create({
            "name": "Gerente de devoluciones",
            "login": "return-manager",
            "company_id": self.company.id,
            "company_ids": [(6, 0, self.company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("sng_return.group_sng_return_manager").id,
            ])],
        })

        with self.assertRaises(AccessError):
            customer_return.line_ids.with_user(supervisor).invoice_id = self.invoice

        customer_return.line_ids.with_user(manager).invoice_id = self.invoice
        self.assertEqual(customer_return.line_ids.invoice_id, self.invoice)

    def test_not_loaded_invoice_constraints(self):
        clave = (
            "506" + "150125" + "310123456789"
            + "001" + "00001" + "01" + "0000000123" + "1" + "12345678"
        )
        customer_return = self._create_return()
        with self.assertRaisesRegex(ValidationError, "50 dígitos"), self.env.cr.savepoint():
            customer_return.line_ids.write({
                "invoice_id": False,
                "not_loaded_invoice": "12345",
            })
        with self.assertRaisesRegex(ValidationError, "a la vez"), self.env.cr.savepoint():
            customer_return.line_ids.not_loaded_invoice = clave

    def test_credit_note_with_not_loaded_invoice(self):
        # Clave de 50 digitos: pais(3) fecha ddmmaa(6) cedula(12) sucursal(3)
        # terminal(5) tipo doc(2) consecutivo(10) situacion(1) seguridad(8).
        clave = (
            "506" + "150125" + "310123456789"
            + "001" + "00001" + "01" + "0000000123" + "1" + "12345678"
        )
        product_legacy = self.env["product.product"].create({
            "name": "Producto sistema anterior",
            "is_storable": True,
            "list_price": 50.0,
            "property_account_income_id": self.income_account.id,
        })
        customer_return = self.env["sng.return"].create({
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "reason_id": self.reason.id,
            "line_ids": [
                (0, 0, {
                    "product_id": self.product.id,
                    "quantity": 1.0,
                    "invoice_id": self.invoice.id,
                }),
                # Sin historial de venta en Odoo: la clave no cargada permite
                # confirmar sin validar disponible.
                (0, 0, {
                    "product_id": product_legacy.id,
                    "quantity": 3.0,
                    "not_loaded_invoice": clave,
                    "not_loaded_invoice_date": "2025-01-15",
                }),
            ],
        })
        customer_return._confirm_with_warehouse(self.warehouse)

        picking = customer_return.picking_id
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
        picking.button_validate()
        customer_return.invalidate_recordset(["receipt_complete", "receipt_state"])

        action = customer_return.action_generate_credit_note()
        moves = self.env["account.move"].search(action["domain"])

        self.assertEqual(len(moves), 2)
        legacy_move = moves.filtered(lambda move: move.not_loaded_invoice)
        self.assertEqual(legacy_move.not_loaded_invoice, clave)
        self.assertEqual(str(legacy_move.not_loaded_invoice_date), "2025-01-15")
        self.assertFalse(legacy_move.reversed_entry_id)
        self.assertFalse(legacy_move.invoice_id)
        self.assertEqual(legacy_move.reference_code_id.code, "06")
        self.assertEqual(legacy_move.reference_document_id.code, "01")
        self.assertEqual(legacy_move.invoice_line_ids.quantity, 3.0)
        self.assertEqual(legacy_move.invoice_line_ids.price_unit, 50.0)
        other_move = moves - legacy_move
        self.assertEqual(other_move.reversed_entry_id, self.invoice)

    def _producto_sistema_anterior(self):
        return self.env["product.product"].create({
            "name": "Producto de venta vieja",
            "is_storable": True,
            "list_price": 50.0,
            "property_account_income_id": self.income_account.id,
        })

    def test_venta_sistema_anterior_se_recibe_y_la_clave_va_despues(self):
        # Bodega recibe la mercaderia sin la clave; el Gerente la escribe
        # despues y genera la nota de credito.
        clave = (
            "506" + "150125" + "310123456789"
            + "001" + "00001" + "01" + "0000000123" + "1" + "12345678"
        )
        bodega = self.env["res.users"].create({
            "name": "Bodega devoluciones",
            "login": "bodega_devoluciones_prueba",
            "company_id": self.company.id,
            "company_ids": [(6, 0, self.company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref("stock.group_stock_user").id,
                self.env.ref("sng_return.group_sng_return_supervisor").id,
            ])],
        })
        product_legacy = self._producto_sistema_anterior()
        customer_return = self.env["sng.return"].with_user(bodega).create({
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "reason_id": self.reason.id,
            "line_ids": [(0, 0, {
                "product_id": product_legacy.id,
                "quantity": 2.0,
                "legacy_sale": True,
            })],
        })
        customer_return.action_confirm()
        customer_return._confirm_with_warehouse(self.warehouse)
        self.assertEqual(customer_return.state, "confirmed")
        # Lo que sigue lo hace el Gerente de Devoluciones.
        customer_return = customer_return.with_env(self.env)

        picking = customer_return.picking_id
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
        picking.button_validate()
        customer_return.invalidate_recordset(["receipt_complete", "receipt_state"])

        with self.assertRaises(UserError):
            customer_return.action_generate_credit_note()
        with self.assertRaises(AccessError):
            customer_return.line_ids.with_user(bodega).write({"not_loaded_invoice": clave})

        customer_return.line_ids.write({
            "not_loaded_invoice": clave,
            "not_loaded_invoice_date": "2025-01-15",
        })
        action = customer_return.action_generate_credit_note()
        credit_note = self.env["account.move"].browse(action["res_id"])

        self.assertEqual(credit_note.not_loaded_invoice, clave)
        self.assertEqual(str(credit_note.not_loaded_invoice_date), "2025-01-15")
        self.assertEqual(credit_note.reference_code_id.code, "06")
        self.assertEqual(credit_note.invoice_line_ids.quantity, 2.0)

    def test_sin_marca_y_sin_ventas_no_se_confirma(self):
        customer_return = self.env["sng.return"].create({
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "reason_id": self.reason.id,
            "line_ids": [(0, 0, {
                "product_id": self._producto_sistema_anterior().id,
                "quantity": 1.0,
            })],
        })

        with self.assertRaisesRegex(ValidationError, "sistema anterior"):
            customer_return.action_confirm()

    def test_marca_sistema_anterior_excluye_factura_de_odoo(self):
        customer_return = self._create_return()

        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            customer_return.line_ids.legacy_sale = True

        customer_return.line_ids.write({"invoice_id": False, "legacy_sale": True})
        customer_return.line_ids.invoice_id = self.invoice
        self.assertFalse(customer_return.line_ids.legacy_sale)

    def test_available_quantity_with_and_without_invoice(self):
        customer_return = self._create_return()
        line = customer_return.line_ids

        # Con factura seleccionada: disponible segun esa factura.
        self.assertEqual(line.invoiced_sale_qty, 2.0)
        self.assertEqual(line.available_return_qty, 2.0)

        line.invoice_id = False
        line.invalidate_recordset([
            "invoiced_sale_qty",
            "previous_return_qty",
            "credit_note_qty",
            "available_return_qty",
            "invoiced_sale_order_count",
        ])

        # Sin factura: se conserva el calculo global por ordenes facturadas.
        self.assertEqual(line.invoiced_sale_qty, 2.0)
        self.assertEqual(line.available_return_qty, 2.0)
        self.assertEqual(line.invoiced_sale_order_count, 1)

    def test_available_quantity_ignores_salesperson_record_rule(self):
        self.invoice.action_post()
        customer_return = self._create_return()
        limited_user = self.env["res.users"].create({
            "name": "Supervisor de devoluciones limitado",
            "login": "limited-return-supervisor",
            "company_id": self.company.id,
            "company_ids": [(6, 0, self.company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("sales_team.group_sale_salesman").id,
                self.env.ref("sng_return.group_sng_return_supervisor").id,
            ])],
        })

        self.assertFalse(
            self.env["sale.order"].with_user(limited_user).search_count([
                ("id", "=", self.sale_order.id),
            ]),
        )

        return_line = customer_return.line_ids.with_user(limited_user)
        return_line.invalidate_recordset([
            "invoiced_sale_qty",
            "previous_return_qty",
            "credit_note_qty",
            "available_return_qty",
            "invoiced_sale_order_count",
        ])

        self.assertEqual(return_line.invoiced_sale_qty, 2.0)
        self.assertEqual(return_line.available_return_qty, 2.0)
