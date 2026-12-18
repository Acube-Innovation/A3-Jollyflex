"""End-to-end smoke check of production: Work Order → Job Cards → Manufacture (batch, scrap) into the Restricted
Store → QC → release → recycle. Creates test data and rolls it all back.

	bench --site <site> execute a3_jollyflex.stock.smoke_test.run --kwargs "{'company': 'Jollyflex Demo'}"
"""

import frappe
from frappe.utils import add_to_date, now_datetime

from a3_jollyflex.buying.smoke_test import ok, throws  # noqa: F401


def item(code, **kw):
	return frappe.get_doc({"doctype": "Item", "item_code": code, "item_group": "Raw Material", "stock_uom": "Nos",
		"is_stock_item": 1, "valuation_rate": 100, **kw}).insert().name


def bin_qty(item_code, warehouse):
	return frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty") or 0


def run(company="Jollyflex Demo"):
	from a3_jollyflex.buying import smoke_test as buying
	from a3_jollyflex.buying.stores import release_to_store

	frappe.set_user("Administrator")
	frappe.flags.in_test = True
	co = frappe.db.get_value("Company", company, ["abbr", "default_fg_warehouse", "default_scrap_warehouse", "default_wip_warehouse"], as_dict=True)
	R, U, S = co.default_fg_warehouse, f"Unrestricted Store - {co.abbr}", co.default_scrap_warehouse
	buying.C = company
	try:
		rm = item("JFT-P-RM")
		scrap = item("JFT-P-SCRAP")
		hose = item("JFT-P-HOSE", item_group="Rubber Hoses", has_batch_no=1, create_new_batch=1, batch_number_series="JFT-P-.####",
			quality_inspection_template="JF Final Hose")
		frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": company,
			"items": [{"item_code": rm, "qty": 100, "t_warehouse": U, "basic_rate": 100}]}).insert().submit()

		bom = frappe.get_doc({"doctype": "BOM", "item": hose, "company": company, "quantity": 10, "currency": "INR", "conversion_rate": 1,
			"rm_cost_as_per": "Valuation Rate", "with_operations": 1, "routing": "Rubber Hose",
			"items": [{"item_code": rm, "qty": 5}],
			"secondary_items": [{"secondary_item_type": "Scrap", "item_code": scrap, "qty": 1}]})
		bom.get_routing(); bom.insert(); bom.submit()
		ok(f"BOM {bom.name}: {len(bom.operations)} operations from routing, scrap {scrap}")

		wo = frappe.get_doc({"doctype": "Work Order", "production_item": hose, "bom_no": bom.name, "company": company,
			"jf_no_of_batches": 2, "qty": 1, "skip_transfer": 1, "source_warehouse": U, "wip_warehouse": co.default_wip_warehouse,
			"fg_warehouse": R, "scrap_warehouse": S, "planned_start_date": now_datetime()})
		wo.set_work_order_operations()  # the form does this when the BOM is picked
		wo.insert()
		assert wo.qty == 20 and wo.required_items[0].required_qty == 10, (wo.qty, wo.required_items[0].required_qty)
		ok(f"Work Order {wo.name}: 2 batches × BOM 10 = qty {wo.qty}, needs {wo.required_items[0].required_qty} {rm}")
		wo.submit()

		cards = frappe.get_all("Job Card", {"work_order": wo.name}, ["name", "operation", "workstation", "jf_no_of_batches"], order_by="sequence_id")
		assert len(cards) == 4, cards
		ok(f"{len(cards)} job cards: " + ", ".join(f"{c.operation} @ {c.workstation}" for c in cards))
		assert cards[0].jf_no_of_batches == 2; ok("job card shows No. of Batches")
		html = frappe.get_print("Job Card", cards[-1].name, print_format="Jollyflex Job Card", no_letterhead=1)
		assert wo.name in html and "Mandrel Extraction" in html; ok("Jollyflex Job Card print renders with work order and steps")
		start = now_datetime()
		for c in cards:
			jc = frappe.get_doc("Job Card", c.name)
			# a card with steps logs each step (its qty is the slowest step's); others log once
			for step in [s.sub_operation for s in jc.sub_operations] or [None]:
				jc.append("time_logs", {"from_time": start, "to_time": add_to_date(start, minutes=30), "completed_qty": wo.qty, "operation": step})
				start = add_to_date(start, minutes=30)
			jc.save(); jc.submit()
		ok("job cards completed and submitted")

		from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry
		me = frappe.get_doc(make_stock_entry(wo.name, "Manufacture", wo.qty)); me.insert(); me.submit()
		batch = frappe.db.get_value("Serial and Batch Entry", {"parent": [
			"in", frappe.get_all("Stock Entry Detail", {"parent": me.name, "is_finished_item": 1}, pluck="serial_and_batch_bundle")]}, "batch_no")
		assert (bin_qty(hose, R), bin_qty(scrap, S), bin_qty(rm, U)) == (20, 2, 90), (bin_qty(hose, R), bin_qty(scrap, S), bin_qty(rm, U))
		ok(f"Manufacture {me.name}: 20 {hose} batch {batch} into {R}, 2 scrap into {S}, 10 {rm} consumed")
		assert frappe.db.get_value("Work Order", wo.name, "status") == "Completed"; ok("Work Order completed")

		qi = buying.inspect("Outgoing", "Stock Entry", me.name, hose)
		rel = frappe.get_doc("Stock Entry", release_to_store(qi.name))
		assert rel.items[0].batch_no == batch, (rel.items[0].batch_no, batch)
		rel.submit()
		assert (bin_qty(hose, R), bin_qty(hose, U)) == (0, 20); ok(f"QC {qi.name} accepted, {rel.name} released batch {batch} to {U}")

		rec = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Recycle and Repurpose", "company": company,
			"items": [{"item_code": scrap, "qty": 2, "s_warehouse": S}, {"item_code": rm, "qty": 1, "t_warehouse": U, "is_finished_item": 1}]})
		rec.insert(); rec.submit()
		assert (rec.purpose, bin_qty(scrap, S), bin_qty(rm, U)) == ("Repack", 0, 91); ok(f"Recycle and Repurpose {rec.name}: 2 scrap → 1 {rm}")
	finally:
		frappe.db.rollback()
		print("rolled back")
