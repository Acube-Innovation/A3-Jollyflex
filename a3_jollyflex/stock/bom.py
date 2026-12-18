"""BOM: rubber compounds are mixed, QC-tested and stocked on their own, so a parent BOM consumes them as stock."""

import frappe

COMPOUND_GROUP = "Rubber Compound"


def before_validate(doc, method=None):
	"""Do Not Explode on compound lines; otherwise a multi-level Work Order would use the compound's raw materials."""
	codes = [row.item_code for row in doc.items if row.item_code and not row.do_not_explode]
	if not codes:
		return
	compounds = set(frappe.get_all("Item", {"name": ["in", codes], "item_group": COMPOUND_GROUP}, pluck="name"))
	for row in doc.items:
		if row.item_code in compounds:
			row.do_not_explode = 1
