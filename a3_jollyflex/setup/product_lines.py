"""Product lines (RH, TH, NVC ...) as Item Groups under 'Product Lines', for the multi-select Item field jf_product_lines.

ERPNext allows one Item Group per item; the client's 'Item Group' column (RH / TH / NVC / Multi ...) lists several for one
material, so it lives in its own multi-select field and the single Item Group stays the stock / accounting group.
"""

import frappe

LINES = {
	"RH": "Rubber Hose", "ERH": "Extruded Rubber Hose", "NVC": "NVC Hose", "TH": "Thermoplastic Hose",
	"RS": "Rubber Sheet", "MO": "Moulding", "MNT": "Maintenance", "Multi": "All Product Lines",
}


def group_name(code: str) -> str:
	return f"{code} - {LINES[code]}"


def setup_product_lines():
	if not frappe.db.exists("Item Group", "Product Lines"):
		frappe.get_doc({"doctype": "Item Group", "item_group_name": "Product Lines", "parent_item_group": "All Item Groups", "is_group": 1}).insert(ignore_permissions=True)
	for code in LINES:
		if not frappe.db.exists("Item Group", group_name(code)):
			frappe.get_doc({"doctype": "Item Group", "item_group_name": group_name(code), "parent_item_group": "Product Lines", "is_group": 0}).insert(ignore_permissions=True)
