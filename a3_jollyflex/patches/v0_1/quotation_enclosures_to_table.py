"""Quotation enclosures: free text (one per line) becomes rows of the Enclosure table."""

import frappe

from a3_jollyflex.setup.custom_fields import create_custom_fields


def execute():
	old = {}
	if frappe.db.get_value("Custom Field", "Quotation-enclosures", "fieldtype") == "Small Text":
		if frappe.db.has_column("Quotation", "enclosures"):
			old = dict(frappe.db.sql("select name, enclosures from tabQuotation where ifnull(enclosures, '') != ''"))
		# Frappe refuses a Small Text -> Table change, so replace the field
		frappe.delete_doc("Custom Field", "Quotation-enclosures", ignore_permissions=True)

	create_custom_fields()

	for quotation, text in old.items():
		lines = [line.strip() for line in text.splitlines() if line.strip()]
		for idx, line in enumerate(lines, 1):
			frappe.get_doc(
				{
					"doctype": "Enclosure",
					"parent": quotation,
					"parenttype": "Quotation",
					"parentfield": "enclosures",
					"idx": idx,
					"description": line[:140],
				}
			).db_insert()
