from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    credit_currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Credit Currency",
        compute="_compute_credit_currency_id",
        store=True,
        readonly=True,
    )
    credit_limit = fields.Monetary(
        string="Credit Limit",
        currency_field="credit_currency_id",
        help="Maximum allowed B2B credit exposure for this customer (0 means no custom limit).",
    )
    credit_hold = fields.Boolean(
        string="Credit Hold",
        help="Manually freeze order confirmation and warehouse deliveries for this partner.",
    )
    total_overdue_amount = fields.Monetary(
        string="Overdue Invoices",
        compute="_compute_credit_exposure",
        currency_field="credit_currency_id",
    )
    total_credit_exposure = fields.Monetary(
        string="Credit Exposure",
        compute="_compute_credit_exposure",
        currency_field="credit_currency_id",
    )

    @api.depends(
        "commercial_partner_id",
        "commercial_partner_id.company_id",
        "commercial_partner_id.company_id.currency_id",
        "company_id",
        "company_id.currency_id",
    )
    def _compute_credit_currency_id(self):
        default_currency = self.env.company.currency_id
        for partner in self:
            company = partner.commercial_partner_id.company_id or partner.company_id
            partner.credit_currency_id = (
                company.currency_id if company and company.currency_id else default_currency
            )

    @api.depends("commercial_partner_id", "company_id")
    def _compute_credit_exposure(self):
        today = fields.Date.context_today(self)
        Move = self.env["account.move"]
        Order = self.env["sale.order"]

        for partner in self:
            commercial = partner.commercial_partner_id or partner

            overdue_invoices = Move.search([
                ("commercial_partner_id", "=", commercial.id),
                ("move_type", "=", "out_invoice"),
                ("state", "=", "posted"),
                ("payment_state", "in", ("not_paid", "partial")),
                ("invoice_date_due", "!=", False),
                ("invoice_date_due", "<", today),
            ])
            overdue_total = sum(overdue_invoices.mapped("amount_residual"))

            open_orders = Order.search([
                ("partner_id.commercial_partner_id", "=", commercial.id),
                ("state", "in", ("sale", "done")),
                ("invoice_status", "!=", "invoiced"),
            ])
            uninvoiced_total = sum(
                max(
                    order.amount_total
                    - sum(
                        inv.amount_total
                        for inv in order.invoice_ids.filtered(lambda m: m.state != "cancel")
                    ),
                    0.0,
                )
                for order in open_orders
            )

            partner.total_overdue_amount = overdue_total
            partner.total_credit_exposure = overdue_total + uninvoiced_total
