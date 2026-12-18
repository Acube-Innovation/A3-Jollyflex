"""End-to-end smoke check of the Buying customization. Creates test data and rolls it all back.

Run on a dev site:  bench --site <site> execute a3_jollyflex.buying.smoke_test.run --kwargs "{'company': 'Jollyflex Demo'}"
"""

import frappe
from frappe.utils import add_days, nowdate
ok = lambda m: print("PASS", m)
def throws(fn, m):
    try: fn(); print("FAIL (no error)", m)
    except frappe.ValidationError as e: frappe.clear_messages(); ok(f"{m} -> {e}")
def item(code, **kw):
    return frappe.get_doc({"doctype":"Item","item_code":code,"item_group":"Raw Material","stock_uom":"Nos","is_stock_item":1,"valuation_rate":10, **kw}).insert().name


def inspect(kind, ref_type, ref_name, item_code, fail=None):
    """Submitted QC from the item's template: every reading OK, except `fail`."""
    qi = frappe.get_doc({"doctype":"Quality Inspection","inspection_type":kind,"reference_type":ref_type,"reference_name":ref_name,
        "item_code":item_code,"sample_size":1,"inspected_by":"Administrator","company":C}).insert()
    for r in qi.readings: r.reading_value = "Not OK" if r.specification == fail else "OK"
    qi.save(); qi.submit(); return qi


