"""Rubber compound master (RCMF.xlsx) -> Item master.

	bench --site tally.localhost execute a3_jollyflex.setup.rc_master.run --kwargs "{'path': '/path/RCMF.xlsx', 'dry_run': 1}"

Sheet columns: A (empty), B MCODE (-> the item's ID: RCM-nnn master batch, RCF-nnn final batch), C ERP/TALLY Name of Stock
Item (the item name; also the item's current ID, from Tally), D Primary UOM (-> UoM (as per Tally)).
A compound not in Tally is created in Work in Process, like the Tally compounds. Runs again safely.
"""

from collections import defaultdict

import frappe

from a3_jollyflex.setup.rm_master import rename, s
from a3_jollyflex.setup.tally_import import UOMS

ITEM_GROUP = "Work in Process"
say = lambda m: print("  ·", m, flush=True)


def read(path):
	from openpyxl import load_workbook

	ws = load_workbook(path, data_only=True, read_only=True).worksheets[0]
	rows = []
	for r in ws.iter_rows(min_row=2, values_only=True):
		r = list(r) + [None] * (4 - len(r))
		if not s(r[1]) or not s(r[2]):
			continue
		rows.append({"id": s(r[1]), "name": s(r[2]), "uom": s(r[3])})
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
			plan["rename (Tally item -> MCODE)"].append(f"{source} -> {r['id']}")
			if not dry_run:
				rename(source, r["id"])
		else:
			plan["new item"].append(f"{r['id']} {r['name']}")
			if not dry_run:
				frappe.get_doc({"doctype": "Item", "item_code": r["id"], "item_name": r["name"], "item_group": ITEM_GROUP,
					"stock_uom": UOMS.get(r["uom"].lower(), "Kg"), "is_stock_item": 1, "include_item_in_manufacturing": 1,
					"description": r["name"]}).insert(ignore_permissions=True)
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
	if r["uom"]:
		doc.jf_tally_uom = r["uom"]
	if not doc.get("jf_tally_name"):
		doc.jf_tally_name = r["name"]
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
