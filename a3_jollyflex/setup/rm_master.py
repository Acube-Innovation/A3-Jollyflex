"""Raw material master (RM_<date>.xlsx) -> Item master.

	bench --site tally.localhost execute a3_jollyflex.setup.rm_master.run --kwargs "{'path': '/path/RM_261230.xlsx', 'dry_run': 1}"

Sheet columns: A S/N, B Material Code, C ERP/TALLY Stock Item Name (the item's current ID, from Tally), D Alias Name,
E Item Description, F Item Category, G Item Sub-Category, H Item Group (line), I UoM (Tally), J Alternate UoM,
K Formulation / Spec / BOM Name, L Available Grades/Brands ("//" between them), M (empty), N Stock Item Name (NEW), O ID.

- Each item is renamed from its Tally name (C) to its ID (O) and named N; the other columns fill the Raw Material Master
  section, and L also becomes rows of the Brands / Grades table.
- A variant's ID is its family's ID plus "-n" (BDW-10-1). The family's row (BDW-10) becomes a new template with one
  attribute, Specification, whose value is what N adds to the template's name ("1.2mm"). The Tally item, which carries
  the stock history, becomes the first variant (-1); the other variants are new items. ERPNext refuses to turn an item
  with stock into a variant from the form, so that link is written directly.
- Runs again safely: an item already at its ID is updated, not renamed.
"""

import re
from collections import defaultdict

import frappe
from frappe.utils import cstr

from a3_jollyflex.setup.tally_import import UOMS

ATTRIBUTE = "Specification"
GROUP_BY_CATEGORY = {"RM": "Raw Materials", "CNS": "Consumables"}
# the sheet repeats two IDs; these rows are the next widths of the Embossed Plastic Film (Thick) family
ID_FIXES = {"Embossed Plastic Film (Thick)-1300w": "CNS-13-6", "Embossed Plastic Film (Thick)-1400w": "CNS-13-7"}
say = lambda m: print("  ·", m, flush=True)


def s(v):
	return re.sub(r"\s+", " ", cstr(v)).strip()


def read(path):
	from openpyxl import load_workbook

	ws = load_workbook(path, data_only=True, read_only=True).worksheets[0]
	rows = []
	for r in ws.iter_rows(min_row=2, values_only=True):
		r = list(r) + [None] * (15 - len(r))
		if not s(r[14]):
			continue
		row = {"sn": r[0], "code": s(r[1]), "old": s(r[2]), "alias": s(r[3]), "description": cstr(r[4]).strip(), "category": s(r[5]),
			"sub_category": s(r[6]), "line": s(r[7]), "uom": s(r[8]), "alt_uom": s(r[9]), "spec": s(r[10]), "grades": cstr(r[11]).strip(),
			"name": s(r[13]), "id": s(r[14])}
		if row["name"] in ID_FIXES:  # its Material Code was wrong with the ID: take the family's
			row["id"] = ID_FIXES[row["name"]]
			row["code"] = row["id"].rsplit("-", 1)[0]
		rows.append(row)
	ids = [r["id"] for r in rows]
	dup = {i for i in ids if ids.count(i) > 1}
	if dup:
		frappe.throw(f"IDs repeated in the sheet: {', '.join(sorted(dup))}")
	return rows


def families(rows):
	"""{template id: [variant rows sorted by n]} for every ID that other IDs extend with -n."""
	by_id = {r["id"]: r for r in rows}
	fam = defaultdict(list)
	for r in rows:
		m = re.fullmatch(r"(.+)-(\d+)", r["id"])
		if m and m.group(1) in by_id:
			fam[m.group(1)].append((int(m.group(2)), r))
	return {k: [r for _n, r in sorted(v, key=lambda x: x[0])] for k, v in fam.items()}


def spec_value(template_name, row):
	if row["name"].lower().startswith(template_name.lower() + "-"):
		return row["name"][len(template_name) + 1:].strip()
	return row["grades"] or row["id"].rsplit("-", 1)[1]


def run(path, dry_run=0):
	frappe.set_user("Administrator")
	rows = read(path)
	fam = families(rows)
	variant_ids = {r["id"] for v in fam.values() for r in v}
	by_id = {r["id"]: r for r in rows}
	items = {n.lower(): n for n in frappe.db.sql_list("select name from tabItem")}
	plan = defaultdict(list)

	# templates and their attribute values
	values = []
	for tid, variants in fam.items():
		for v in variants:
			v["spec_value"] = spec_value(by_id[tid]["name"], v)
			values.append(v["spec_value"])
		dup = {x["spec_value"] for x in variants if [y["spec_value"] for y in variants].count(x["spec_value"]) > 1}
		if dup:
			frappe.throw(f"{tid}: two variants with the same Specification {dup}")
	if not dry_run:
		ensure_attribute(values)

	for tid, variants in fam.items():
		t = by_id[tid]
		source = items.get(t["old"].lower())  # the Tally item: becomes the first variant
		first = variants[0]
		if source and source != first["id"] and not frappe.db.exists("Item", first["id"]):
			plan["rename (Tally item -> first variant)"].append(f"{source} -> {first['id']}")
			if not dry_run:
				rename(source, first["id"])
		if not frappe.db.exists("Item", tid):
			plan["new template"].append(f"{tid} {t['name']}")
			if not dry_run:
				make_template(t, first["id"] if frappe.db.exists("Item", first["id"]) else None)
		if not dry_run:
			update(t)
		for v in variants:
			exists = frappe.db.exists("Item", v["id"])
			plan["update variant" if exists else "new variant"].append(f"{v['id']} {v['name']} [{v['spec_value']}]")
			if dry_run:
				continue
			if not exists:
				make_variant(tid, v)
			link_variant(tid, v["id"], v["spec_value"])
			update(v)

	for r in rows:
		if r["id"] in variant_ids or r["id"] in fam:
			continue
		source = items.get(r["old"].lower())
		if frappe.db.exists("Item", r["id"]):
			plan["update"].append(r["id"])
		elif source:
			plan["rename"].append(f"{source} -> {r['id']}")
			if not dry_run:
				rename(source, r["id"])
		else:
			plan["new item"].append(f"{r['id']} {r['name']}")
			if not dry_run:
				make_item(r)
		if not dry_run:
			update(r)

	for k, v in plan.items():
		say(f"{k}: {len(v)}")
		for x in v[:6]:
			say(f"     {x}")
	if not dry_run:
		frappe.db.commit()
	return {k: len(v) for k, v in plan.items()}


