"""Smoke check of Hose Trial. Creates test data and rolls it all back.

	bench --site <site> execute a3_jollyflex.a3_jollyflex.doctype.hose_trial.smoke_test.run
"""

import frappe
from frappe.utils import nowdate

ok = lambda m: print("PASS", m)


def throws(fn, m):
	try:
		fn()
		print("FAIL (no error)", m)
	except frappe.ValidationError as e:
		frappe.clear_messages()
		ok(f"{m} -> {e}")


def trial(**kw):
	return frappe.get_doc({"doctype": "Hose Trial", "product_line": "Rubber Hose", "hose_name": "JFT test hose", **kw})


def run():
	frappe.set_user("Administrator")
	try:
		yymm = nowdate()[2:4] + nowdate()[5:7]
		t = trial().insert()
		assert t.name.startswith(f"TR{yymm}-"), t.name; ok(f"Rubber Hose trial numbered {t.name}")
		n = trial(product_line="NVC Hose").insert()
		assert n.name.startswith(f"TN{yymm}-"), n.name; ok(f"NVC trial numbered {n.name}")

		t.outcome = "Passed"
		throws(lambda: t.save(), "passed trial without Spec No. blocked")
		item = "JF-RH-08-1000"
		t.reload(); t.update({"outcome": "Passed", "spec_no": "RH-999", "item_code": item}); t.save()
		assert frappe.db.get_value("Item", item, "jf_spec_no") == "RH-999"; ok("Spec No. copied to the Item")

		other_bom = frappe.db.get_value("BOM", {"item": ["!=", item], "docstatus": ["<", 2]})
		t.bom = other_bom
		throws(lambda: t.save(), f"BOM {other_bom} of another item blocked")

		npd = frappe.db.get_value("NPD", {"customer": ["is", "set"]}, ["name", "customer", "opportunity"], as_dict=True)
		if npd:
			x = trial(npd=npd.name).insert()
			assert (x.customer, x.opportunity) == (npd.customer, npd.opportunity), (x.customer, x.opportunity)
			ok(f"trial from {npd.name} takes customer {x.customer} and opportunity {x.opportunity}")
		else:
			print("SKIP no NPD with a customer on this site")

		se = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Issue", "purpose": "Material Issue",
			"company": frappe.defaults.get_global_default("company"), "jf_hose_trial": t.name,
			"items": [{"item_code": item, "qty": 1, "allow_zero_valuation_rate": 1, "s_warehouse": frappe.db.get_value("Warehouse", {"is_group": 0})}]}).insert()
		assert frappe.get_all("Stock Entry", {"jf_hose_trial": t.name}, pluck="name") == [se.name]; ok(f"trial material {se.name} linked")

		assert frappe.db.get_value("Report", "Hose Trial Index", "ref_doctype") == "Hose Trial"; ok("Hose Trial Index report")
		passed = frappe.db.count("Hose Trial", {"outcome": ["in", ["Passed", "Approved by customer"]], "name": ["like", "T%26%"]})
		ok(f"register: {frappe.db.count('Hose Trial')} trials, {passed} passed or approved")
	finally:
		frappe.db.rollback()
		print("rolled back")
