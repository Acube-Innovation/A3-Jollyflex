"""Smoke test: batch tagging on receipt and the QC block. Rolls back, leaves no data.

  bench --site jollyflex.localhost execute a3_jollyflex.stock.tag_smoke_test.run
"""

import frappe

COMPANY, SUPPLIER, ITEM = "Jollyflex Demo", "Kerala Polymers Pvt Ltd", "ACC-11"


def receipt(supplier_batch, qty):
	pr = frappe.new_doc("Purchase Receipt")
	pr.update({"company": COMPANY, "supplier": SUPPLIER, "set_posting_time": 1, "posting_date": "2026-12-21"})
	pr.append("items", {"item_code": ITEM, "qty": qty, "rate": 100, "warehouse": "Restricted Store - JFD",
		"jf_supplier_batch_no": supplier_batch, "jf_mfg_date": "2026-12-01"})
	pr.insert(ignore_permissions=True)
	pr.submit()
	return pr.items[0].batch_no


def run():
	try:
		assert frappe.db.get_value("Item", ITEM, "has_batch_no"), f"{ITEM} must be batch tracked"
		a, b = receipt("SB-TEST-1", 10), receipt("SB-TEST-1", 5)  # same supplier batch, two deliveries
		c = receipt("SB-TEST-2", 3)  # another supplier batch
		assert a.endswith("-L1") and b.endswith("-L2") and a[:-3] == b[:-3], (a, b)
		assert c.endswith("-L1") and c[:-3] != a[:-3], (a, c)
		batch = frappe.db.get_value("Batch", b, ["jf_supplier_batch_no", "supplier", "manufacturing_date"], as_dict=True)
		assert batch.jf_supplier_batch_no == "SB-TEST-1" and batch.supplier == SUPPLIER and str(batch.manufacturing_date) == "2026-12-01", batch

		dn = frappe.new_doc("Delivery Note")
		dn.update({"company": COMPANY, "customer": frappe.get_all("Customer", pluck="name", limit=1)[0]})
		dn.append("items", {"item_code": ITEM, "qty": 1, "rate": 1, "warehouse": "Restricted Store - JFD"})
		try:
			dn.insert(ignore_permissions=True)
			raise AssertionError("Delivery Note from the Restricted Store was accepted")
		except frappe.ValidationError as e:
			assert "waiting for QC" in str(e), e
		print("OK:", a, b, c)
	finally:
		frappe.db.rollback()
