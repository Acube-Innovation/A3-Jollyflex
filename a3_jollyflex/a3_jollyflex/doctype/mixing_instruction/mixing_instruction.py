# Copyright (c) 2026, Acube Innovations and contributors
# For license information, please see license.txt

"""What the job worker mixes, and which raw material it already holds versus what Jollyflex sends.

Submit = Issued. One issued instruction per Job Work Order and compound: issuing a new one (or an
amendment) supersedes the previous.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class MixingInstruction(Document):
	def validate(self):
		order = frappe.get_doc("Subcontracting Order", self.subcontracting_order)
		if order.docstatus == 2:
			frappe.throw(_("Job Work Order {0} is cancelled.").format(order.name))
		line = next((row for row in order.items if row.item_code == self.item_code), None)
		if not line:
			frappe.throw(_("{0} is not a finished item on Job Work Order {1}.").format(self.item_code, order.name))
		if not flt(self.qty):
			self.qty = line.qty
		if not self.items:
			self.fill_from_order(order)
		for row in self.items:
			row.required_qty = flt(row.qty_per_unit) * flt(self.qty)
			if flt(row.supplier_held_qty) < 0:
				frappe.throw(_("Row {0}: the held qty cannot be negative.").format(row.idx))
			row.qty_to_send = max(row.required_qty - flt(row.supplier_held_qty), 0)
		self.status = "Draft"

	def fill_from_order(self, order):
		for supplied in order.supplied_items:
			if supplied.main_item_code == self.item_code:
				self.append(
					"items",
					{"item_code": supplied.rm_item_code, "qty_per_unit": flt(supplied.required_qty) / flt(self.qty)},
				)

	def on_submit(self):
		previous = frappe.get_all(
			"Mixing Instruction",
			filters={
				"subcontracting_order": self.subcontracting_order,
				"item_code": self.item_code,
				"status": "Issued",
				"name": ["!=", self.name],
			},
			pluck="name",
		)
		for name in previous:
			frappe.db.set_value("Mixing Instruction", name, "status", "Superseded")
		self.db_set("status", "Issued")

	def on_cancel(self):
		self.db_set("status", "Cancelled")
