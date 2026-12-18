"""Final-batch compound BOMs consume the stocked master batch, not its raw materials (Do Not Explode on the MB line)."""

import frappe


def execute():
	rows = frappe.get_all(
		"BOM Item",
		filters={"parenttype": "BOM", "item_code": ["in", frappe.get_all("Item", {"item_group": "Rubber Compound"}, pluck="name") or [""]], "do_not_explode": 0, "docstatus": 1},
		fields=["name", "parent"],
	)
	for row in rows:
		frappe.db.set_value("BOM Item", row.name, {"do_not_explode": 1, "bom_no": None}, update_modified=False)
	for bom in {r.parent for r in rows}:
		frappe.get_doc("BOM", bom).update_exploded_items(save=True)
