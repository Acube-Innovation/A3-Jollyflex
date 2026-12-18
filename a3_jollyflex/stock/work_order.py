"""Work Order: plan mixing in mill batches."""

import frappe
from frappe.utils import flt


def before_validate(doc, method=None):
	"""No. of Batches drives Qty: one batch is the BOM quantity (e.g. 71.3 kg of compound)."""
	if flt(doc.get("jf_no_of_batches")) and doc.bom_no:
		doc.qty = flt(doc.jf_no_of_batches) * flt(frappe.db.get_value("BOM", doc.bom_no, "quantity"))
