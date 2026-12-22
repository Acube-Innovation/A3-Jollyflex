"""Link existing NPD projects to their Opportunity and make the Jollyflex print formats the default."""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from a3_jollyflex.setup.custom_fields import create_custom_fields

DEFAULT_PRINT_FORMATS = {
	"Quotation": "Jollyflex Quotation",
	"Sales Order": "Jollyflex Sales Order",
	"Delivery Note": "Jollyflex Delivery Note",
	"Sales Invoice": "Jollyflex Tax Invoice",
}


def execute():
	create_custom_fields()

	for name, project_name in frappe.get_all(
		"Project", filters={"opportunity": ["is", "not set"]}, fields=["name", "project_name"], as_list=True
	):
		opportunity = (project_name or "").split(" - ", 1)[0]
		if frappe.db.exists("Opportunity", opportunity):
			frappe.db.set_value("Project", name, "opportunity", opportunity, update_modified=False)

	for doctype, print_format in DEFAULT_PRINT_FORMATS.items():
		if frappe.db.exists("Print Format", print_format):
			make_property_setter(
				doctype, None, "default_print_format", print_format, "Data", for_doctype=True,
				validate_fields_for_doctype=False,
			)

	if frappe.db.exists("Print Format", "Jollyflex Sales Order"):
		frappe.db.set_single_value("Selling Settings", "default_proforma_print_format", "Jollyflex Sales Order")
