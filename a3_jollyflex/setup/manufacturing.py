"""Production masters from WIP_MASTER.xlsm (Station List, Query1): plant floors, workstations, operations, routings.

Created only when missing, so rates, times and working hours entered on the site survive migrate.
shortcut: hour rates, working hours and operation times are not in the client files; rates stay 0 and every
routing step gets PLACEHOLDER_MINS until PPC gives real times.
"""

import frappe

PLACEHOLDER_MINS = 60
FLOORS = {"F0": "Ground floor", "F1": "First floor", "F2": "Second floor", "F3": "Third floor"}

# workstation type: what kind of machine it is
WORKSTATION_TYPES = [
	"Mixing Mill", "Calender", "Mandrel Hose Making", "Autoclave", "Extrusion Line", "Braider", "Winding",
	"Rotocure", "Moulding Press", "Finishing", "Repurpose", "Grinder",
]

# (workstation, type, floor, product line, production capacity)
WORKSTATIONS = [
	("Rubber Compound Mixing & Sulphuring", "Mixing Mill", "F0", "Common", 1),
	("Rubber Compound Sulphuring", "Mixing Mill", "F2", "Common", 1),
	("Green Compound Repurpose", "Repurpose", "F2", "Rubber Hose", 1),
	("Calendering-1", "Calender", "F2", "Rubber Hose", 1),
	("Rubber Rigid Mandrel Hose Making-1", "Mandrel Hose Making", "F2", "Rubber Hose", 1),
	("Rubber Rigid Mandrel Hose Making-2", "Mandrel Hose Making", "F2", "Rubber Hose", 1),
	("Rubber Rigid Mandrel Hose Making-3", "Mandrel Hose Making", "F2", "Rubber Hose", 1),
	("Rubber AutoClave-1", "Autoclave", "F2", "Rubber Hose", 1),
	("Extraction & Cutting & Fitting & Packing", "Finishing", "F2", "Rubber Hose", 1),
	("Splicing & Mini AutoClave-3", "Autoclave", "F2", "Rubber Hose", 1),
	("Assembly & Testing & Packing", "Finishing", "F2", "Rubber Hose", 1),
	("Rubber Extrusion High Speed Line", "Extrusion Line", "F2", "Extruded Rubber Hose", 1),
	("Rubber AutoClave-2", "Autoclave", "F2", "Extruded Rubber Hose", 1),
	("Cutting & Fitting & Packing - ERH", "Finishing", "F2", "Extruded Rubber Hose", 1),
	("SCRAP Compound Repurpose", "Repurpose", "F0", "Extruded Rubber Hose", 1),
	("NVC Compound Mixing", "Mixing Mill", "F2", "NVC Hose", 1),
	("NVC Extrusion High Speed Line", "Extrusion Line", "F2", "NVC Hose", 1),
	("Cutting & Fitting & Packing - NVC", "Finishing", "F2", "NVC Hose", 1),
	("SCRAP Hose Grinder", "Grinder", "F1", "NVC Hose", 1),
	("TH Extruder", "Extrusion Line", "F1", "Thermoplastic Hose", 1),
	("Winding", "Winding", "F1", "Thermoplastic Hose", 1),
	("Braider-1", "Braider", "F1", "Thermoplastic Hose", 1),
	("Braider-2", "Braider", "F1", "Thermoplastic Hose", 1),
	("Braider-3", "Braider", "F1", "Thermoplastic Hose", 1),
	("Cutting & Fitting & Packing - TH", "Finishing", "F1", "Thermoplastic Hose", 1),
	("SCRAP Grinder", "Grinder", "F1", "Thermoplastic Hose", 1),
	("Calendering-2", "Calender", "F0", "Rubber Sheet", 1),
	("RotoCure", "Rotocure", "F0", "Rubber Sheet", 1),
	("Cutting & Fitting & Packing - RS", "Finishing", "F0", "Rubber Sheet", 1),
	("Rubber Moulding", "Moulding Press", "F1", "Rubber Moulding", 1),
]

# single steps, used as sub operations of the station operations below
STEPS = ["Mandrel Extraction", "Cutting", "Fitting", "Packing", "Splicing", "Curing", "Assembly", "Testing"]

# (operation, default workstation, sub operations, description)
OPERATIONS = [
	("Compound Mixing", "Rubber Compound Mixing & Sulphuring", [], "Master batch (MB) mixing"),
	("Sulphuring", "Rubber Compound Sulphuring", [], "Final batch (FB): MB + accelerators + sulphur"),
	("Calendering", "Calendering-1", [], "Fabric / sheet calendering"),
	("Mandrel Hose Making", "Rubber Rigid Mandrel Hose Making-1", [], "Rigid mandrel hose building"),
	("Autoclave Curing", "Rubber AutoClave-1", [], "Vulcanising in autoclave"),
	("Extraction, Cutting, Fitting & Packing", "Extraction & Cutting & Fitting & Packing", ["Mandrel Extraction", "Cutting", "Fitting", "Packing"], ""),
	("Splicing & Mini Autoclave Curing", "Splicing & Mini AutoClave-3", ["Splicing", "Curing"], ""),
	("Assembly, Testing & Packing", "Assembly & Testing & Packing", ["Assembly", "Testing", "Packing"], ""),
	("Rubber Extrusion", "Rubber Extrusion High Speed Line", [], ""),
	("NVC Compound Mixing", "NVC Compound Mixing", [], ""),
	("NVC Extrusion", "NVC Extrusion High Speed Line", [], ""),
	("TH Extrusion", "TH Extruder", [], "Tube or cover extrusion"),
	("Winding", "Winding", [], ""),
	("Braiding", "Braider-1", [], ""),
	("Cutting, Fitting & Packing", None, ["Cutting", "Fitting", "Packing"], "Workstation set per line on the routing"),
	("Rotocure Curing", "RotoCure", [], ""),
	("Rubber Moulding", "Rubber Moulding", [], ""),
	("Compound Repurpose", "Green Compound Repurpose", [], "Green / scrap compound back to use (Repack entry)"),
	("Scrap Grinding", "SCRAP Grinder", [], "Scrap hose / plastic regrind (Repack entry)"),
]

