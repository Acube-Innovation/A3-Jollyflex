"""Hose spec masters (BookRH.xlsx sheet TALLY25_RH, NVC Hose Spec Summary.xlsx, TH Specification Summary.xlsx) -> Item master.

	bench --site tally.localhost execute a3_jollyflex.setup.rh_master.run --kwargs "{'path': '/path/BookRH.xlsx', 'dry_run': 1}"

Sheet columns: A S.No., B ERP/TALLY SFG Name (the item name; also the item's current ID, from Tally), C Job Order Name
(-> Alias Name), D Spec. # (-> the item's ID and Spec No.), E Brochure Codes, F WP (bar), G BP (bar), H IDOD (mm, ID and
OD run together: 3850 = 38 / 50), I Wt/m (kg/m). Columns K-L are a legend of abbreviations, not items.
The NVC sheet names them Hose Name, JON, ID, WP, BP, Hose IDOD ('9X16') and Hose Wt/m (g, stored as kg/m); columns are found
by header.

One Tally item can carry several job orders (colour, ply, class), so a name can repeat with different Spec #. The first
row of a name gets the Tally item, renamed to its Spec # with its stock history; the others are new items with the same
item name, told apart by ID and Alias Name. Runs again safely: an item already at its ID is updated.
"""

import re
from collections import defaultdict

import frappe
from frappe.utils import cstr, flt

from a3_jollyflex.setup.rm_master import rename, s

say = lambda m: print("  ·", m, flush=True)
# a new hose (no Tally item) goes to the group its name belongs to
GROUPS = (("Thermoplastic", "Thermoplastic Hose"), ("NVC", "NVC Hose"), ("Blast Hose", "Rubber Blast Hose"), ("Air Hose", "Rubber Air Hose"), ("RAS", "Rubber Ras Hose"))


# header (lowercase, spaces collapsed) -> field; the RH and NVC sheets name their columns differently
HEADERS = {
	"name": ("erp/tally sfg name", "hose name"),
	"alias": ("job order name", "jon"),
	"id": ("spec. #", "spec #", "id"),
	"brochure": ("brochure codes",),
	"wp": ("wp (bar)", "wp"),
	"bp": ("bp (bar)", "bp"),
	"idod": ("idod (mmmm)", "idod", "hose idod", "hose idxod", "idxod"),
	"wt_kg": ("wt/m (kg/m)", "hose wt/m (kg)"),
	"wt_g": ("wt/m (g)", "hose wt/m (g)"),
}


def read(path):
	from openpyxl import load_workbook

	ws = load_workbook(path, data_only=True, read_only=True).worksheets[0]
	it = ws.iter_rows(values_only=True)
	header = [s(h).lower() for h in next(it)]
	col = {f: next((header.index(h) for h in names if h in header), None) for f, names in HEADERS.items()}
	if None in (col["name"], col["alias"], col["id"]):
		frappe.throw(f"Hose name, job order name and ID columns not found in the header: {header}")
	get = lambda r, f: r[col[f]] if col[f] is not None and col[f] < len(r) else None
	rows, seen = [], {}
	for r in it:
		if not s(get(r, "name")) or not s(get(r, "id")):
			continue
		wt = flt(get(r, "wt_kg")) or flt(get(r, "wt_g")) / 1000
		row = {"name": s(get(r, "name")), "alias": s(get(r, "alias")), "id": s(get(r, "id")), "brochure": s(get(r, "brochure")),
			"wp": flt(get(r, "wp")) or None, "bp": flt(get(r, "bp")) or None, "idod": idod(get(r, "idod")), "wt": wt or None}
		if row["id"] in seen:
			if seen[row["id"]] != row:
				frappe.throw(f"Spec # {row['id']} is in the sheet twice with different values")
			continue  # the same row repeated
		seen[row["id"]] = row
		rows.append(row)
	return rows


def idod(v):
	"""3850 -> '38 / 50', '0615' -> '6 / 15', 102122 -> '102 / 122', '9X16' -> '9 / 16'; 0 or blank -> None."""
	text = cstr(v).strip()
	if isinstance(v, float) and v.is_integer():
		text = str(int(v))
	if m := re.fullmatch(r"([\d.]+)\s*[xX×]\s*([\d.]+)", text):
		return f"{m.group(1)} / {m.group(2)}"
	if not text.isdigit() or not int(text):
		return text if text and not text.isdigit() else None
	if len(text) % 2:
		return text
	half = len(text) // 2
	return f"{int(text[:half])} / {int(text[half:])}"


def group_for(name):
	return next((g for key, g in GROUPS if key.lower() in name.lower()), "Rubber Industrial Hose")


def run(path, dry_run=0):
	frappe.set_user("Administrator")
	rows = read(path)
	items = {n.lower(): n for n in frappe.db.sql_list("select name from tabItem")}
	# a Tally item the WIP master renamed to one of its route codes: the spec ID wins (the code stays in its Routes table)
	for name, tally in frappe.db.sql("""select i.name, i.jf_tally_name from tabItem i join `tabItem Station Route` r
		on r.parent = i.name and r.parenttype = 'Item' and r.wip_code = i.name where ifnull(i.jf_tally_name, '') != ''"""):
		items.setdefault(tally.lower(), name)
	claimed = {}  # Tally name -> the ID it was renamed to (its first row)
	plan = defaultdict(list)
	for r in rows:
		key = r["name"].lower()
		if frappe.db.exists("Item", r["id"]):
			plan["update"].append(r["id"])
			claimed.setdefault(key, r["id"])
		elif key in items and key not in claimed:
			plan["rename (Tally item -> Spec #)"].append(f"{items[key]} -> {r['id']} ({r['alias']})")
			claimed[key] = r["id"]
			if not dry_run:
				rename(items[key], r["id"])
		else:
			like = claimed.get(key)
			plan["new item" + (" (another job order of a Tally item)" if like else "")].append(
				f"{r['id']} {r['name']} ({r['alias']})" + (f" like {like}" if like else ""))
			if not dry_run:
				make_item(r, like)
		if not dry_run:
			update(r)
	for k, v in plan.items():
		say(f"{k}: {len(v)}")
		for x in v[:8]:
			say(f"     {x}")
	if not dry_run:
		frappe.db.commit()
	return {k: len(v) for k, v in plan.items()}


def make_item(r, like=None):
	"""A job order without its own Tally item: like the Tally item of the same name when there is one."""
	if like and frappe.db.exists("Item", like):
		group, uom, desc = frappe.db.get_value("Item", like, ["item_group", "stock_uom", "description"])
	else:
		group, uom, desc = group_for(r["name"]), "Meter", r["name"]
	frappe.get_doc({"doctype": "Item", "item_code": r["id"], "item_name": r["name"], "item_group": group, "stock_uom": uom,
		"is_stock_item": 1, "include_item_in_manufacturing": 1, "description": desc}).insert(ignore_permissions=True)


def update(r):
	doc = frappe.get_doc("Item", r["id"])
	doc.item_name = r["name"]
	doc.update({"jf_alias_name": r["alias"] or None, "jf_spec_no": r["id"], "jf_brochure_codes": r["brochure"] or None,
		"jf_idod": r["idod"], "jf_wp_bar": r["wp"], "jf_bp_bar": r["bp"], "jf_weight_per_meter": r["wt"]})
	if not doc.get("jf_tally_name"):
		doc.jf_tally_name = r["name"]
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
