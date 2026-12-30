"""Moulded parts master (Book5MO.xlsx, sheet TALLY25_MO) -> Item master.

	bench --site tally.localhost execute a3_jollyflex.setup.mo_master.run --kwargs "{'path': '/path/Book5MO.xlsx', 'dry_run': 1}"

Sheet columns: A S.No., B ID (-> the item's ID), C TALLY / ERP SFG Names (the item name; also the item's current ID, from
Tally), D Item Sub-Group (-> Item Sub-Category), E Main Part / Product Description (-> Main Part / Product Description).
Every item goes to the Rubber Mouldings item group and the MO - Moulding product line. Runs again safely.
"""

from collections import defaultdict

import frappe
from frappe.utils import cstr

from a3_jollyflex.setup.rm_master import rename, s

ITEM_GROUP = "Rubber Mouldings"
PRODUCT_LINE = "MO - Moulding"
say = lambda m: print("  ·", m, flush=True)


def read(path):
	from openpyxl import load_workbook

	ws = load_workbook(path, data_only=True, read_only=True).worksheets[0]
	rows = []
	for r in ws.iter_rows(min_row=2, values_only=True):
		r = list(r) + [None] * (5 - len(r))
		if not s(r[1]) or not s(r[2]):
			continue
		rows.append({"id": s(r[1]), "name": s(r[2]), "sub_group": s(r[3]), "main_part": cstr(r[4]).strip()})
	for f in ("id", "name"):
		vals = [r[f] for r in rows]
		if dup := {v for v in vals if vals.count(v) > 1}:
			frappe.throw(f"{f} repeated in the sheet: {', '.join(sorted(dup))}")
	return rows


def run(path, dry_run=0):
	frappe.set_user("Administrator")
	rows = read(path)
	items = {n.lower(): n for n in frappe.db.sql_list("select name from tabItem")}
	plan = defaultdict(list)
	for r in rows:
		source = items.get(r["name"].lower())
		if frappe.db.exists("Item", r["id"]):
			plan["update"].append(r["id"])
		elif source:
			plan["rename (Tally item -> ID)"].append(f"{source} -> {r['id']}")
			if not dry_run:
				rename(source, r["id"])
		else:
			plan["new item"].append(f"{r['id']} {r['name']}")
			if not dry_run:
				frappe.get_doc({"doctype": "Item", "item_code": r["id"], "item_name": r["name"], "item_group": ITEM_GROUP, "stock_uom": "Nos",
					"is_stock_item": 1, "include_item_in_manufacturing": 1, "description": r["name"]}).insert(ignore_permissions=True)
		if not dry_run:
			update(r)
	for k, v in plan.items():
		say(f"{k}: {len(v)}")
		for x in v[:6]:
			say(f"     {x}")
	if not dry_run:
		frappe.db.commit()
	return {k: len(v) for k, v in plan.items()}


def update(r):
	doc = frappe.get_doc("Item", r["id"])
	doc.item_name = r["name"]
	doc.item_group = ITEM_GROUP
	doc.jf_item_sub_category = r["sub_group"] or None
	doc.jf_main_part = r["main_part"] or None
	if not doc.get("jf_tally_name"):
		doc.jf_tally_name = r["name"]
	if frappe.db.exists("Item Group", PRODUCT_LINE) and PRODUCT_LINE not in [x.product_line for x in doc.get("jf_product_lines") or []]:
		doc.append("jf_product_lines", {"product_line": PRODUCT_LINE})
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