def ensure_attribute(values):
	if frappe.db.exists("Item Attribute", ATTRIBUTE):
		attr = frappe.get_doc("Item Attribute", ATTRIBUTE)
	else:
		attr = frappe.new_doc("Item Attribute")
		attr.attribute_name = ATTRIBUTE
	have = {cstr(v.attribute_value).lower() for v in attr.item_attribute_values}
	for v in dict.fromkeys(values):
		if v.lower() not in have:
			attr.append("item_attribute_values", {"attribute_value": v, "abbr": v})
			have.add(v.lower())
	attr.flags.ignore_permissions = True
	attr.save()


def rename(old, new):
	frappe.rename_doc("Item", old, new, force=True, show_alert=False)
	frappe.db.commit()


def base_item(r, item_group, stock_uom):
	return {"doctype": "Item", "item_code": r["id"], "item_name": r["name"], "item_group": item_group, "stock_uom": stock_uom,
		"is_stock_item": 1, "include_item_in_manufacturing": 1, "description": r["description"] or r["name"]}


def uom_of(r):
	return UOMS.get(r["uom"].lower(), r["uom"] or "Nos")


def make_item(r):
	frappe.get_doc(base_item(r, GROUP_BY_CATEGORY.get(r["category"], "All Item Groups"), uom_of(r))).insert(ignore_permissions=True)


def make_template(t, like=None):
	group, uom = frappe.db.get_value("Item", like, ["item_group", "stock_uom"]) if like else (GROUP_BY_CATEGORY.get(t["category"], "All Item Groups"), uom_of(t))
	doc = frappe.get_doc({**base_item(t, group, uom), "has_variants": 1, "variant_based_on": "Item Attribute",
		"attributes": [{"attribute": ATTRIBUTE}]})
	doc.insert(ignore_permissions=True)


def make_variant(tid, v):
	from erpnext.controllers.item_variant import create_variant

	doc = create_variant(tid, {ATTRIBUTE: v["spec_value"]})
	doc.item_code = v["id"]
	doc.item_name = v["name"]
	doc.description = v["description"] or v["name"]
	doc.insert(ignore_permissions=True)


def link_variant(tid, item, value):
	"""The Tally item has stock, so ERPNext's form refuses to make it a variant; write the link and its attribute row."""
	if frappe.db.get_value("Item", item, "variant_of") == tid:
		return
	frappe.db.set_value("Item", item, {"variant_of": tid, "variant_based_on": "Item Attribute", "has_variants": 0}, update_modified=False)
	frappe.db.delete("Item Variant Attribute", {"parent": item, "parenttype": "Item"})
	frappe.get_doc({"doctype": "Item Variant Attribute", "parent": item, "parenttype": "Item", "parentfield": "attributes", "idx": 1,
		"attribute": ATTRIBUTE, "attribute_value": value, "variant_of": tid}).db_insert()


def update(r):
	doc = frappe.get_doc("Item", r["id"])
	doc.item_name = r["name"]
	if r["description"]:
		doc.description = r["description"]
	alt = UOMS.get(r["alt_uom"].lower(), r["alt_uom"]) if r["alt_uom"] else None
	doc.update({"jf_material_code": r["code"], "jf_alias_name": r["alias"] or None, "jf_formulation_spec": r["spec"] or None,
		"jf_available_grades": r["grades"] or None, "jf_rm_item_group": r["line"] or None, "jf_item_category": r["category"] or None,
		"jf_item_sub_category": r["sub_category"] or None, "jf_tally_uom": r["uom"] or None,
		"jf_alternate_uom": alt if alt and frappe.db.exists("UOM", alt) else None})
	if not doc.get("jf_tally_name") and r["old"]:
		doc.jf_tally_name = r["old"]
	have = {(cstr(x.grade)).lower() for x in doc.get("jf_brand_grades") or []}
	for g in [x.strip() for x in re.split(r"//", r["grades"]) if x.strip()]:
		if g.lower() not in have:
			doc.append("jf_brand_grades", {"grade": g, "remarks": "RM master"})
			have.add(g.lower())
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save()
