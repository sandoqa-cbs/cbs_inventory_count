# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import UserError

class InventoryCountLine(models.Model):
    _name = "inventory.count.line"
    _description = "Inventory Count Line"
    _order = "id desc"

    state = fields.Selection(
        related="session_id.state",
        store=True,
    )
    barcode_scanned = fields.Char(
        string="Barcode (Scanned)",
    )
    qty_counted = fields.Float(
        string="Qty Counted",
        required=True,
        default=1.0,
        digits="Product Unit of Measure",
    )
    qty_system = fields.Float(
        string="Qty in System",
        help="Optional snapshot at counting time",
    )
    qty_difference = fields.Float(
        string="Qty Difference",
        compute="_compute_qty_difference",
        store=True,
    )
    scanned_at = fields.Datetime(
        string="Scanned At",
        default=fields.Datetime.now,
    )
    note = fields.Char()

    session_id = fields.Many2one(
        comodel_name="inventory.count.session",
        string="Session",
        required=True,
        ondelete="cascade",
    )
    product_id = fields.Many2one(
        comodel_name="product.product",
        string="Product",
        required=True,
        index=True,
    )
    lot_id = fields.Many2one(
        comodel_name="stock.lot",
        string="Lot/Serial",
        domain="[('product_id','=',product_id)]",
    )
    package_id = fields.Many2one(
        comodel_name="stock.quant.package",
        string="Package",
    )
    location_id = fields.Many2one(
        comodel_name="stock.location",
        string="Location",
        domain=[('usage', 'in', ('internal', 'transit'))],
        default=lambda self: self.env.context.get("default_location_id")
    )
    uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="UoM",
        related="product_id.uom_id",
        store=True,
        readonly=True,
    )
    scanned_by = fields.Many2one(
        comodel_name="res.users",
        string="Scanned By",
        default=lambda self: self.env.user,
    )
    # -------------------------
    
    review_qty_counted = fields.Float(
        string="Review Counted Qty",
        readonly=True,
    )
    accepted = fields.Boolean(string="Accepted", compute="_compute_accepted", store=True)
    value_before = fields.Float(
        string="Value Before Count",
        compute="_compute_value_before",
        store=True,
    )
    net_difference_value = fields.Float(
        string="Net Diff Value",
        compute="_compute_net_diff_value",
        store=True
    )

    variant_percentage = fields.Float(
        string="Variant %",
        compute="_compute_variant_percentage",
        store=True
    )

    # -------------------------

    # -------------------------
    # qty_delta = fields.Float(
    # string="Delta",
    # compute="_compute_qty_difference",
    # store=True,
    # )
    # -------------------------
    

    @api.depends('net_difference_value', 'qty_system', 'product_id')
    def _compute_variant_percentage(self):
        for rec in self:
            cost = rec.product_id.standard_price or 0.0
            system_value = rec.qty_system * cost
            if system_value != 0:
                rec.variant_percentage = rec.net_difference_value / system_value
            else:
                rec.variant_percentage = 0.0
                
    @api.depends('qty_difference', 'product_id')
    def _compute_net_diff_value(self):
        for rec in self:
            cost = rec.product_id.standard_price or 0.0
            rec.net_difference_value = rec.qty_difference * cost


    @api.depends("qty_system", "product_id.standard_price")
    def _compute_value_before(self):
        for rec in self:
            rec.value_before = (rec.qty_system or 0.0) * rec.product_id.standard_price


    @api.depends("qty_difference", "qty_system")
    def _compute_accepted(self):
        for line in self:
            if line.qty_system:
                deviation = abs(line.qty_difference) / line.qty_system
                line.accepted = deviation <= 0.05
            else:
                line.accepted = True  # إذا النظام صفر نقبلها


    @api.depends("qty_counted", "qty_system")
    def _compute_qty_difference(self):
        for rec in self:
            rec.qty_difference = (rec.qty_counted or 0.0) - (rec.qty_system or 0.0)

    @api.onchange("product_id")
    def _onchange_product_id(self):
        if self.product_id and self.product_id.uom_id:
            self.uom_id = self.product_id.uom_id

    def name_get(self):
        res = []
        for rec in self:
            code_or_name = rec.product_id.default_code or rec.product_id.display_name
            label = "[%s] %s %s" % (code_or_name, rec.qty_counted, rec.uom_id.name or "")
            if rec.location_id:
                label += " @ %s" % rec.location_id.display_name
            res.append((rec.id, label))
        return res

    # --- helper: snapshot current system qty for this product/location (+optional lot/package) ---
    def _snapshot_system_qty(self, product_id, location_id, lot_id=None, package_id=None, use_available=False):
        Quant = self.env["stock.quant"].sudo()
        domain = [
            ("product_id", "=", product_id),
            ("location_id", "child_of", location_id),
        ]
        if lot_id:
            domain.append(("lot_id", "=", lot_id))
        if package_id:
            domain.append(("package_id", "=", package_id))

        total = 0.0
        for q in Quant.search(domain):
            total += q.available_quantity if use_available else q.quantity
        return total

    @api.model
    def create(self, vals):
        # Set UoM if not provided (in case you didn’t switch to related field option A yet)
        if vals.get("product_id") and not vals.get("uom_id"):
            prod = self.env["product.product"].browse(vals["product_id"])
            if prod.uom_id:
                vals["uom_id"] = prod.uom_id.id

        # Snapshot qty_system once at creation if not provided
        if "qty_system" not in vals:
            pid = vals.get("product_id")
            loc = vals.get("location_id")
            lot = vals.get("lot_id")
            pkg = vals.get("package_id")
            if pid and loc:
                # False -> on-hand; set True if you want available qty instead
                vals["qty_system"] = self._snapshot_system_qty(pid, loc, lot, pkg, use_available=False)
            else:
                vals["qty_system"] = 0.0

        return super().create(vals)
