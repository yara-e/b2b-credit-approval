from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase


class TestCreditApproval(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_model = cls.env["res.partner"]
        cls.order_model = cls.env["sale.order"]
        cls.product_model = cls.env["product.product"]
        cls.wizard_model = cls.env["approval.reason.wizard"]

        cls.sales_group = cls.env.ref("b2b_credit_approval.group_sales_override_manager")
        cls.finance_group = cls.env.ref("b2b_credit_approval.group_finance_override_manager")

        cls.sales_user = cls.env["res.users"].create({
            "name": "Sales Manager Test",
            "login": "sales_mgr_test",
            "email": "sales_mgr_test@example.com",
            "group_ids": [(6, 0, [cls.sales_group.id])],
        })
        cls.finance_user = cls.env["res.users"].create({
            "name": "Finance Manager Test",
            "login": "finance_mgr_test",
            "email": "finance_mgr_test@example.com",
            "group_ids": [(6, 0, [cls.finance_group.id])],
        })
        cls.basic_user = cls.env["res.users"].create({
            "name": "Basic User Test",
            "login": "basic_user_test",
            "email": "basic_user_test@example.com",
        })

        cls.product = cls.product_model.create({
            "name": "B2B Laptop Test",
            "type": "consu",
            "list_price": 1000.0,
        })

        cls.partner = cls.partner_model.create({
            "name": "ABC Wholesale Corp",
            "credit_limit": 5000.0,
        })

    def _create_order(self, partner=None, price=1000.0, discount=0.0, qty=1.0):
        partner = partner or self.partner
        return self.order_model.create({
            "partner_id": partner.id,
            "order_line": [(0, 0, {
                "product_id": self.product.id,
                "name": self.product.name,
                "product_uom_qty": qty,
                "price_unit": price,
                "discount": discount,
            })],
        })

    def test_01_normal_order_confirms_without_hold(self):
        order = self._create_order(price=1000.0, discount=10.0, qty=2.0)
        order.action_confirm()

        self.assertEqual(order.state, "sale")
        self.assertEqual(order.approval_state, "none")

    def test_02_high_discount_blocks_and_sales_wizard_approves(self):
        order = self._create_order(price=1000.0, discount=20.0, qty=1.0)
        order.action_confirm()

        self.assertEqual(order.state, "draft")
        self.assertEqual(order.approval_state, "waiting_sales")
        self.assertIn("exceeds 15%", order.hold_reason or "")

        # Non-authorized user cannot approve
        wizard_basic = self.wizard_model.with_user(self.basic_user).create({
            "sale_order_id": order.id,
            "approval_role": "sales",
            "action_type": "approve",
            "reason": "Trying to bypass",
        })
        with self.assertRaises(AccessError):
            wizard_basic.action_submit()

        # Authorized Sales Manager approves and order confirms
        wizard_sales = self.wizard_model.with_user(self.sales_user).create({
            "sale_order_id": order.id,
            "approval_role": "sales",
            "action_type": "approve",
            "reason": "Annual contract discount",
        })
        wizard_sales.action_submit()

        self.assertTrue(order.sales_approved)
        self.assertEqual(order.approval_state, "approved")
        self.assertEqual(order.state, "sale")
        self.assertTrue(any("Annual contract discount" in msg.body for msg in order.message_ids))

    def test_03_credit_limit_blocks_and_both_approvals_required(self):
        order = self._create_order(price=1000.0, discount=25.0, qty=6.0)  # 6000 > 5000 limit & >15% disc
        order.action_confirm()

        self.assertEqual(order.state, "draft")
        self.assertEqual(order.approval_state, "waiting_both")

        # Sales approves first -> still waiting on Finance, NOT confirmed yet
        self.wizard_model.with_user(self.sales_user).create({
            "sale_order_id": order.id,
            "approval_role": "sales",
            "action_type": "approve",
            "reason": "Sales OK",
        }).action_submit()
        self.assertEqual(order.state, "draft")
        self.assertEqual(order.approval_state, "waiting_finance")

        # Finance approves second -> now confirms
        self.wizard_model.with_user(self.finance_user).create({
            "sale_order_id": order.id,
            "approval_role": "finance",
            "action_type": "approve",
            "reason": "Temporary credit increase",
        }).action_submit()
        self.assertEqual(order.approval_state, "approved")
        self.assertEqual(order.state, "sale")

    def test_04_reject_wizard_marks_order_rejected(self):
        order = self._create_order(price=1000.0, discount=30.0, qty=1.0)
        order.action_confirm()
        self.assertEqual(order.approval_state, "waiting_sales")

        self.wizard_model.with_user(self.sales_user).create({
            "sale_order_id": order.id,
            "approval_role": "sales",
            "action_type": "reject",
            "reason": "Discount too high",
        }).action_submit()

        self.assertEqual(order.approval_state, "rejected")
        self.assertEqual(order.state, "draft")
        with self.assertRaises(UserError):
            order.action_confirm()

    def test_05_delivery_blocked_by_credit_hold_and_cleared_by_finance_override(self):
        order = self._create_order(price=1000.0, discount=0.0, qty=1.0)
        order.action_confirm()
        self.assertEqual(order.state, "sale")

        picking = order.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")
        self.assertTrue(picking, "Expected an outgoing delivery picking.")

        # Put customer on manual credit hold after confirmation
        self.partner.write({"credit_hold": True})

        with self.assertRaises(UserError):
            picking.button_validate()

        # Finance override unblocks validation
        picking.with_user(self.finance_user).action_finance_delivery_override()
        self.assertTrue(picking.credit_override_done)
        self.assertTrue(picking.credit_override_note)

    def test_06_overdue_invoice_triggers_delivery_block(self):
        order = self._create_order(price=1000.0, discount=0.0, qty=1.0)
        order.action_confirm()
        picking = order.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")

        # Create a posted, past-due customer invoice
        income_account = self.env["account.account"].search(
            [("account_type", "=", "income")], limit=1
        )
        if income_account:
            yesterday = fields.Date.today() - timedelta(days=1)
            invoice = self.env["account.move"].create({
                "move_type": "out_invoice",
                "partner_id": self.partner.id,
                "invoice_date": yesterday - timedelta(days=30),
                "invoice_date_due": yesterday,
                "invoice_line_ids": [(0, 0, {
                    "name": "Past Due Service",
                    "quantity": 1.0,
                    "price_unit": 500.0,
                    "account_id": income_account.id,
                })],
            })
            invoice.action_post()

            self.partner.invalidate_recordset(["total_overdue_amount", "total_credit_exposure"])
            with self.assertRaises(UserError):
                picking.button_validate()
