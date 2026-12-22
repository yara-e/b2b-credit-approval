# B2B Credit Approval (`b2b_credit_approval`)

Custom Odoo 19 module that adds B2B credit limits, manual credit holds, exposure tracking, and multi-stage approval workflows across partners, sales orders, and deliveries.

## Features

- **Partner Credit Controls (`res.partner`):** Configurable credit limits, manual credit-hold flags, and computed exposure/overdue indicators.
- **Order Approval Gating (`sale.order`):** Tracks approval states (`none`, `waiting_sales`, `waiting_finance`, `waiting_both`, `approved`), hold reasons, and sales/finance approval flags before confirmation.
- **Review Wizards:** Action wizards for Sales Review and Finance Review gated by security groups.
- **Delivery Visibility (`stock.picking`):** Surfaces credit-hold context in the transfer form view under the `Additional Info` / `other_infos` section.

## Architecture

```text
b2b_credit_approval/
├── __manifest__.py          # Module metadata, dependencies, and XML load order
├── models/                  # Extensions for res.partner, sale.order, and stock.picking
├── wizard/                  # Sales and finance approval wizard models and views
├── views/                   # Inherited form views (partner, sale order, picking)
└── security/                # Access rules (ir.model.access.csv) and approval groups
