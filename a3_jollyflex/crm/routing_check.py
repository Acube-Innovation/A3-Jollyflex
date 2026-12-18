"""Self-check of the Opportunity NPD/RPD routing on the demo data. Run: bench --site jollyflex.localhost execute a3_jollyflex.crm.routing_check.run

Needs JF-RH-12-2000 with one BOM and JF-NBR-10-0900 with two (BOM-JF-NBR-10-0900-002). Nothing is saved.
"""

import frappe
from a3_jollyflex.crm.opportunity import validate

def run():
	one = frappe.db.get_value("BOM", {"item": "JF-RH-12-2000", "docstatus": 1, "is_active": 1}, "name")
	zero = frappe.db.get_value("Item", {"is_stock_item": 1, "name": ["not in", frappe.get_all("BOM", pluck="item")]}, "name")
	def opp(*rows):
		d = frappe.get_doc({"doctype": "Opportunity", "opportunity_type": "Sales", "items": [dict(r, idx=i + 1) for i, r in enumerate(rows)]})
		validate(d); return d
	d = opp({"item_code": "JF-RH-12-2000"})
	assert (d.items[0].jf_route, d.items[0].jf_bom, d.opportunity_type) == ("RPD", one, "RPD"), d.as_dict()
	d = opp({"item_code": zero}); assert (d.items[0].jf_route, d.opportunity_type) == ("NPD", "NPD")
	d = opp({"item_name": "New hose"}); assert d.items[0].jf_route == "NPD"
	d = opp({"item_code": "JF-NBR-10-0900"}); assert (d.items[0].jf_route, d.opportunity_type) == ("BOM Selection Pending", "Sales")
	d = opp({"item_code": "JF-NBR-10-0900", "jf_bom": "BOM-JF-NBR-10-0900-002"}); assert (d.items[0].jf_route, d.opportunity_type) == ("RPD", "RPD")
	d = opp({"item_code": "JF-NBR-10-0900", "jf_route": "R&D Review"}); assert d.items[0].jf_route == "R&D Review"
	d = opp({"item_code": "JF-NBR-10-0900", "jf_route": "R&D Review", "jf_rnd_decision": "NPD"}, {"item_code": "JF-RH-12-2000"})
	assert (d.items[0].jf_route, d.opportunity_type) == ("NPD", "NPD")
	d = opp({"item_code": "JF-NBR-10-0900", "jf_route": "RPD"}); assert d.items[0].jf_route == "BOM Selection Pending"  # BOM cleared
	try:
		opp({"item_code": "JF-NBR-10-0900", "jf_bom": one}); raise AssertionError("foreign BOM accepted")
	except frappe.ValidationError:
		pass
	d = opp({"item_code": "JF-RH-12-2000", "jf_npd": "NPD-X"}); assert d.items[0].jf_route == "NPD"  # in development stays NPD
	print("ALL ROUTING CHECKS PASSED")
