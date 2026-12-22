from odoo import api, fields, models
from odoo.exceptions import UserError


DISCOUNT_APPROVAL_THRESHOLD = 15.0


class SaleOrder(models.Model):
    _inherit = "sale.order"

    approval_state = fields.Selection(
        selection=[
            ("none", "No Approval Needed"),
            ("waiting_sales", "Waiting Sales Approval"),
            ("waiting_finance", "Waiting Finance Approval"),
            ("waiting_both", "Waiting Sales & Finance Approval"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
        ],
        string="Approval Status",
        default="none",
        copy=False,
        tracking=True,
    )
    sales_approved = fields.Boolean(string="Sales Approved", copy=False, tracking=True)
    finance_approved = fields.Boolean(string="Finance Approved", copy=False, tracking=True)
    hold_reason = fields.Text(string="Approval / Hold Reason", copy=False, readonly=True)

    def _evaluate_credit_and_discount_rules(self):
        """Return (needs_sales, needs_finance, reasons) for this order."""
        self.ensure_one()
        reasons = []
        partner = self.partner_id.commercial_partner_id or self.partner_id

        max_discount = max(self.order_line.mapped("discount") or [0.0])
        needs_sales = max_discount > DISCOUNT_APPROVAL_THRESHOLD and not self.sales_approved
        if needs_sales:
            reasons.append(
                f"Line discount ({max_discount:.1f}%) exceeds {DISCOUNT_APPROVAL_THRESHOLD:.0f}%."
            )

        needs_finance = False
        if not self.finance_approved:
            if partner.credit_hold:
                needs_finance = True
                reasons.append("Customer is on manual Credit Hold.")
            if partner.total_overdue_amount > 0:
                needs_finance = True
                reasons.append(
                    f"Customer has overdue invoices ({partner.total_overdue_amount:.2f})."
                )
            if partner.credit_limit > 0:
                projected_exposure = partner.total_credit_exposure + self.amount_total
                if projected_exposure > partner.credit_limit:
                    needs_finance = True
                    reasons.append(
                        f"Projected exposure ({projected_exposure:.2f}) exceeds credit limit ({partner.credit_limit:.2f})."
                    )

        return needs_sales, needs_finance, reasons

    def action_confirm(self):
        blocked_orders = self.env["sale.order"]

        for order in self:
            if order.approval_state == "rejected":
                raise UserError(
                    "This order was rejected during approval review. Revise it before confirming."
                )

            needs_sales, needs_finance, reasons = order._evaluate_credit_and_discount_rules()
            if needs_sales or needs_finance:
                if needs_sales and needs_finance:
                    order.approval_state = "waiting_both"
                elif needs_sales:
                    order.approval_state = "waiting_sales"
                else:
                    order.approval_state = "waiting_finance"

                summary = "\n".join(f"- {r}" for r in reasons)
                order.hold_reason = summary
                order.message_post(
                    body=f"<strong>Order confirmation blocked for approval:</strong><br/>{summary.replace(chr(10), '<br/>')}"
                )
                blocked_orders |= order

        remaining = self - blocked_orders
        if remaining:
            return super(SaleOrder, remaining).action_confirm()
        return True

    @api.onchange("order_line", "partner_id")
    def _onchange_reset_approval_if_rejected(self):
        for order in self:
            if order.approval_state == "rejected":
                order.approval_state = "none"
                order.sales_approved = False
                order.finance_approved = False
                order.hold_reason = False
