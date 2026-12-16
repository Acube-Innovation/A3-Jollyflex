"""Restricted (quarantine) and Unrestricted stores.

Goods are received into the Restricted Store. An accepted Quality Inspection releases its receipt line
to the Unrestricted Store with a Material Transfer, which the user reviews and submits.
"""

import frappe
from frappe import _
from frappe.utils import flt

RESTRICTED = "Restricted Store"
UNRESTRICTED = "Unrestricted Store"
RECEIPT_TYPES = ("Purchase Receipt", "Subcontracting Receipt")


def setup_stores():
	for company in frappe.get_all("Company", pluck="name"):
		get_warehouse(company, RESTRICTED)
		get_warehouse(company, UNRESTRICTED)


def get_warehouse(company: str, warehouse_name: str) -> str:
	name = frappe.db.get_value("Warehouse", {"company": company, "warehouse_name": warehouse_name, "is_group": 0})
	if name:
		return name
	root = frappe.db.get_value(
		"Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["is", "not set"]}, "name"
	)
	return (
		frappe.get_doc(
			{"doctype": "Warehouse", "warehouse_name": warehouse_name, "company": company, "parent_warehouse": root}
		)
		.insert(ignore_permissions=True)
		.name
	)


@frappe.whitelist(methods=["POST"])
def release_to_store(quality_inspection: str) -> str:
	"""Draft a Material Transfer of the inspected receipt line, Restricted to Unrestricted."""
	frappe.has_permission("Stock Entry", "create", throw=True)
	qi = frappe.get_doc("Quality Inspection", quality_inspection)
	qi.check_permission("read")
	if qi.docstatus != 1 or qi.status != "Accepted":
		frappe.throw(_("Only a submitted, accepted Quality Inspection releases stock."))
	if qi.reference_type not in RECEIPT_TYPES:
		frappe.throw(_("Release works for Purchase Receipts and Subcontracting Receipts only."))
	if existing := frappe.db.get_value("Stock Entry", {"jf_quality_inspection": qi.name, "docstatus": ["<", 2]}):
		frappe.throw(_("This inspection is already released by {0}.").format(frappe.utils.get_link_to_form("Stock Entry", existing)))

	receipt = frappe.get_doc(qi.reference_type, qi.reference_name)
	if receipt.docstatus != 1:
		frappe.throw(_("Submit {0} first.").format(receipt.name))
	row = next((r for r in receipt.items if r.name == qi.child_row_reference), None) or next(
		(r for r in receipt.items if r.item_code == qi.item_code), None
	)
	if not row:
		frappe.throw(_("Item {0} is not on {1}.").format(qi.item_code, receipt.name))

	restricted = get_warehouse(receipt.company, RESTRICTED)
	if row.warehouse != restricted:
		frappe.throw(_("Row {0} of {1} was received into {2}, not the Restricted Store.").format(row.idx, receipt.name, row.warehouse))

	# shortcut: one batch per line (the inspected one, else the line's own); split lines with several batches by hand
	batch_no = qi.batch_no or row.get("batch_no")
	entry = frappe.new_doc("Stock Entry")
	entry.stock_entry_type = "Material Transfer"
	entry.purpose = "Material Transfer"
	entry.company = receipt.company
	entry.jf_quality_inspection = qi.name
	entry.remarks = _("Released after Quality Inspection {0} of {1}").format(qi.name, receipt.name)
	entry.append(
		"items",
		{
			"item_code": row.item_code,
			"qty": flt(row.get("stock_qty")) or flt(row.qty) * flt(row.conversion_factor or 1),
			"uom": row.stock_uom,
			"conversion_factor": 1,
			"s_warehouse": restricted,
			"t_warehouse": get_warehouse(receipt.company, UNRESTRICTED),
			"use_serial_batch_fields": 1 if batch_no else 0,
			"batch_no": batch_no,
		},
	)
	entry.insert()
	return entry.name
