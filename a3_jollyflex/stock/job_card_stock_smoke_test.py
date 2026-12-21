"""Smoke test: opening/used/closing quantities on a Job Card and the leftover return draft. Rolls back.

  bench --site jollyflex.localhost execute a3_jollyflex.stock.job_card_stock_smoke_test.run
"""

import frappe
from a3_jollyflex.stock.job_card_stock import return_remaining


def run():
	try:
		name = frappe.get_all("Job Card", {"docstatus": 0}, pluck="name", limit=1)[0]
		item = frappe.get_all("Item", {"disabled": 0, "is_stock_item": 1}, pluck="name", limit=1)[0]
		card = frappe.get_doc("Job Card", name)
		card.set("jf_material_counts", [])
		card.append("jf_material_counts", {"item_code": item, "opening_qty": 50, "used_qty": 20})
		card.save()
		r = card.jf_material_counts[0]
		assert (r.consumed_qty, r.at_workstation) == (20, 30), (r.consumed_qty, r.at_workstation)
		r.closing_counted, r.closing_qty = 1, 12
		card.save()
		r = card.jf_material_counts[0]
		assert (r.consumed_qty, r.at_workstation) == (38, 12), (r.consumed_qty, r.at_workstation)
		r.closing_qty = 60
		try:
			card.save()
			raise AssertionError("closing above opening must be refused")
		except frappe.ValidationError:
			pass
		rows = frappe.db.sql("select count(*) from `tabJob Card Material Count` where parent=%s", name)[0][0]
		assert rows == 1, rows
		from a3_jollyflex.a3_jollyflex.report.workstation_material_balance.workstation_material_balance import execute
		print("report rows:", len(execute({"only_open": 1})[1]))
		print("OK: consumed 38, at workstation 12 (return needs a WIP warehouse and the work order)")
	finally:
		frappe.db.rollback()
