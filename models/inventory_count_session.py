# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import UserError


class InventoryCountSession(models.Model):
    _name = "inventory.count.session"
    _description = "Inventory Count Session"
    _order = "create_date desc"
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(
        string="Session Name",
        required=True,
        default=lambda self: (fields.Date.context_today(self)).strftime("Count-%Y%m%d"),
    )
    state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("in_progress", "In-Progress"),
            ("review", "Review"),
            ("approval", "Approval"),
            ("done", "Done"),
            ("rejected", "Rejected"),
        ],
        default="draft",
    )

    date_start = fields.Datetime(
        string="Start Time",
        default=fields.Datetime.now,
    )
    date_end = fields.Datetime(
        string="End Time",
    )
    line_count = fields.Integer(
        string="Lines",
        compute="_compute_totals",
    )
    qty_counted_total = fields.Float(
        string="Total Counted Qty",
        compute="_compute_totals",
    )
    qty_delta_total = fields.Float(
        string="Total Delta",
        compute="_compute_totals",
    )
    note = fields.Text(
        string="Notes",
    )

    user_id = fields.Many2one(
        comodel_name="res.users",
        string="Owner",
        help="الي عمل الحركة",
        default=lambda self: self.env.user,
    )
    warehouse_id = fields.Many2one(
        comodel_name="stock.warehouse",
        string="Warehouse",
    )
    location_id = fields.Many2one(
        comodel_name="stock.location",
        string="Location",
        domain="[('warehouse_id', '=', warehouse_id), ('usage', 'in', ['internal'])]",
    )
    line_ids = fields.One2many(
        comodel_name="inventory.count.line",
        inverse_name ="session_id",
        string="Count Lines",
    )

    attendee_ids = fields.Many2many("res.users", string="Attendees")

    load_type = fields.Selection([
        ('available', 'Available Quantities Only'),
        ('include_zero', 'Include Zero Quantities')
    ], string="Load Type", default='available')

    count_effective_date = fields.Date(
        string="Count Effective Date",
        default=fields.Date.context_today,
    )

    review_date = fields.Datetime(string="Review Date")
    approval_date = fields.Datetime(string="Approval Date")
    rejection_date = fields.Datetime(string="Rejection Date")

    accepted_percentage = fields.Float(
        string="Accepted % per Category",
        compute="_compute_accepted_percentage",
    )

    # ======== Difference Summaries ========
    positive_qty = fields.Float(string="Positive Count Qty", compute="_compute_difference_totals", store=True)
    negative_qty = fields.Float(string="Negative Count Qty", compute="_compute_difference_totals", store=True)

    positive_value = fields.Float(string="Positive Value", compute="_compute_difference_totals", store=True)
    negative_value = fields.Float(string="Negative Value", compute="_compute_difference_totals", store=True)
    net_value = fields.Float(string="Net Value", compute="_compute_difference_totals", store=True)

    positive_review_value = fields.Float(string="Review Positive Value", compute="_compute_difference_totals", store=True)
    negative_review_value = fields.Float(string="Review Negative Value", compute="_compute_difference_totals", store=True)
    net_review_value = fields.Float(string="Review Net Value", compute="_compute_difference_totals", store=True)



    # ---- End My Changes in Fields ----
    # *==================================================*
    # ---- My Changes in Methods ----
    @api.depends("line_ids.qty_difference", "line_ids.product_id", "line_ids.review_qty_counted")
    def _compute_difference_totals(self):
        for session in self:
            pos_qty = neg_qty = 0
            pos_val = neg_val = 0
            pos_rev_val = neg_rev_val = 0

            for line in session.line_ids:
                price = line.product_id.standard_price or 0
                diff = line.qty_difference

                if diff > 0:
                    pos_qty += diff
                elif diff < 0:
                    neg_qty += diff  # negative number

                value = diff * price
                if value > 0:
                    pos_val += value
                elif value < 0:
                    neg_val += value

                if line.review_qty_counted:
                    review_diff = line.review_qty_counted - line.qty_system
                    review_value = review_diff * price

                    if review_value > 0:
                        pos_rev_val += review_value
                    elif review_value < 0:
                        neg_rev_val += review_value

            session.positive_qty = pos_qty
            session.negative_qty = neg_qty
            session.positive_value = pos_val
            session.negative_value = neg_val
            session.net_value = pos_val + neg_val

            session.positive_review_value = pos_rev_val
            session.negative_review_value = neg_rev_val
            session.net_review_value = pos_rev_val + neg_rev_val

    def action_load_products(self):
        for session in self:
            if not session.location_id:
                raise UserError("Please select a Location first.")

            include_zero = session.load_type == "include_zero"

            all_products = self.env["product.product"].search([])

            Quant = self.env["stock.quant"].sudo()

            for product in all_products:

                existing_line = session.line_ids.filtered(lambda l: l.product_id.id == product.id)

                if existing_line:
                    continue

                quant = Quant.search([
                    ("product_id", "=", product.id),
                    ("location_id", "child_of", session.location_id.id),
                ], limit=1)

                qty = quant.quantity if quant else 0.0

                if session.load_type == "available" and qty <= 0:
                    continue

                self.env["inventory.count.line"].create({
                    "session_id": session.id,
                    "product_id": product.id,
                    "location_id": session.location_id.id,
                    "qty_system": qty,
                })

        return True


    def action_submit_count(self):
        for session in self:
            if session.state != "in_progress":
                raise UserError("You can only submit count when state is In-Progress.")
            session.write({"state": "review", "review_date": fields.Datetime.now()})
        return True
    
    def action_validate(self):
        for session in self:
            session.write({
                "state": "approval",
                "approval_date": fields.Datetime.now(),
            })
        return True

    # ---- End My Changes in Methods ----



    # @api.depends("line_ids.qty_counted", "line_ids.qty_delta")
    @api.depends("line_ids.qty_counted", "line_ids.qty_difference")
    def _compute_totals(self):
        for rec in self:
            lines = rec.line_ids
            rec.line_count = len(lines)
            rec.qty_counted_total = sum(lines.mapped("qty_counted"))
            rec.qty_delta_total = sum(lines.mapped("qty_difference"))

    # def action_in_review(self):
    def action_review(self):
        for line in self.line_ids:
            line.review_qty_counted = line.qty_counted
        # self.write({"state": "in_review", "date_end": fields.Datetime.now()})
        self.write({"state": "review", "review_date": fields.Datetime.now()})
        return True
    
    def action_approved(self):
        """Apply counted quantities aa inventory adjustments, then approve."""
        for session in self:
            if not session.line_ids:
                raise UserError(_("No lines to apply in session %s") % (session.name,))
            
            quants_to_apply = self.env["stock.quant"]

            for line in session.line_ids:

                # ✨✨ الشرط الذي يحدد المنتجات المخزنية ✨✨
                # فقط المنتجات نوع Goods يمكن عمل جرد لها
                if line.product_id.type not in ["Goods", "goods"]:
                    # تجاهل Service و Combo
                    continue
                    # أو لو تريد منع الموافقة:
                    # raise UserError(_("Product %s is not a Goods product and cannot be inventoried.") % line.product_id.display_name)

                # Basic validations
                if not line.product_id or not line.location_id:
                    raise UserError(_("Line %s is missing product or location.") % (line.display_name,))

                # Get/create the quant at the exact location/lot/package
                quant = session._get_or_create_quant(
                    product=line.product_id,
                    location=line.location_id,
                    lot=line.lot_id,
                    package=line.package_id,
                )

                # Qty to set is the counted qty in the product's base UoM
                qty_to_set = line.qty_counted  
                quant.sudo().write({
                    "inventory_quantity": qty_to_set,
                    "inventory_date": fields.Datetime.now(),
                })
                quants_to_apply |= quant

            if quants_to_apply:
                # Apply all adjustments in one call (creates the corrective moves)
                quants_to_apply.sudo().action_apply_inventory()

        # Finally mark the sessions approved and timestamp
        self.write({"state": "approval", "approval_date": fields.Datetime.now()})
        self._notify_finance_manager()
        return True
    
    def _notify_finance_manager(self):
        finance_manager_group = self.env.ref("account.group_account_manager", raise_if_not_found=False)
        if not finance_manager_group:
            return

        finance_users = finance_manager_group.users
        if not finance_users:
            return

        for session in self:
            session.message_post(
                body=(
                    f"Inventory Count <b>{session.name}</b> is waiting for finance review.<br/>"
                    "Options available: <b>Approve</b>, <b>Recount</b>, <b>Reject</b>."
                ),
                partner_ids=finance_users.partner_id.ids,
                message_type="notification",
                subtype_xmlid="mail.mt_comment",
            )

    def action_finance_approve(self):
        self.write({"state": "done"})
        self.message_post(body="Finance Manager approved the count.")
        return True

    def action_finance_recount(self):
        self.write({"state": "in_progress"})
        self.message_post(body="Finance Manager requested recount.")
        return True

    def action_finance_reject(self):
        self.write({"state": "rejected"})
        self.message_post(body="Finance Manager rejected the count.")
        return True
    
    @api.depends("line_ids.accepted", "line_ids.product_id.categ_id")
    def _compute_accepted_percentage(self):
        for rec in self:
            lines = rec.line_ids
            if not lines:
                rec.accepted_percentage = 0
                return
            accepted = lines.filtered(lambda l: l.accepted)
            rec.accepted_percentage = (len(accepted) / len(lines)) * 100


    def action_start(self):
        for session in self:
            session.write({
                "state": "in_progress",
                "date_start": fields.Datetime.now()
            })
        return True

    def action_rejected(self):
        self.write({"state": "rejected", "rejection_date": fields.Datetime.now()})
        return True
    
    def action_refuse_recount(self):
        for session in self:
            session.write({
                "state": "in_progress",
            })
        return True

    def _get_or_create_quant(self, product, location, lot=None, package=None):
        Quant = self.env["stock.quant"].with_context(inventory_mode=True)
        domain = [
            ("product_id", "=", product.id),
            ("location_id", "=", location.id),
        ]
        if lot:
            domain.append(("lot_id", "=", lot.id))
        if package:
            domain.append(("package_id", "=", package.id))

        quant = Quant.search(domain, limit=1)
        if not quant:
            quant = Quant.create({
                "product_id": product.id,
                "location_id": location.id,
                "lot_id": lot.id if lot else False,
                "package_id": package.id if package else False,
                "company_id": location.company_id.id or self.env.company.id,
                # quantity defaults to 0;
            })
        return quant
