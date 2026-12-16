# Copyright (c) 2026, Acube Innovations and contributors
# For license information, please see license.txt

"""From an Opportunity, Sales Order or Maintenance Schedule to every buying document it caused, down to
the release into the Unrestricted Store. Read-only; follows the standard link fields."""

import frappe
from frappe import _

STAGES = [  # (stage, doctype) in process order
	("Requirement", "Material Request"),
	("Transfer", "Stock Entry"),
	("RFQ", "Request for Quotation"),
	("Quote", "Supplier Quotation"),
	("Order", "Purchase Order"),
	("Job Work Order", "Subcontracting Order"),
	("Mixing Instruction", "Mixing Instruction"),
	("Dispatch", "Stock Entry"),
	("Receipt", "Purchase Receipt"),
	("Receipt", "Subcontracting Receipt"),
	("Quality Inspection", "Quality Inspection"),
	("Invoice", "Purchase Invoice"),
	("Payment", "Payment Entry"),
	("Store Release", "Stock Entry"),
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.source_type or not filters.source_name:
		return columns(), []
	frappe.has_permission(filters.source_type, "read", filters.source_name, throw=True)
	docs = trace(filters.source_type, filters.source_name)
	return columns(), [row for (stage, doctype), names in zip(STAGES, docs, strict=True) for row in describe(stage, doctype, names)]


def trace(source_type: str, source_name: str) -> list[set]:
	opportunity = source_name if source_type == "Opportunity" else None
	if source_type == "Opportunity":
		mr = get("Material Request", "jf_opportunity", [source_name])
	elif source_type == "Maintenance Schedule":
		mr = get("Material Request", "jf_maintenance_schedule", [source_name])
	else:
		mr = parents("Material Request Item", "sales_order", [source_name])

	transfer = parents("Stock Entry Detail", "material_request", mr)
	rfq = parents("Request for Quotation Item", "material_request", mr)
	sq = parents("Supplier Quotation Item", "material_request", mr) | parents("Supplier Quotation Item", "request_for_quotation", rfq)
	if opportunity:
		rfq |= get("Request for Quotation", "opportunity", [opportunity])
		sq |= get("Supplier Quotation", "opportunity", [opportunity])
	po = parents("Purchase Order Item", "material_request", mr) | parents("Purchase Order Item", "supplier_quotation", sq)
	if source_type == "Sales Order":
		po |= parents("Purchase Order Item", "sales_order", [source_name])
	sco = get("Subcontracting Order", "purchase_order", po) | parents("Subcontracting Order Item", "material_request", mr)
	mix = get("Mixing Instruction", "subcontracting_order", sco)
	dispatch = get("Stock Entry", "subcontracting_order", sco)
	pr = parents("Purchase Receipt Item", "purchase_order", po)
	scr = parents("Subcontracting Receipt Item", "subcontracting_order", sco)
	qi = get("Quality Inspection", "reference_name", pr | scr)
	pi = parents("Purchase Invoice Item", "purchase_order", po) | parents("Purchase Invoice Item", "purchase_receipt", pr)
	pe = parents("Payment Entry Reference", "reference_name", po | pi)
	release = get("Stock Entry", "jf_quality_inspection", qi)
	return [mr, transfer, rfq, sq, po, sco, mix, dispatch, pr, scr, qi, pi, pe, release]


def get(doctype: str, field: str, values) -> set:
	if not values:
		return set()
	return set(frappe.get_all(doctype, filters={field: ["in", list(values)], "docstatus": ["<", 2]}, pluck="name"))


def parents(child_doctype: str, field: str, values) -> set:
	if not values:
		return set()
	# cancelled parents are dropped later, in describe()
	return set(frappe.get_all(child_doctype, filters={field: ["in", list(values)]}, pluck="parent", distinct=True))


def describe(stage: str, doctype: str, names: set) -> list[dict]:
	if not names:
		return []
	meta = frappe.get_meta(doctype)
	date_field = next((f for f in ("posting_date", "transaction_date", "report_date") if meta.has_field(f)), "creation")
	fields = ["name", "docstatus", f"{date_field} as date"] + (["status"] if meta.has_field("status") else [])
	rows = frappe.get_all(doctype, filters={"name": ["in", list(names)], "docstatus": ["<", 2]}, fields=fields, order_by=f"{date_field}, name")
	return [
		{
			"stage": stage,
			"document_type": doctype,
			"document": r.name,
			"date": r.date,
			"status": r.get("status") or ("Draft", "Submitted")[r.docstatus],
		}
		for r in rows
	]


def columns():
	return [
		{"fieldname": "stage", "label": _("Stage"), "fieldtype": "Data", "width": 140},
		{"fieldname": "document_type", "label": _("Document Type"), "fieldtype": "Link", "options": "DocType", "width": 170},
		{"fieldname": "document", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "document_type", "width": 200},
		{"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 110},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 140},
	]
