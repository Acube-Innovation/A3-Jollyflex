"""Full manufacturing run on real imported data, rolled back at the end:

raw materials in → E120 master batch (Compound Mixing) → QC → release → E120 final batch (Sulphuring) → QC → release
→ Sales Order for hose → hose Work Order (4 job cards) consuming the E120-FB batch → QC → release → Delivery Note.

	bench --site <site> execute a3_jollyflex.stock.e2e_test.run --kwargs "{'company': 'Jollyflex Demo'}"
"""

import frappe
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from a3_jollyflex.buying.smoke_test import ok
from a3_jollyflex.stock.smoke_test import bin_qty

HOSE = "JF-RH-08-1000"
MB, FB = "RCM-120", "RCF-120"


def finish_job_cards(wo, start):
	for name in frappe.get_all("Job Card", {"work_order": wo.name}, pluck="name", order_by="sequence_id"):
		jc = frappe.get_doc("Job Card", name)
		for step in [s.sub_operation for s in jc.sub_operations] or [None]:
			jc.append("time_logs", {"from_time": start, "to_time": add_to_date(start, minutes=30), "completed_qty": wo.qty, "operation": step})
			start = add_to_date(start, minutes=30)
		jc.save(); jc.submit()
	return start


def produce(item, bom, batches=None, qty=None, sales_order=None, start=None, co=None):
	"""Work Order → job cards → Manufacture into the Restricted Store → QC from the item's template → release."""
	from a3_jollyflex.buying import smoke_test as buying
	from a3_jollyflex.buying.stores import release_to_store
	from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry

	wo = frappe.get_doc({"doctype": "Work Order", "production_item": item, "bom_no": bom, "company": co.name,
		"jf_no_of_batches": batches, "qty": qty or 1, "stock_uom": frappe.db.get_value("Item", item, "stock_uom"), "sales_order": sales_order, "skip_transfer": 1,
		"source_warehouse": co.unrestricted, "wip_warehouse": co.default_wip_warehouse, "fg_warehouse": co.default_fg_warehouse,
		"scrap_warehouse": co.default_scrap_warehouse, "planned_start_date": now_datetime()})
	wo.set_work_order_operations(); wo.insert(); wo.submit()
	start = finish_job_cards(wo, start)
	me = frappe.get_doc(make_stock_entry(wo.name, "Manufacture", wo.qty))
	me.insert(); me.submit()
	qi = buying.inspect("In Process", "Stock Entry", me.name, item)
	rel = frappe.get_doc("Stock Entry", release_to_store(qi.name)); rel.submit()
	batch = rel.items[0].batch_no
	ok(f"{item}: {wo.name} ({len(frappe.get_all('Job Card', {'work_order': wo.name}))} job cards) → {me.name} {wo.qty:g} into Restricted"
	   f" → QC {qi.name} ({qi.quality_inspection_template}) → {rel.name} batch {batch or '-'} to Unrestricted")
	return wo, batch, start


def run(company="Jollyflex Demo"):
	from a3_jollyflex.buying import smoke_test as buying

	frappe.set_user("Administrator")
	frappe.flags.in_test = True
	co = frappe.get_doc("Company", company).as_dict()
	co.unrestricted = f"Unrestricted Store - {co.abbr}"
	buying.C = company
	try:
		mb_bom = frappe.db.get_value("BOM", {"item": MB, "is_default": 1, "docstatus": 1})
		fb_bom = frappe.db.get_value("BOM", {"item": FB, "is_default": 1, "docstatus": 1})
		rms = {r.item_code for b in (mb_bom, fb_bom) for r in frappe.get_doc("BOM", b).items if r.item_code != MB}
		frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": company,
			"items": [{"item_code": i, "qty": 100, "t_warehouse": co.unrestricted, "basic_rate": 150, "set_basic_rate_manually": 1} for i in rms]}).insert().submit()
		ok(f"opening stock: {len(rms)} raw materials of E120 into Unrestricted")

		start = now_datetime()
		_, mb_batch, start = produce(MB, mb_bom, batches=1, start=start, co=co)
		_, fb_batch, start = produce(FB, fb_bom, batches=1, start=start, co=co)
		assert bin_qty(MB, co.unrestricted) < 0.01 and bin_qty(FB, co.unrestricted) > 71, (bin_qty(MB, co.unrestricted), bin_qty(FB, co.unrestricted))
		ok(f"E120 master batch {mb_batch} fully used by final batch {fb_batch}")

		hose_bom = frappe.get_doc({"doctype": "BOM", "item": HOSE, "company": company, "quantity": 10, "currency": co.default_currency,
			"conversion_rate": 1, "rm_cost_as_per": "Valuation Rate", "with_operations": 1, "routing": "Rubber Hose",
			"items": [{"item_code": FB, "qty": 6}]})
		hose_bom.get_routing(); hose_bom.insert(); hose_bom.submit()
		customer = frappe.db.get_value("Customer", {"disabled": 0})
		so = frappe.get_doc({"doctype": "Sales Order", "customer": customer, "company": company, "transaction_date": nowdate(),
			"delivery_date": add_days(nowdate(), 7), "items": [{"item_code": HOSE, "qty": 10, "rate": 1000, "warehouse": co.unrestricted}]})
		so.insert(); so.submit()
		ok(f"Sales Order {so.name}: 10 × {HOSE} for {customer}; hose BOM {hose_bom.name} uses 6 kg {FB} per 10")

		hose_wo, _, start = produce(HOSE, hose_bom.name, qty=10, sales_order=so.name, start=start, co=co)
		assert abs(bin_qty(FB, co.unrestricted) - (71.266 - 6)) < 0.01, bin_qty(FB, co.unrestricted)
		ok(f"hose consumed 6 kg of batch {fb_batch}; {bin_qty(FB, co.unrestricted):g} kg left")

		from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note
		dn = frappe.get_doc(make_delivery_note(so.name))
		for r in dn.items:
			r.warehouse = co.unrestricted
		dn.insert(); dn.submit()
		so.reload()
		assert so.per_delivered == 100 and bin_qty(HOSE, co.unrestricted) == 0, (so.per_delivered, bin_qty(HOSE, co.unrestricted))
		ok(f"Delivery Note {dn.name}: Sales Order {so.name} 100% delivered from Unrestricted")
		throws_from_restricted(co, HOSE)
	finally:
		frappe.db.rollback()
		print("rolled back")


def throws_from_restricted(co, item):
	"""Sanity: nothing is left waiting in the Restricted Store after the run."""
	left = frappe.db.sql("select item_code, actual_qty from tabBin where warehouse=%s and actual_qty > 0", co.default_fg_warehouse)
	assert not left, left
	ok("Restricted Store empty: everything produced was inspected and released")
