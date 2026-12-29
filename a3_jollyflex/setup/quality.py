"""Quality Inspection templates and the QC-after-receipt setting.

Jollyflex's QC templates were not shared: parameters are typical rubber-hose tests, to confirm with QA.
Each parameter is pass / fail: the inspector checks against the spec sheet and enters OK (anything else rejects).
shortcut: no numeric limits, they differ per compound and hose; add numeric templates per product when QA gives them.
Created only when missing, so QA's edits survive migrate.
"""

import frappe

PASS_VALUE = "OK"

# group: parameters
PARAMETERS = {
	"Documentation": ["Supplier COA / test certificate", "Batch and expiry date"],
	"Visual": ["Visual appearance", "Packing and labelling", "Marking / branding", "Surface finish (blisters, bubbles)"],
	"Dimensional": ["Inner diameter (ID)", "Outer diameter (OD)", "Wall thickness", "Length", "Thickness", "Dimensions as per drawing", "Thread / connection dimensions"],
	"Physical": ["Hardness (Shore A)", "Specific gravity", "Rheometer ts2", "Rheometer t90", "Mooney viscosity", "Dispersion", "Adhesion (tube / ply / cover)", "Weight / quantity"],
	"Process": ["Construction as per spec (plies, angle, yarn)", "Curing time and temperature", "Plating / finish"],
	"Pressure": ["Proof pressure test", "Burst pressure test (sample)", "End fitting crimping / pull-off"],
}

TEMPLATES = {
	"JF Incoming Raw Material": ["Supplier COA / test certificate", "Batch and expiry date", "Visual appearance", "Packing and labelling", "Weight / quantity"],
	"JF Incoming End Fittings": ["Thread / connection dimensions", "Dimensions as per drawing", "Plating / finish", "Visual appearance", "Weight / quantity"],
	"JF Rubber Compound": ["Hardness (Shore A)", "Specific gravity", "Rheometer ts2", "Rheometer t90", "Mooney viscosity", "Dispersion"],
	"JF In-Process Hose": ["Construction as per spec (plies, angle, yarn)", "Inner diameter (ID)", "Outer diameter (OD)", "Wall thickness", "Curing time and temperature", "Surface finish (blisters, bubbles)"],
	"JF Final Hose": ["Inner diameter (ID)", "Outer diameter (OD)", "Length", "Hardness (Shore A)", "Adhesion (tube / ply / cover)", "Proof pressure test", "Burst pressure test (sample)", "End fitting crimping / pull-off", "Marking / branding", "Surface finish (blisters, bubbles)", "Packing and labelling"],
	"JF Final Sheet & Moulded Part": ["Dimensions as per drawing", "Thickness", "Hardness (Shore A)", "Surface finish (blisters, bubbles)", "Packing and labelling"],
}

# item group: template, set on items that have none
ITEM_GROUP_TEMPLATES = {
	"Raw Material": "JF Incoming Raw Material",
	"End Fittings": "JF Incoming End Fittings",
	"Rubber Hoses": "JF Final Hose",
	"NVC Hoses": "JF Final Hose",
	"Thermoplastic Hose": "JF Final Hose",
	"Rubber Sheets": "JF Final Sheet & Moulded Part",
	"Moulded Parts": "JF Final Sheet & Moulded Part",
}

# operation: template, pre-fills the job card's in-process inspection (does not block the job card)
OPERATION_TEMPLATES = {
	"Sulphuring": "JF Rubber Compound",
	"NVC Compound Mixing": "JF Rubber Compound",
	"Mandrel Hose Making": "JF In-Process Hose",
	"Autoclave Curing": "JF In-Process Hose",
	"Rubber Extrusion": "JF In-Process Hose",
	"NVC Extrusion": "JF In-Process Hose",
	"TH Extrusion": "JF In-Process Hose",
	"Braiding": "JF In-Process Hose",
	"Rotocure Curing": "JF In-Process Hose",
}


def setup_quality():
	# GRN / job work receipt is submitted into the Restricted Store first; QC follows, then the release to Unrestricted
	from a3_jollyflex.setup.manufacturing import enable_setting

	enable_setting("Stock Settings", "allow_to_make_quality_inspection_after_purchase_or_delivery")

	param_group = {}
	for group, params in PARAMETERS.items():
		if not frappe.db.exists("Quality Inspection Parameter Group", group):
			frappe.get_doc({"doctype": "Quality Inspection Parameter Group", "group_name": group}).insert(ignore_permissions=True)
		for p in params:
			param_group[p] = group
			if not frappe.db.exists("Quality Inspection Parameter", p):
				frappe.get_doc(
					{"doctype": "Quality Inspection Parameter", "parameter": p, "parameter_group": group,
					 "description": "To confirm with QA"}
				).insert(ignore_permissions=True)

	for name, params in TEMPLATES.items():
		if frappe.db.exists("Quality Inspection Template", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Quality Inspection Template", "quality_inspection_template_name": name,
				"item_quality_inspection_parameter": [
					{"specification": p, "parameter_group": param_group[p], "numeric": 0, "value": PASS_VALUE} for p in params
				],
			}
		).insert(ignore_permissions=True)

	for group, template in ITEM_GROUP_TEMPLATES.items():
		frappe.db.set_value(
			"Item", {"item_group": group, "quality_inspection_template": ["is", "not set"]},
			"quality_inspection_template", template, update_modified=False,
		)
	for operation, template in OPERATION_TEMPLATES.items():
		if frappe.db.exists("Operation", operation) and not frappe.db.get_value("Operation", operation, "quality_inspection_template"):
			frappe.db.set_value("Operation", operation, "quality_inspection_template", template, update_modified=False)
