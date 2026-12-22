from odoo import fields, models
from odoo.exceptions import AccessError, UserError


class ApprovalReasonWizard(models.TransientModel):
    _name = "approval.reason.wizard"
    _description = "Order Approval / Rejection Wizard"

    sale_order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Sales Order",
        required=True,
        readonly=True,
    )
    approval_role = fields.Selection(
        selection=[
            ("sales", "Sales Discount Override"),
            ("finance", "Finance Credit Override"),
        ],
        string="Approval Role",
        required=True,
        readonly=True,
    )
    action_type = fields.Selection(
        selection=[
            ("approve", "Approve"),
            ("reject", "Reject"),
        ],
        string="Decision",
        required=True,
        default="approve",
    )
    reason = fields.Text(string="Reason / Notes", required=True)

    def _check_user_permission(self):
        self.ensure_one()
        user = self.env.user
        if self.approval_role == "sales" and not user.has_group(
            "b2b_credit_approval.group_sales_override_manager"
        ):
            raise AccessError(
                "Only a Sales Discount Override Manager can approve or reject discount holds."
            )
        if self.approval_role == "finance" and not user.has_group(
            "b2b_credit_approval.group_finance_override_manager"
        ):
            raise AccessError(
                "Only a Finance Credit Override Manager can approve or reject credit holds."
            )

    def action_submit(self):
        self.ensure_one()
        self._check_user_permission()

        order = self.sale_order_id
        if order.state != "draft":
            raise UserError("Only draft quotations/orders can be approved or rejected.")

        user_name = self.env.user.name
        role_label = "Sales" if self.approval_role == "sales" else "Finance"

        if self.action_type == "reject":
            order.write({
                "approval_state": "rejected",
                "hold_reason": f"Rejected by {role_label} ({user_name}): {self.reason}",
            })
            order.message_post(
                body=(
                    f"<strong>{role_label} approval REJECTED</strong> by {user_name}.<br/>"
                    f"Reason: {self.reason}"
                )
            )
            return {"type": "ir.actions.act_window_close"}

        # Approve path
        updates = {}
        if self.approval_role == "sales":
            updates["sales_approved"] = True
        else:
            updates["finance_approved"] = True
        order.write(updates)

        order.message_post(
            body=(
                f"<strong>{role_label} approval GRANTED</strong> by {user_name}.<br/>"
                f"Reason: {self.reason}"
            )
        )

        needs_sales, needs_finance, reasons = order._evaluate_credit_and_discount_rules()
        if not needs_sales and not needs_finance:
            order.write({
                "approval_state": "approved",
                "hold_reason": False,
            })
            order.action_confirm()
        elif needs_sales and needs_finance:
            order.approval_state = "waiting_both"
            order.hold_reason = "\n".join(f"- {r}" for r in reasons)
        elif needs_sales:
            order.approval_state = "waiting_sales"
            order.hold_reason = "\n".join(f"- {r}" for r in reasons)
        else:
            order.approval_state = "waiting_finance"
            order.hold_reason = "\n".join(f"- {r}" for r in reasons)

        return {"type": "ir.actions.act_window_close"}
