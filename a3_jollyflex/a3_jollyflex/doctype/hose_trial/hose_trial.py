# Copyright (c) 2026, Acube Innovations and contributors
# For license information, please see license.txt

"""One R&D hose trial run, replacing a row of the Excel trial register (04_INDEX-HOSE-TRIALS).

Numbered per product line and month like the register (TR2611-07). A passed trial records the spec number it
became, which is copied to the Item.
"""

import frappe
from frappe import _
from frappe.model.document import Document

PREFIX = {"Rubber Hose": "TR", "NVC Hose": "TN", "Extruded Rubber Hose": "TE", "Thermoplastic Hose": "TT"}
PASSED = ("Passed", "Approved by customer")


class HoseTrial(Document):
	def before_naming(self):
		self.naming_series = f"{PREFIX[self.product_line]}.YY.MM.-.##"

	def validate(self):
		if self.npd and not self.customer:
			self.customer = frappe.db.get_value("NPD", self.npd, "customer")
		if self.bom and self.item_code and frappe.db.get_value("BOM", self.bom, "item") != self.item_code:
			frappe.throw(_("Trial BOM {0} is not for item {1}.").format(self.bom, self.item_code))
		# imported register rows passed without a spec number; new trials must give one
		if self.outcome in PASSED and not self.spec_no and not frappe.flags.in_import:
			frappe.throw(_("Enter the Spec No. the passed trial became."))

	def on_update(self):
		if self.outcome in PASSED and self.spec_no and self.item_code:
			if frappe.db.get_value("Item", self.item_code, "jf_spec_no") != self.spec_no:
				frappe.db.set_value("Item", self.item_code, "jf_spec_no", self.spec_no)
