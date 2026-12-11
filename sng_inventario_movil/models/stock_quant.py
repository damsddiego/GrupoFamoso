# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError

from .sng_inventario_sesion import ESTADOS_ABIERTOS, INTERNO


class StockQuant(models.Model):
    _inherit = "stock.quant"

    def _apply_inventory(self):
        if self.env.context.get("sng_inventario_sistema") is not INTERNO:
            self._check_inventario_movil_abierto()
        return super()._apply_inventory()

    def _check_inventario_movil_abierto(self):
        """La sesión aplica la diferencia contra la existencia que había al
        contar. Un ajuste por fuera (solicitud aprobada o ajuste directo)
        sobre algo ya contado se sumaría a esa diferencia."""
        claves = {(q.product_id.id, q.location_id.id) for q in self}
        dominio = [("product_id", "in", self.product_id.ids),
                   ("location_id", "in", self.location_id.ids)]
        # En conteo todavía no hay líneas: vale lo leído. Después, las líneas
        # con diferencia o pendientes de reconteo.
        lecturas = self.env["sng.inventario.lectura"].sudo().search(
            dominio + [("sesion_id.state", "=", "conteo")])
        lineas = self.env["sng.inventario.linea"].sudo().search(
            dominio + [("sesion_id.state", "in", ESTADOS_ABIERTOS),
                       "|", ("con_diferencia", "=", True), ("requiere_reconteo", "=", True)])
        choques = sorted({
            _("%(p)s en %(u)s: sesión %(s)s", p=r.product_id.display_name,
              u=r.location_id.display_name, s=r.sesion_id.name)
            for r in list(lecturas) + list(lineas)
            if (r.product_id.id, r.location_id.id) in claves})
        if choques:
            raise UserError(_(
                "Estos productos ya se contaron en un inventario móvil que sigue abierto; "
                "un ajuste por fuera se sumaría a la diferencia del conteo. Espere a que "
                "la sesión se aplique o se cancele:\n%s", "\n".join(choques)))

    def _get_inventory_move_values(self, qty, location_id, location_dest_id,
                                   package_id=False, package_dest_id=False):
        values = super()._get_inventory_move_values(
            qty, location_id, location_dest_id,
            package_id=package_id, package_dest_id=package_dest_id)
        sesion_id = self.env.context.get("sng_inventario_sesion_id")
        if sesion_id:
            values["sng_inventario_sesion_id"] = sesion_id
        return values
