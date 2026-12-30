"""WIP master (WIP.xlsx) -> Item master.

	bench --site tally.localhost execute a3_jollyflex.setup.wip_master.run --kwargs "{'path': '/path/WIP.xlsx', 'dry_run': 1}"

Sheet columns: A #, B ERP/TALLY Name of Stock Item (the item name; also the item's current ID, from Tally), C Batch,
D Primary UOM, E Secondary UOM, F Source Station, G Destination Station, H MCODE (WIP code -> the item's ID), I Product Line.

A row is one route of an item between two stations, so an item can have several rows, each with its own WIP code. Each
item is one Item whose ID is the WIP code of its first row; every row is a line of its Routes table (Jollyflex Master
Data). Items an earlier master already gave an ID (the RM sheet: Grey PES Yarn 2200dtex is REF-36) keep that ID and get
the routes only. Runs again safely: routes already on the item are not added twice.
"""

import re
from collections import defaultdict

import frappe
from frappe.utils import cstr

from a3_jollyflex.setup.rm_master import rename, s
from a3_jollyflex.setup.tally_import import PRODUCT_LINES, UOMS

LINES = {**PRODUCT_LINES, "Extruded Rubber Hose": "ERH - Extruded Rubber Hose"}
UNITS = {**UOMS, "m": "Meter"}
say = lambda m: print("  ·", m, flush=True)


def read(path):
	from openpyxl import load_workbook

	ws = load_workbook(path, data_only=True, read_only=True).worksheets[0]
	rows = []
	for r in ws.iter_rows(min_row=2, values_only=True):
		r = list(r) + [None] * (9 - len(r))
		if not s(r[1]) or not s(r[7]):
			continue
		rows.append({"name": s(r[1]), "batch": s(r[2]), "uom": s(r[3]), "uom2": s(r[4]), "source": s(r[5]), "destination": s(r[6]),
			"code": s(r[7]), "line": s(r[8])})
	codes = [r["code"] for r in rows]
	if dup := {c for c in codes if codes.count(c) > 1}:
		frappe.throw(f"MCODE repeated in the sheet: {', '.join(sorted(dup))}")
	return rows


def unit(u):
	return UNITS.get(u.lower(), u) if u else None


def run(path, dry_run=0):
	frappe.set_user("Administrator")
	rows = read(path)
	by_item = defaultdict(list)  # Tally name (lower) -> its rows, in sheet order
	for r in rows:
		by_item[r["name"].lower()].append(r)
	items = {n.lower(): n for n in frappe.db.sql_list("select name from tabItem")}
	coded = defaultdict(list)  # Tally name -> items an earlier master renamed
	for name, tally in frappe.db.sql("select name, jf_tally_name from tabItem where ifnull(jf_tally_name, '') != ''"):
		if name.lower() != tally.lower():
			coded[tally.lower()].append(name)
	plan = defaultdict(list)
	for key, group in by_item.items():
		first = group[0]
		route_codes = {r["code"].lower() for r in group}
		at_code = next((r["code"] for r in group if frappe.db.exists("Item", r["code"])), None)
		if at_code:
			item = at_code
			plan["update"].append(item)
		elif (earlier := earlier_id(coded.get(key, []))) and earlier.lower() not in route_codes:
			item = earlier
			plan["keep the ID an earlier master gave"].append(f"{first['name']} = {item} (WIP {', '.join(r['code'] for r in group)})")
		elif key in items:
			item = first["code"]
			plan["rename (Tally item -> WIP code)"].append(f"{items[key]} -> {item}" + (f" (+{len(group) - 1} routes)" if len(group) > 1 else ""))
			if not dry_run:
				rename(items[key], item)
		else:
			item = first["code"]
			plan["new item"].append(f"{item} {first['name']}")
			if not dry_run:
				make_item(first)
		if not dry_run:
			update(item, group)
	for k, v in plan.items():
		say(f"{k}: {len(v)}")
		for x in v[:6]:
			say(f"     {x}")
	if not dry_run:
		frappe.db.commit()
	return {k: len(v) for k, v in plan.items()}


def earlier_id(names):
	"""The ID an earlier master gave a Tally item: the only one, or the template of the variants it was split into."""
	if len(names) == 1:
		return names[0]
	templates = [n for n in names if frappe.db.get_value("Item", n, "has_variants")]
	if len(templates) == 1 and all(frappe.db.get_value("Item", n, "variant_of") == templates[0] for n in names if n != templates[0]):
		return templates[0]


def make_item(r):
	group = "Scrap" if "(scrap)" in r["name"].lower() else "Work in Process"
	frappe.get_doc({"doctype": "Item", "item_code": r["code"], "item_name": r["name"], "item_group": group,
		"stock_uom": unit(r["uom"]) or "Kg", "is_stock_item": 1, "include_item_in_manufacturing": 1, "description": r["name"]}).insert(
		ignore_permissions=True)


def update(item, group):
	doc = frappe.get_doc("Item", item)
	first = group[0]
	if doc.name.lower() == first["code"].lower():  # an item that got its ID from this sheet is named here too
		doc.item_name = first["name"]
	if not doc.get("jf_tally_name"):
		doc.jf_tally_name = first["name"]
	doc.jf_tally_uom = first["uom"] or doc.get("jf_tally_uom")
	uom2 = unit(next((r["uom2"] for r in group if r["uom2"]), ""))
	if uom2 and frappe.db.exists("UOM", uom2):
		doc.jf_secondary_uom = uom2
	have = {cstr(x.wip_code).lower() for x in doc.get("jf_station_routes") or []}
	for r in group:
		if r["code"].lower() not in have:
			doc.append("jf_station_routes", {"wip_code": r["code"], "source_station": r["source"] or None,
				"destination_station": r["destination"] or None, "batch": r["batch"] or None})
	lines = {x.product_line for x in doc.get("jf_product_lines") or []}
	for r in group:
		pl = LINES.get(r["line"])
		if pl and pl not in lines and frappe.db.exists("Item Group", pl):
			doc.append("jf_product_lines", {"product_line": pl})
			lines.add(pl)
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
