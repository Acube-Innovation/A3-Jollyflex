"""Price source for Quotation: NPD work is priced from an estimate, regular products from a price list."""

import frappe

from a3_jollyflex.crm.opportunity import NPD_TYPE


def validate(doc, method=None):
	if not doc.get("price_source"):
		doc.price_source = get_price_source(doc.get("opportunity"))


def get_price_source(opportunity: str | None) -> str:
	if opportunity and frappe.db.get_value("Opportunity", opportunity, "opportunity_type") == NPD_TYPE:
		return "Estimate"
	return "Price List"