# routing: [(operation, workstation, description)] in the station order of Query1
ROUTINGS = {
	"Rubber Compound": [("Compound Mixing", None, ""), ("Sulphuring", None, "")],
	"Rubber Hose": [
		("Calendering", None, ""), ("Mandrel Hose Making", None, ""), ("Autoclave Curing", None, ""),
		("Extraction, Cutting, Fitting & Packing", None, ""),
	],
	"Rubber Hose Assembly": [("Assembly, Testing & Packing", None, "")],
	"Extruded Rubber Hose": [
		("Rubber Extrusion", None, ""), ("Autoclave Curing", "Rubber AutoClave-2", ""),
		("Cutting, Fitting & Packing", "Cutting & Fitting & Packing - ERH", ""),
	],
	"NVC Hose": [
		("NVC Compound Mixing", None, ""), ("NVC Extrusion", None, ""),
		("Cutting, Fitting & Packing", "Cutting & Fitting & Packing - NVC", ""),
	],
	"Thermoplastic Hose": [
		("TH Extrusion", None, "Tube"), ("Braiding", None, ""), ("TH Extrusion", None, "Cover"),
		("Cutting, Fitting & Packing", "Cutting & Fitting & Packing - TH", ""),
	],
	"Rubber Sheet": [
		("Calendering", "Calendering-2", ""), ("Rotocure Curing", None, ""),
		("Cutting, Fitting & Packing", "Cutting & Fitting & Packing - RS", ""),
	],
	"Rubber Moulding": [("Rubber Moulding", None, "")],
}


SCRAP_STORE = "Scrap Store"
# the production sheets' Recycle / Repurpose / Re-Process vouchers: scrap or green compound back to use
RECYCLE_ENTRY_TYPE = "Recycle and Repurpose"


def enable_setting(doctype, fieldname):
	"""Turn a settings checkbox on if this ERPNext has it. v15 has no such switch for operations / batches: they are always on."""
	if frappe.get_meta(doctype).has_field(fieldname) and not frappe.db.get_single_value(doctype, fieldname):
		frappe.db.set_single_value(doctype, fieldname, 1)


def setup_manufacturing():
	setup_company_warehouses()
	if not frappe.db.exists("Stock Entry Type", RECYCLE_ENTRY_TYPE):
		frappe.get_doc({"doctype": "Stock Entry Type", "name": RECYCLE_ENTRY_TYPE, "purpose": "Repack"}).insert(ignore_permissions=True)
	# off by default in v16; Jollyflex plans by operation and job card, so BOMs need it to carry routings
	enable_setting("Manufacturing Settings", "enable_operations_and_job_cards")
	# off by default in v16; the production sheets track a batch on every compound and hose
	enable_setting("Stock Settings", "enable_serial_and_batch_no_for_item")
	for floor in FLOORS:
		insert({"doctype": "Plant Floor", "floor_name": floor}, floor)
	for wtype in WORKSTATION_TYPES:
		insert({"doctype": "Workstation Type", "workstation_type": wtype}, wtype)
	for name, wtype, floor, line, capacity in WORKSTATIONS:
		insert(
			{
				"doctype": "Workstation", "workstation_name": name, "workstation_type": wtype, "plant_floor": floor,
				"production_capacity": capacity, "description": f"{line} · {FLOORS[floor]}",
			},
			name,
		)
	for step in STEPS:
		insert({"doctype": "Operation", "__newname": step}, step)
	for name, workstation, subs, description in OPERATIONS:
		insert(
			{
				"doctype": "Operation", "__newname": name, "workstation": workstation, "description": description,
				"sub_operations": [{"operation": s} for s in subs],
			},
			name,
		)
	for name, steps in ROUTINGS.items():
		default_ws = dict((o[0], o[1]) for o in OPERATIONS)
		insert(
			{
				"doctype": "Routing", "routing_name": name,
				"operations": [
					{
						"operation": op, "workstation": ws or default_ws[op], "description": desc or op,
						"time_in_mins": PLACEHOLDER_MINS, "sequence_id": i,
					}
					for i, (op, ws, desc) in enumerate(steps, 1)
				],
			},
			name,
		)


def insert(doc: dict, name: str):
	if frappe.db.exists(doc["doctype"], name):
		return
	frappe.get_doc(doc).insert(ignore_permissions=True)  # Operation is named by prompt: __newname


def setup_company_warehouses():
	"""Work Order defaults per company: scrap to the Scrap Store, WIP to Work In Progress (finished goods: stores.py)."""
	from a3_jollyflex.buying.stores import get_warehouse

	for company in frappe.get_all("Company", pluck="name"):
		values = {}
		if not frappe.db.get_value("Company", company, "default_scrap_warehouse"):
			values["default_scrap_warehouse"] = get_warehouse(company, SCRAP_STORE)
		wip = frappe.db.get_value("Warehouse", {"company": company, "warehouse_name": "Work In Progress", "is_group": 0})
		if wip and not frappe.db.get_value("Company", company, "default_wip_warehouse"):
			values["default_wip_warehouse"] = wip
		if values:
			frappe.db.set_value("Company", company, values)
