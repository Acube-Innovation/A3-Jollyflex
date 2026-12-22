"""Price source for Quotation: NPD work is priced from an estimate, regular products from a price list."""

import frappe

from a3_jollyflex.crm.opportunity import NPD_TYPE


def autoname(doc, method=None):
	"""Quotation number JF/26-27/001: Indian financial year (April start), series restarts each year."""
	from frappe.model.naming import getseries
	from frappe.utils import getdate

	d = getdate(doc.get("transaction_date"))
	y = d.year if d.month >= 4 else d.year - 1
	prefix = f"JF/{y % 100:02d}-{(y + 1) % 100:02d}/"
	doc.name = prefix + getseries(prefix, 3)


def validate(doc, method=None):
	if not doc.get("price_source"):
		doc.price_source = get_price_source(doc.get("opportunity"))


def get_price_source(opportunity: str | None) -> str:
	if opportunity and frappe.db.get_value("Opportunity", opportunity, "opportunity_type") == NPD_TYPE:
		return "Estimate"
	return "Price List"
