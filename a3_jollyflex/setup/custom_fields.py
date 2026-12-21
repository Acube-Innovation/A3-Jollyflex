"""Custom fields owned by Jollyflex. Created on install and on every migrate (idempotent)."""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields as _create

# STAMPED: the hose selection criteria (Size, Temperature, Application, Material/Media, Pressure, Ends, Delivery).
# (fieldname, label, fieldtype); section breaks carry the letter. Placed after `insert_after` in this order.
STAMPED = [
	("jf_stamped_size", "S - Size", "Section Break"),
	("jf_inner_diameter", "Inner Diameter (mm)", "Float"),
	("jf_outer_diameter", "Outer Diameter (mm)", "Float"),
	("jf_size_col", None, "Column Break"),
	("jf_length", "Length (m)", "Float"),
	("jf_assembled_dimensions", "Overall Assembled Dimensions", "Data"),
	("jf_stamped_temperature", "T - Temperature", "Section Break"),
	("jf_media_temp_min", "Media Temperature Min (°C)", "Float"),
	("jf_media_temp_max", "Media Temperature Max (°C)", "Float"),
	("jf_temp_col", None, "Column Break"),
	("jf_ambient_exposure", "Ambient / Sunlight Exposure", "Small Text"),
	("jf_stamped_application", "A - Application", "Section Break"),
	("jf_application", "Operating Environment", "Small Text"),
	("jf_application_col", None, "Column Break"),
	("jf_resistance", "Resistance Needs (oil, abrasion, UV)", "Small Text"),
	("jf_stamped_material", "M - Material / Media", "Section Break"),
	("jf_media", "Media Conveyed", "Data"),
	("jf_material_col", None, "Column Break"),
	("jf_compound", "Compatible Compound / Alloy", "Data"),
	("jf_stamped_pressure", "P - Pressure", "Section Break"),
	("jf_working_pressure", "Working Pressure (bar)", "Float"),
	("jf_spike_pressure", "Spike / Peak Pressure (bar)", "Float"),
	("jf_pressure_col", None, "Column Break"),
	("jf_safety_factor", "Safety Factor", "Float"),
	("jf_stamped_ends", "E - Ends", "Section Break"),
	("jf_end_connections", "Connection Types, Threads, Flanges", "Small Text"),
	("jf_ends_col", None, "Column Break"),
	("jf_attachment_method", "Attachment Method", "Data"),
	("jf_stamped_delivery", "D - Delivery", "Section Break"),
	("jf_lead_time_days", "Lead Time (days)", "Int"),
	("jf_packaging", "Packaging", "Data"),
	("jf_delivery_col", None, "Column Break"),
	("jf_testing_certification", "Testing / Certification Needs", "Small Text"),
]


# Hose construction, for the spec sheet (BOM only). Same (fieldname, label, fieldtype[, options]) form as STAMPED.
CONSTRUCTION = [
	("jf_construction_section", "Construction", "Section Break"),
	("jf_tube_compound", "Tube Compound", "Data"),
	("jf_friction_compound", "Friction Compound", "Data"),
	("jf_cover_compound", "Cover Compound", "Data"),
	("jf_construction_col", None, "Column Break"),
	("jf_tube_thickness", "Tube Thickness (mm)", "Float"),
	("jf_cover_thickness", "Cover Thickness (mm)", "Float"),
	("jf_wall_thickness", "Wall Thickness (mm)", "Float"),
	("jf_reinforcement_section", "Reinforcement", "Section Break"),
	("jf_reinforcement_type", "Reinforcement Type", "Select",
		"\nFabric\nYarn - Braided\nYarn - Spiral\nTyre Cord\nSteel Wire\nSteel Fabric\nHelix Wire\nNone"),
	("jf_reinforcement_material", "Reinforcement Material", "Data"),
	("jf_plies", "Plies / Layers", "Int"),
	("jf_reinforcement_col", None, "Column Break"),
	("jf_yarn_count", "Yarn (dtex / count per layer)", "Data"),
	("jf_reinforcement_angle", "Braid / Spiral Angle (°)", "Data"),
	("jf_helix_wire", "Helix Wire", "Data"),
	("jf_performance_section", "Performance", "Section Break"),
	("jf_test_pressure", "Proof / Test Pressure (bar)", "Float"),
	("jf_burst_pressure", "Burst Pressure (bar)", "Float"),
	("jf_min_bend_radius", "Min. Bend Radius (mm)", "Float"),
	("jf_performance_col", None, "Column Break"),
	("jf_weight_per_metre", "Weight (kg/m)", "Float"),
	("jf_construction_notes", "Construction Notes", "Small Text"),
]


