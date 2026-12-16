"""Custom fields owned by Jollyflex. Created on install and on every migrate (idempotent)."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields as _create

CUSTOM_FIELDS = {
	"Project": [
		{
			"fieldname": "opportunity",
			"label": "Opportunity",
			"fieldtype": "Link",
			"options": "Opportunity",
			"insert_after": "sales_order",
			"in_standard_filter": 1,
			"search_index": 1,
			"description": "The NPD enquiry this R&D project develops a sample for.",
		},
	],
	"Issue": [
		{
			"fieldname": "sales_order",
			"label": "Sales Order",
			"fieldtype": "Link",
			"options": "Sales Order",
			"insert_after": "customer",
			"in_standard_filter": 1,
			"search_index": 1,
			"description": "The order this complaint or query is about.",
		},
	],
	"Opportunity": [
		{
			"fieldname": "tender_no",
			"label": "Tender No.",
			"fieldtype": "Data",
			"insert_after": "probability",
			"in_standard_filter": 1,
			"in_global_search": 1,
			"search_index": 1,
			"description": "Only for tender enquiries, e.g. a Navy tender number.",
		},
		{
			"fieldname": "tender_due_date",
			"label": "Tender Due Date",
			"fieldtype": "Date",
			"insert_after": "tender_no",
			"depends_on": "tender_no",
		},
		{
			"fieldname": "enclosures_section",
			"label": "Enclosures",
			"fieldtype": "Section Break",
			"insert_after": "items",  # not after "total": Frappe pushes a section after a tab's last field into the next tab
		},
		{
			"fieldname": "enclosures",
			"label": "Enclosures",
			"fieldtype": "Table",
			"options": "Enclosure",
			"insert_after": "enclosures_section",
			"description": "The customer's RFQ, drawings and specifications.",
		},
	],
	"Lead": [
		{
			"fieldname": "enclosures_section",
			"label": "Enclosures",
			"fieldtype": "Section Break",
			"insert_after": "utm_content",
		},
		{
			"fieldname": "enclosures",
			"label": "Enclosures",
			"fieldtype": "Table",
			"options": "Enclosure",
			"insert_after": "enclosures_section",
			"description": "The customer's RFQ, drawings and specifications.",
		},
	],
	"Quotation": [
		{
			"fieldname": "quotation_type",
			"label": "Quotation Type",
			"fieldtype": "Select",
			"options": "Firm\nBudgetary",
			"default": "Firm",
			"reqd": 1,
			"insert_after": "order_type",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"print_hide": 1,
			"description": "Budgetary: indicative prices for the customer's planning, not for ordering.",
		},
		{
			"fieldname": "price_source",
			"label": "Price Source",
			"fieldtype": "Select",
			"options": "\nEstimate\nPrice List",
			"insert_after": "quotation_type",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"print_hide": 1,
			"description": "Estimate: priced from the R&D sample costing (NPD). Price List: priced from the price list (RPD). "
			"Set from the Opportunity type when left blank.",
		},
		{
			# no own Section Break: Frappe would move a custom section after "terms" past the next tab
			"fieldname": "enclosures",
			"label": "Enclosures",
			"fieldtype": "Table",
			"options": "Enclosure",
			"insert_after": "terms",
			"print_hide": 1,
			"description": "Documents sent with the quotation. Printed as a numbered list.",
		},
	],
	"Item": [
		{
			"fieldname": "jf_master_section",
			"label": "Jollyflex Master Data",
			"fieldtype": "Section Break",
			"insert_after": "description",
			"collapsible": 1,
		},
		{
			"fieldname": "jf_tally_name",
			"label": "Tally Name",
			"fieldtype": "Data",
			"insert_after": "jf_master_section",
			"search_index": 1,
			"print_hide": 1,
			"description": "Stock item name in Tally and the Excel masters. Used to match delivery orders and stock reports.",
		},
		{
			"fieldname": "jf_spec_no",
			"label": "Spec No.",
			"fieldtype": "Data",
			"insert_after": "jf_tally_name",
			"print_hide": 1,
		},
		{
			"fieldname": "jf_master_col",
			"fieldtype": "Column Break",
			"insert_after": "jf_spec_no",
		},
		{
			"fieldname": "jf_job_order_names",
			"label": "Job Order Names",
			"fieldtype": "Small Text",
			"insert_after": "jf_master_col",
			"print_hide": 1,
			"description": "Production names (job orders) made under this item, one per line.",
		},
	],
	"Material Request": [
		{
			"fieldname": "jf_requesting_department",
			"label": "Requesting Department",
			"fieldtype": "Select",
			"options": "\nR&D\nProduction\nMaintenance\nOther",
			"insert_after": "material_request_type",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"mandatory_depends_on": "eval:in_list(['Purchase', 'Material Transfer', 'Subcontracting'], doc.material_request_type)",
			"description": "R&D needs the Opportunity, Maintenance the Maintenance Schedule, Production a Sales Order on every line.",
		},
		{
			"fieldname": "jf_opportunity",
			"label": "Opportunity",
			"fieldtype": "Link",
			"options": "Opportunity",
			"insert_after": "jf_requesting_department",
			"depends_on": "eval:doc.jf_requesting_department == 'R&D'",
			"search_index": 1,
			"in_standard_filter": 1,
			"description": "The NPD enquiry this material is for. Filled from the lines' R&D Project when left blank.",
		},
		{
			"fieldname": "jf_maintenance_schedule",
			"label": "Maintenance Schedule",
			"fieldtype": "Link",
			"options": "Maintenance Schedule",
			"insert_after": "jf_opportunity",
			"depends_on": "eval:doc.jf_requesting_department == 'Maintenance'",
			"search_index": 1,
			"in_standard_filter": 1,
		},
	],
	"Batch": [
		{
			"fieldname": "jf_origin",
			"label": "Origin",
			"fieldtype": "Select",
			"options": "\nImported\nDomestic",
			"insert_after": "supplier",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"description": "Keeps imported and domestic stock apart.",
		},
	],
	"Stock Entry": [
		{
			"fieldname": "jf_quality_inspection",
			"label": "Released by Quality Inspection",
			"fieldtype": "Link",
			"options": "Quality Inspection",
			"insert_after": "stock_entry_type",
			"read_only": 1,
			"search_index": 1,
			"depends_on": "jf_quality_inspection",
		},
	],
}


def create_custom_fields():
	_create(CUSTOM_FIELDS, ignore_validate=True, update=True)
