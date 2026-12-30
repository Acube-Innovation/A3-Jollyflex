"""Heat transfer label master (HTL.xlsx) -> Item master.

	bench --site tally.localhost execute a3_jollyflex.setup.htl_master.run --kwargs "{'path': '/path/HTL.xlsx', 'dry_run': 1}"

Sheet columns: A JF HTL CODE (-> the item's ID), B Manufacturer Part Number (MPN), C Actual Text on Heat Transfer Label
(-> the item name and description), D Brand, E Special Marking, F Application, G Label Text (Short), H Hose Size,
I Label Width, J Color, K Source, L Vendor. B and D-L fill the Jollyflex Master Data fields.

The labels are new items (Tally has only the generic Heat Transfer label, HTL-10); they take its item group and unit.
Runs again safely: a label already at its ID is updated.
"""

from collections import defaultdict

import frappe

from a3_jollyflex.setup.rm_master import s

GENERIC_LABEL = "HTL-10"  # Heat Transfer label from Tally (RM master): group and unit of the new labels
FIELDS = {"jf_mpn": 1, "jf_label_brand": 3, "jf_special_marking": 4, "jf_label_application": 5, "jf_label_text_short": 6,
	"jf_label_hose_size": 7, "jf_label_width": 8, "jf_label_colour": 9, "jf_source": 10, "jf_vendor": 11}
say = lambda m: print("  ·", m, flush=True)


def code(v):
	return str(int(v)) if isinstance(v, float) and v.is_integer() else s(v)


def read(path):
	from openpyxl import load_workbook

	ws = load_workbook(path, data_only=True, read_only=True).worksheets[0]
	rows = []
	for r in ws.iter_rows(min_row=2, values_only=True):
		r = list(r) + [None] * (12 - len(r))
		if not code(r[0]) or not s(r[2]):
			continue
		rows.append({"id": code(r[0]), "name": s(r[2]), **{f: s(r[i]) or None for f, i in FIELDS.items()}})
	ids = [r["id"] for r in rows]
	if dup := {i for i in ids if ids.count(i) > 1}:
		frappe.throw(f"JF HTL CODE repeated in the sheet: {', '.join(sorted(dup))}")
	return rows


def run(path, dry_run=0):
	frappe.set_user("Administrator")
	rows = read(path)
	group, uom = frappe.db.get_value("Item", GENERIC_LABEL, ["item_group", "stock_uom"]) or ("Raw Materials", "Meter")
	plan = defaultdict(list)
	for r in rows:
		if frappe.db.exists("Item", r["id"]):
			plan["update"].append(r["id"])
		else:
			plan["new label"].append(f"{r['id']} {r['name']}")
			if not dry_run:
				frappe.get_doc({"doctype": "Item", "item_code": r["id"], "item_name": r["name"], "item_group": group, "stock_uom": uom,
					"is_stock_item": 1, "is_purchase_item": 1, "is_sales_item": 0, "include_item_in_manufacturing": 1,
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
	doc.update({f: r[f] for f in FIELDS})
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