def stamped_fields(insert_after: str, allow_on_submit: int = 0, spec=STAMPED) -> list[dict]:
	fields = []
	for fieldname, label, fieldtype, *options in spec:
		field = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "insert_after": insert_after}
		if options:
			field["options"] = options[0]
		if allow_on_submit and "Break" not in fieldtype:
			field["allow_on_submit"] = 1
		fields.append(field)
		insert_after = fieldname
	return fields


CUSTOM_FIELDS = {
	"BOM": [
		{
			"fieldname": "jf_stamped_tab",
			"label": "Criteria (STAMPED)",
			"fieldtype": "Tab Break",
			"insert_after": "backflush_based_on",  # last field before the Costing tab
		},
		{
			"fieldname": "jf_npd",
			"label": "NPD",
			"fieldtype": "Link",
			"options": "NPD",
			"insert_after": "jf_stamped_tab",
			"search_index": 1,
			"in_standard_filter": 1,
			"description": "The new product development this trial BOM belongs to.",
		},
		# editable after submit: criteria describe the product, not the costing, and old BOMs need filling in
		*stamped_fields("jf_npd", allow_on_submit=1),
		*stamped_fields("jf_testing_certification", allow_on_submit=1, spec=CONSTRUCTION),
	],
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
		{
			"fieldname": "jf_npd",
			"label": "NPD",
			"fieldtype": "Link",
			"options": "NPD",
			"insert_after": "opportunity",
			"in_standard_filter": 1,
			"search_index": 1,
			"description": "The new product development this project carries out.",
		},
	],
	"Opportunity Item": [
		{
			"fieldname": "jf_route",
			"label": "Route",
			"fieldtype": "Select",
			"options": "\nRPD\nNPD\nBOM Selection Pending\nR&D Review",
			"insert_after": "qty",
			"read_only": 1,
			"in_list_view": 1,
			"columns": 2,
			"description": "Set from the item's BOMs: one BOM is RPD, none is NPD. With several BOMs, "
			"pick the matching one (Compare BOMs) or send the line to R&D.",
		},
		{
			"fieldname": "jf_bom",
			"label": "BOM",
			"fieldtype": "Link",
			"options": "BOM",
			"insert_after": "jf_route",
			"in_list_view": 1,
			"columns": 2,
			"description": "The BOM that meets the customer's criteria.",
		},
		{
			"fieldname": "jf_rnd_decision",
			"label": "R&D Decision",
			"fieldtype": "Select",
			"options": "\nRPD\nNPD",
			"insert_after": "jf_bom",
			"depends_on": "eval:doc.jf_route == 'R&D Review' || doc.jf_rnd_decision",
			"description": "R&D: RPD to make it from an existing BOM with changes, NPD for a new development.",
		},
		{
			"fieldname": "jf_npd",
			"label": "NPD",
			"fieldtype": "Link",
			"options": "NPD",
			"insert_after": "jf_rnd_decision",
			"read_only": 1,
			"depends_on": "jf_npd",
			"description": "Made for each NPD line when the Opportunity is saved.",
		},
		*stamped_fields("amount"),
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
	"Sales Order": [
		{"fieldname": "jf_priority", "label": "Priority", "fieldtype": "Select", "options": "Normal\nUrgent", "default": "Normal",
		 "insert_after": "delivery_date", "in_standard_filter": 1, "allow_on_submit": 1,
		 "description": "Urgent: the work orders and job cards of this order are scheduled ahead of other planned work."},
	],
	"Purchase Receipt Item": [
		{"fieldname": "jf_supplier_batch_no", "label": "Supplier Batch No.", "fieldtype": "Data", "insert_after": "batch_no", "columns": 1,
		 "description": "From the supplier's delivery note. A repeat delivery of the same supplier batch gets the next lot (L2, L3 ...)."},
		{"fieldname": "jf_mfg_date", "label": "Mfg Date", "fieldtype": "Date", "insert_after": "jf_supplier_batch_no"},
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
			"fieldname": "jf_price_basis",
			"label": "Price Basis",
			"fieldtype": "Data",
			"insert_after": "named_place",
			"print_hide": 1,
			"description": "Printed under Terms, e.g. 'Ex-works, Rubber Park'.",
		},
		{"fieldname": "jf_lead_time", "label": "Lead Time", "fieldtype": "Data", "insert_after": "jf_price_basis", "print_hide": 1},
		{"fieldname": "jf_freight", "label": "Freight", "fieldtype": "Data", "insert_after": "jf_lead_time", "print_hide": 1},
		{"fieldname": "jf_origin", "label": "Origin", "fieldtype": "Data", "default": "India", "insert_after": "jf_freight", "print_hide": 1},
		{"fieldname": "jf_moq", "label": "MOQ", "fieldtype": "Data", "insert_after": "jf_origin", "print_hide": 1},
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
		},		{"fieldname": "jf_item_category", "label": "Item Category", "fieldtype": "Data", "insert_after": "jf_job_order_names", "search_index": 1,
		 "description": "RM (raw material), CNS (consumable), FG, SFG ... from the Jollyflex masters."},
		{"fieldname": "jf_item_sub_category", "label": "Item Sub-Category", "fieldtype": "Data", "insert_after": "jf_item_category", "search_index": 1,
		 "description": "e.g. Accelerator, Reinforcement, Synthetic Rubber."},
		{"fieldname": "jf_product_lines", "label": "Product Lines", "fieldtype": "Table MultiSelect", "options": "Item Product Line",
		 "insert_after": "jf_item_sub_category",
		 "description": "Hose lines this material is used in (a raw material can serve rubber and PVC hose)."},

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
		{"fieldname": "jf_supplier_batch_no", "label": "Supplier Batch No.", "fieldtype": "Data", "insert_after": "supplier", "search_index": 1, "read_only": 1},
		{"fieldname": "jf_base_batch", "label": "Base Batch", "fieldtype": "Data", "insert_after": "jf_supplier_batch_no", "search_index": 1, "read_only": 1},
		{"fieldname": "jf_lot_no", "label": "Lot", "fieldtype": "Int", "insert_after": "jf_base_batch", "read_only": 1},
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
	"Work Order": [
		{"fieldname": "jf_priority", "label": "Priority", "fieldtype": "Select", "options": "Normal\nUrgent", "default": "Normal",
		 "insert_after": "sales_order", "fetch_from": "sales_order.jf_priority", "fetch_if_empty": 1, "in_standard_filter": 1},
		{
			"fieldname": "jf_no_of_batches",
			"label": "No. of Batches",
			"fieldtype": "Float",
			"insert_after": "qty",
			"description": "Mill batches, as on the mixing sheets. When set, Qty = batches × the BOM quantity.",
		},
	],
	"Job Card": [
		{"fieldname": "jf_material_section", "label": "Material at Workstation", "fieldtype": "Section Break", "insert_after": "items", "collapsible": 1},
		{"fieldname": "jf_material_counts", "label": "Material at Workstation", "fieldtype": "Table", "options": "Job Card Material Count",
		 "insert_after": "jf_material_section", "allow_on_submit": 1,
		 "description": "Opening, used and closing quantity of the materials transferred to this workstation."},
		{"fieldname": "jf_priority", "label": "Priority", "fieldtype": "Select", "options": "Normal\nUrgent", "default": "Normal",
		 "insert_after": "work_order", "fetch_from": "work_order.jf_priority", "fetch_if_empty": 1, "in_list_view": 1, "in_standard_filter": 1,
		 "description": "Urgent cards are scheduled ahead of other planned cards on the same workstation. Drag in the Gantt view or move in the Kanban view."},
		{"fieldname": "subject", "label": "Subject", "fieldtype": "Data", "insert_after": "jf_priority", "read_only": 1, "hidden": 1,
		 "description": "Label of the card in the Gantt view."},
		{
			"fieldname": "jf_no_of_batches",
			"label": "No. of Batches",
			"fieldtype": "Float",
			"insert_after": "for_quantity",
			"fetch_from": "work_order.jf_no_of_batches",
			"read_only": 1,
			"depends_on": "jf_no_of_batches",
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
		{
			"fieldname": "jf_hose_trial",
			"label": "Hose Trial",
			"fieldtype": "Link",
			"options": "Hose Trial",
			"insert_after": "jf_quality_inspection",
			"search_index": 1,
			"description": "Material used for an R&D hose trial.",
		},
	],
}


def create_custom_fields():
	_create(CUSTOM_FIELDS, ignore_validate=True, update=True)