def run(company="Joll"):
    global C, R, U, WIP
    abbr = frappe.db.get_value("Company", company, "abbr")
    C, R, U, WIP = company, f"Restricted Store - {abbr}", f"Unrestricted Store - {abbr}", f"Work In Progress - {abbr}"
    frappe.set_user("Administrator")
    frappe.flags.in_test = True
    try:
        frappe.db.set_value("Assignment Rule", "NPD Review", "disabled", 1); frappe.clear_cache()
        from a3_jollyflex.setup.quality import setup_quality; setup_quality()
        rm = item("JFT-RM", quality_inspection_template="JF Incoming Raw Material"); fg = item("JFT-FG", is_sub_contracted_item=1); svc = item("JFT-SVC", is_stock_item=0)
        sup = frappe.get_doc({"doctype":"Supplier","supplier_name":"JFT Supplier","supplier_group":"Raw Material"}).insert().name
        cust = frappe.get_doc({"doctype":"Customer","customer_name":"JFT Customer","customer_group":"Commercial","territory":"India"}).insert().name
        opp = frappe.get_doc({"doctype":"Opportunity","opportunity_from":"Customer","party_name":cust,"company":C,
            "items":[{"item_name":"New compound","qty":1,"rate":0,"uom":"Nos"}]}).insert().name
        ok(f"setup: opportunity {opp}")

        def mr(dept=None, **kw):
            d = frappe.get_doc({"doctype":"Material Request","material_request_type":"Purchase","company":C,"schedule_date":add_days(nowdate(),7),
                "jf_requesting_department":dept,"items":[{"item_code":rm,"qty":10,"warehouse":R,"schedule_date":add_days(nowdate(),7)}], **kw})
            return d
        throws(lambda: mr().insert(), "MR without department blocked")
        throws(lambda: mr("R&D").insert(), "R&D MR without Opportunity blocked")
        throws(lambda: mr("Maintenance").insert(), "Maintenance MR without schedule blocked")
        throws(lambda: mr("Production").insert(), "Production MR without Sales Order blocked")
        d = mr(None, jf_opportunity=opp).insert(); assert d.jf_requesting_department == "R&D"; ok("department auto-set to R&D from Opportunity")
        d.submit()

        from erpnext.stock.doctype.material_request.material_request import make_purchase_order
        po = make_purchase_order(d.name); po.supplier = sup
        for r in po.items: r.rate = 50
        po.insert(); po.submit(); ok(f"PO {po.name} from MR")
        from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt
        pr = make_purchase_receipt(po.name); pr.set_warehouse = R
        for r in pr.items: r.warehouse = R
        pr.insert()
        pr.submit(); ok(f"GRN {pr.name} submitted into Restricted before QC (QC after receipt)")
        from a3_jollyflex.buying.stores import release_to_store
        bad = inspect("Incoming", "Purchase Receipt", pr.name, rm, fail="Visual appearance")
        assert bad.status == "Rejected", bad.status; ok(f"QC {bad.name} with one reading not OK is Rejected")
        throws(lambda: release_to_store(bad.name), "rejected QC cannot release")
        bad.cancel()
        qi = inspect("Incoming", "Purchase Receipt", pr.name, rm)
        assert qi.status == "Accepted" and len(qi.readings) == 5, (qi.status, len(qi.readings))
        ok(f"QC {qi.name} filled from JF Incoming Raw Material ({len(qi.readings)} readings), Accepted")
        se = frappe.get_doc("Stock Entry", release_to_store(qi.name)); se.submit()
        bins = {w: frappe.db.get_value("Bin", {"item_code":rm,"warehouse":w}, "actual_qty") for w in (R,U)}
        assert bins == {R:0, U:10}, bins; ok(f"released {se.name}: {bins}")
        throws(lambda: release_to_store(qi.name), "second release blocked")

        # manufacture: finished goods into Restricted, QC, release
        mfg = item("JFT-MFG", quality_inspection_template="JF Final Hose")
        me = frappe.get_doc({"doctype":"Stock Entry","stock_entry_type":"Manufacture","purpose":"Manufacture","company":C,
            "fg_completed_qty":2,"items":[{"item_code":rm,"qty":4,"s_warehouse":U},{"item_code":mfg,"qty":2,"t_warehouse":R,"is_finished_item":1}]}).insert()
        me.submit(); ok(f"Manufacture {me.name} submitted into Restricted before QC")
        mqi = inspect("Outgoing", "Stock Entry", me.name, mfg)
        assert mqi.status == "Accepted" and len(mqi.readings) == 11, (mqi.status, len(mqi.readings)); ok(f"QC {mqi.name} filled from JF Final Hose, Accepted")
        mse = frappe.get_doc("Stock Entry", release_to_store(mqi.name)); mse.submit()
        bins = {w: frappe.db.get_value("Bin", {"item_code":mfg,"warehouse":w}, "actual_qty") for w in (R,U)}
        assert bins == {R:0, U:2}, bins; ok(f"manufacture {me.name} released by {mse.name}: {bins}")
        throws(lambda: release_to_store(mqi.name), "second manufacture release blocked")

        # job work
        bom = frappe.get_doc({"doctype":"BOM","item":fg,"company":C,"quantity":1,"is_active":1,"is_default":1,
            "items":[{"item_code":rm,"qty":2,"rate":10}]}).insert(); bom.submit()
        jpo = frappe.get_doc({"doctype":"Purchase Order","supplier":sup,"company":C,"is_subcontracted":1,"schedule_date":add_days(nowdate(),7),
            "supplier_warehouse":WIP,"set_warehouse":R,
            "items":[{"item_code":svc,"qty":5,"rate":20,"fg_item":fg,"fg_item_qty":5,"warehouse":R,"schedule_date":add_days(nowdate(),7)}]}).insert(); jpo.submit()
        z = frappe.copy_doc(jpo); z.items[0].rate = 0; z.insert(); z.submit()  # open question 6: job work PO with no rate
        from erpnext.buying.doctype.purchase_order.purchase_order import make_subcontracting_order
        sco = make_subcontracting_order(jpo.name); sco.insert(); sco.submit(); ok(f"Job Work Order {sco.name}")
        z2 = make_subcontracting_order(z.name); z2.insert(); z2.submit(); ok(f"zero-rate job work PO {z.name} and order {z2.name} submit")
        mi = frappe.get_doc({"doctype":"Mixing Instruction","subcontracting_order":sco.name,"item_code":fg}).insert()
        mi.items[0].supplier_held_qty = 4; mi.save()
        assert (mi.qty, mi.items[0].item_code, mi.items[0].qty_per_unit, mi.items[0].required_qty, mi.items[0].qty_to_send) == (5, rm, 2, 10, 6), mi.as_dict()["items"]
        mi.submit(); assert mi.status == "Issued"; ok(f"Mixing Instruction {mi.name}: 2/unit, need 10, held 4, send 6, Issued")
        mi2 = frappe.copy_doc(mi); mi2.insert(); mi2.submit()
        assert frappe.db.get_value("Mixing Instruction", mi.name, "status") == "Superseded"; ok("new instruction supersedes old")
        throws(lambda: frappe.get_doc({"doctype":"Mixing Instruction","subcontracting_order":sco.name,"item_code":rm}).insert(), "MI for item not on order blocked")

        from a3_jollyflex.a3_jollyflex.report.buying_traceability.buying_traceability import execute
        cols, rows = execute({"source_type":"Opportunity","source_name":opp})
        for r in rows: print("   ", r["stage"], r["document"], r["status"])
        assert {r["stage"] for r in rows} >= {"Requirement","Order","Receipt","Quality Inspection","Store Release"}; ok("traceability report")
    finally:
        frappe.db.rollback(); print("rolled back")
