"""Goods waiting for QC must not be picked or despatched (store notes 3 Dec, point 14).

Finished goods and received material sit in the Restricted Store until a Quality Inspection releases them
(see buying/stores.py). A Pick List, Delivery Note or Packing Slip line that draws from the Restricted Store is refused, which is what
stops a barcode scan of un-released stock from reaching the packing list.
"""

import frappe
from frappe import _

from a3_jollyflex.buying.stores import RESTRICTED


def validate(doc, method=None):
	if doc.get("is_return"):
		return
	company = doc.company if doc.get("company") else frappe.db.get_value("Delivery Note", doc.delivery_note, "company")
	restricted = {w.name for w in frappe.get_all("Warehouse", filters={"warehouse_name": RESTRICTED, "company": company}, fields=["name"])}
	rows = doc.get("locations") if doc.doctype == "Pick List" else doc.get("items")
	for row in rows or []:
		warehouse = row.get("warehouse")
		if doc.doctype == "Packing Slip":  # a slip line carries no warehouse of its own, it follows its Delivery Note line
			warehouse = frappe.db.get_value("Delivery Note Item", row.dn_detail, "warehouse") if row.get("dn_detail") else None
		if warehouse in restricted:
			frappe.throw(
				_("Row {0}: {1} is in {2}, waiting for QC approval. It can be picked, packed or delivered only after the Quality Inspection releases it to the Unrestricted Store.").format(
					row.idx, frappe.bold(row.item_code), frappe.bold(warehouse)
				),
				title=_("QC Approval Pending"),
			)
