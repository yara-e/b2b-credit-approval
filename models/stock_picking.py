from odoo import fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    credit_override_done = fields.Boolean(
        string="Delivery Credit Override",
        copy=False,
        readonly=True,
    )
    credit_override_note = fields.Char(
        string="Override Note",
        copy=False,
        readonly=True,
    )

    def _get_partner_for_credit_check(self):
        self.ensure_one()
        partner = self.partner_id or (self.sale_id.partner_id if self.sale_id else False)
        if not partner:
            return False
        return partner.commercial_partner_id or partner

    def button_validate(self):
        for picking in self:
            if picking.picking_type_code != "outgoing":
                continue

            partner = picking._get_partner_for_credit_check()
            if not partner or picking.credit_override_done:
                continue

            reasons = []
            if partner.credit_hold:
                reasons.append("Customer is currently on manual Credit Hold.")
            if partner.total_overdue_amount > 0:
                reasons.append(
                    f"Customer has overdue invoices ({partner.total_overdue_amount:.2f})."
                )
            if partner.credit_limit > 0 and partner.total_credit_exposure > partner.credit_limit:
                reasons.append(
                    f"Credit exposure ({partner.total_credit_exposure:.2f}) exceeds credit limit ({partner.credit_limit:.2f})."
                )

            if reasons:
                detail = "\n".join(f"- {r}" for r in reasons)
                raise UserError(
                    f"Delivery blocked due to customer credit status:\n{detail}\n\n"
                    "Ask a Finance Credit Override Manager to clear the hold or record an audited override."
                )

        return super().button_validate()

    def action_finance_delivery_override(self):
        self.ensure_one()
        if not self.env.user.has_group("b2b_credit_approval.group_finance_override_manager"):
            raise UserError("Only a Finance Credit Override Manager can override a delivery hold.")

        self.write({
            "credit_override_done": True,
            "credit_override_note": f"Overridden by {self.env.user.name} on {fields.Datetime.now()}",
        })
        self.message_post(
            body=f"<strong>Warehouse credit hold overridden</strong> by {self.env.user.name}."
        )
        return True
