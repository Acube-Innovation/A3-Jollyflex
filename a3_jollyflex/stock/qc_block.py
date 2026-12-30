"""Goods waiting for QC must not be picked or despatched (store notes 3 Dec, point 14).

Finished goods and received material sit in the Restricted Store until a Quality Inspection releases them
(see buying/stores.py). A Pick List, Delivery Note or Packing Slip line that draws from the Restricted Store is refused, which is what
stops a barcode scan of un-released stock from reaching the packing list.
"""

import frappe
from frappe import _
from frappe.utils import flt

from a3_jollyflex.buying.stores import RESTRICTED


SCAN_DOCTYPES = ("Pick List", "Delivery Note", "Packing Slip")


def restricted_warehouses(company):
	return set(frappe.get_all("Warehouse", filters={"warehouse_name": RESTRICTED, "company": company}, pluck="name"))


def validate(doc, method=None):
	if doc.get("is_return"):
		return
	company = doc.company if doc.get("company") else frappe.db.get_value("Delivery Note", doc.delivery_note, "company")
	restricted = restricted_warehouses(company)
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


@frappe.whitelist()
def scan_check(search_value: str, doctype: str, company: str | None = None):
	"""Refuse a barcode scan of stock that is still waiting for QC, before the line is added.

	public/js/qc_scan.js calls this ahead of ERPNext's own scan, on the three forms above only: a Stock
	Entry or Purchase Receipt must still be able to scan Restricted Store stock to receive or release it.
	Blocked when the scanned batch, serial no or item has stock in the Restricted Store and none elsewhere.
	"""
	if doctype not in SCAN_DOCTYPES:
		return
	from erpnext.stock.doctype.batch.batch import get_batch_qty
	from erpnext.stock.utils import scan_barcode

	data = scan_barcode(search_value, {"company": company}) or {}
	item_code = data.get("item_code")
	if not item_code:
		return
	restricted = restricted_warehouses(company or frappe.defaults.get_user_default("Company"))
	if data.get("serial_no"):
		qty_by_warehouse = {frappe.db.get_value("Serial No", data["serial_no"], "warehouse"): 1}
	elif data.get("batch_no"):
		qty_by_warehouse = {r.get("warehouse"): flt(r.get("qty")) for r in get_batch_qty(batch_no=data["batch_no"])}
	else:
		qty_by_warehouse = dict(frappe.get_all("Bin", filters={"item_code": item_code, "actual_qty": [">", 0]}, fields=["warehouse", "actual_qty"], as_list=True))
	waiting = sum(q for w, q in qty_by_warehouse.items() if w in restricted)
	released = sum(q for w, q in qty_by_warehouse.items() if w not in restricted)
	if waiting > 0 and released <= 0:
		frappe.throw(
			_("{0} is waiting for QC approval in the Restricted Store. Scan it again after the Quality Inspection releases it to the Unrestricted Store.").format(
				frappe.bold(data.get("batch_no") or data.get("serial_no") or item_code)
			),
			title=_("QC Approval Pending"),
		)
