"""Fill Price Source on existing Quotations from their Opportunity type."""

import frappe

from a3_jollyflex.crm.quotation import get_price_source
from a3_jollyflex.setup.custom_fields import create_custom_fields


def execute():
	create_custom_fields()
	for name, opportunity in frappe.get_all(
		"Quotation", filters={"price_source": ["is", "not set"]}, fields=["name", "opportunity"], as_list=True
	):
		frappe.db.set_value("Quotation", name, "price_source", get_price_source(opportunity), update_modified=False)
