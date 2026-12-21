"""Material at the workstation: opening, used, closing (store notes 3 Dec, point 13).

Compounds and fabric are transferred to the workstation in whole quantities. The Job Card keeps one row per material:
  opening   what was transferred for the work order (filled automatically)
  used      booked by the operators while the job runs
  closing   the leftover counted at the end; once counted, consumed = opening - closing
  at the workstation = opening - used until the closing is counted, then the counted leftover, and 0 after it is returned
"Return Remaining Material" drafts the Material Transfer that takes the counted leftover back to the store.
The Workstation Material Balance report lists what is still at each workstation, flagging cards whose closing is not done.
"""

import frappe
from frappe import _
from frappe.utils import flt


def before_validate(doc, method=None):
	if doc.docstatus == 0 and doc.work_order and not doc.get("jf_material_counts"):
		prefill(doc)
	calculate(doc)


def on_update_after_submit(doc, method=None):
	calculate(doc)
	for row in doc.get("jf_material_counts") or []:
		row.db_update()


def prefill(doc):
	for item in frappe.get_all(
		"Work Order Item",
		filters={"parent": doc.work_order, "transferred_qty": [">", 0]},
		fields=["item_code", "operation", "transferred_qty"],
		order_by="idx",
	):
		if not item.operation or item.operation == doc.operation:
			doc.append("jf_material_counts", {"item_code": item.item_code, "opening_qty": item.transferred_qty})


def calculate(doc):
	precision = 3
	for row in doc.get("jf_material_counts") or []:
		opening, used, closing = flt(row.opening_qty), flt(row.used_qty), flt(row.closing_qty)
		if closing > opening or used > opening:
			frappe.throw(_("Row {0}: {1} cannot be used or left over more than the opening quantity {2}.").format(row.idx, row.item_code, opening))
		returned = bool(row.return_entry) and frappe.db.get_value("Stock Entry", row.return_entry, "docstatus") == 1
		row.consumed_qty = flt(opening - closing if row.closing_counted else used, precision)
		row.at_workstation = 0 if returned else flt(closing if row.closing_counted else opening - used, precision)


@frappe.whitelist(methods=["POST"])
def return_remaining(job_card: str) -> str:
	"""Draft a Material Transfer of the counted leftover back to the store; the user reviews and submits it."""
	frappe.has_permission("Stock Entry", "create", throw=True)
	card = frappe.get_doc("Job Card", job_card)
	rows = [r for r in card.jf_material_counts if r.closing_counted and flt(r.closing_qty) > 0 and not r.return_entry]
	if not rows:
		frappe.throw(_("Nothing to return: count the closing quantity first, or it has already been returned."))
	company = frappe.db.get_value("Work Order", card.work_order, "company")
	wip = frappe.db.get_value("Work Order", card.work_order, "wip_warehouse") or frappe.db.get_value("Company", company, "default_wip_warehouse")
	if not wip:
		frappe.throw(_("Set a Work In Progress warehouse on the work order or the company."))
	source = {r.item_code: r.source_warehouse for r in frappe.get_all("Work Order Item", {"parent": card.work_order}, ["item_code", "source_warehouse"])}
	se = frappe.new_doc("Stock Entry")
	se.update({"stock_entry_type": "Material Transfer", "purpose": "Material Transfer", "company": company, "from_warehouse": wip,
		"remarks": f"Leftover returned from {card.workstation} after {card.name}"})
	for r in rows:
		se.append("items", {"item_code": r.item_code, "qty": r.closing_qty, "s_warehouse": wip, "t_warehouse": source.get(r.item_code) or wip})
	se.insert()
	for r in rows:
		frappe.db.set_value("Job Card Material Count", r.name, "return_entry", se.name, update_modified=False)
	return se.name
