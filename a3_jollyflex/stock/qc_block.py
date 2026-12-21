"""Goods waiting for QC must not be picked or despatched (store notes 3 Dec, point 14).

Finished goods and received material sit in the Restricted Store until a Quality Inspection releases them
(see buying/stores.py). A Pick List or Delivery Note line that draws from the Restricted Store is refused, which is what
stops a barcode scan of un-released stock from reaching the packing list.
"""

import frappe
from frappe import _

from a3_jollyflex.buying.stores import RESTRICTED


def validate(doc, method=None):
	if doc.get("is_return"):
		return
	restricted = {w.name for w in frappe.get_all("Warehouse", filters={"warehouse_name": RESTRICTED, "company": doc.company}, fields=["name"])}
	rows = doc.get("locations") if doc.doctype == "Pick List" else doc.get("items")
	for row in rows or []:
		if row.get("warehouse") in restricted:
			frappe.throw(
				_("Row {0}: {1} is in {2}, waiting for QC approval. It can be picked or delivered only after the Quality Inspection releases it to the Unrestricted Store.").format(
					row.idx, frappe.bold(row.item_code), frappe.bold(row.warehouse)
				),
				title=_("QC Approval Pending"),
			)
