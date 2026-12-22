{
    "name": "B2B Credit Control & Delivery Hold",
    "version": "19.0.1.0.0",
    "category": "Sales/Sales",
    "summary": "Credit limits, discount approvals, and warehouse delivery holds for B2B orders.",
    "depends": [
        "sale_management",
        "stock",
        "account",
        "mail",
    ],
    "data": [
        "security/credit_approval_groups.xml",
        "security/ir.model.access.csv",
        "views/approval_reason_wizard_views.xml",
        "views/res_partner_views.xml",
        "views/sale_order_views.xml",
        "views/stock_picking_views.xml",
    ],
    "license": "LGPL-3",
    "installable": True,
    "application": False,
}
