"""Make the Jollyflex Tax Invoice the default Sales Invoice print format (the earlier patch ran before it existed)."""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


def execute():
	frappe.reload_doc("a3_jollyflex", "print_format", "jollyflex_tax_invoice")
	make_property_setter(
		"Sales Invoice", None, "default_print_format", "Jollyflex Tax Invoice", "Data", for_doctype=True,
		validate_fields_for_doctype=False,
	)
