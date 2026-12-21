"""Smoke test: master batch skips QC, final batch needs it, Packing Slip follows the QC block. Rolls back.

  bench --site jollyflex.localhost execute a3_jollyflex.stock.compound_qc_smoke_test.run
"""

import frappe

COMPANY, SUPPLIER = "Jollyflex Demo", "Kerala Polymers Pvt Ltd"
RESTRICTED, UNRESTRICTED = "Restricted Store - JFD", "Unrestricted Store - JFD"


def receipt(item, warehouse):
	pr = frappe.new_doc("Purchase Receipt")
	pr.update({"company": COMPANY, "supplier": SUPPLIER})
	pr.append("items", {"item_code": item, "qty": 5, "rate": 10, "warehouse": warehouse})
	return pr


def run():
	try:
		pr = receipt("RCM-120", RESTRICTED)
		pr.insert(ignore_permissions=True)
		assert pr.items[0].warehouse == UNRESTRICTED, pr.items[0].warehouse  # master batch: no QC

		pr = receipt("RCF-120", RESTRICTED)
		pr.insert(ignore_permissions=True)
		assert pr.items[0].warehouse == RESTRICTED  # final batch stays in quarantine

		try:
			receipt("RCF-120", UNRESTRICTED).insert(ignore_permissions=True)
			raise AssertionError("final batch straight into the Unrestricted Store was accepted")
		except frappe.ValidationError as e:
			assert "needs QC" in str(e), e

		line = frappe.db.sql("select i.name, i.parent, i.item_code from `tabDelivery Note Item` i join `tabDelivery Note` d on d.name=i.parent where d.company=%s limit 1", COMPANY, as_dict=True)[0]
		slip = frappe.new_doc("Packing Slip")
		slip.delivery_note = line.parent
		slip.append("items", {"item_code": line.item_code, "qty": 1, "dn_detail": line.name})
		from a3_jollyflex.stock.qc_block import validate

		frappe.db.set_value("Delivery Note Item", line.name, "warehouse", UNRESTRICTED)
		validate(slip)  # released stock packs fine
		frappe.db.set_value("Delivery Note Item", line.name, "warehouse", RESTRICTED)
		try:
			validate(slip)
			raise AssertionError("Packing Slip for stock waiting for QC was accepted")
		except frappe.ValidationError as e:
			assert "waiting for QC" in str(e), e
		print("OK: MB to Unrestricted, FB held for QC, Packing Slip blocked")
	finally:
		frappe.db.rollback()
