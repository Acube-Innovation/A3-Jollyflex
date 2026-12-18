"""Migration of raw materials, rubber compounds and compound BOMs from the Jollyflex Excel masters.

Sources:
- RawMaterial_MASTER.xlsm › RawMaterial: one item per Material Code (the recipes' MCODE); grades / brands of the
  same code go into the description.
- RawMaterial_MASTER.xlsm › WIP-RubberCompounds: compound items, RCM-xxx (master batch) and RCF-xxx (final batch).
- PRT_Template_RH_Mix_Sulphur_*.xlsm › C_<compound> sheets: two-stage recipes. MB = 70 kg of rubber, fillers, oils
  (operation Compound Mixing); FB = the MB + curatives (operation Sulphuring).

Step 1, review (writes a workbook, changes nothing):
	bench --site <site> execute a3_jollyflex.setup.import_compound_boms.review --kwargs "{'rm_master': '...', 'recipes': '...', 'out': '...xlsx'}"
Step 2, import (only after the review is agreed):
	bench --site <site> execute a3_jollyflex.setup.import_compound_boms.run --kwargs "{... same paths ..., 'company': 'Jollyflex Demo'}"
Existing items and BOMs are left alone, so step 2 can be run again.
"""

import re

import frappe
from frappe.utils import flt

MCODE = re.compile(r"^[A-Z]{3}-\d{2,3}$")
UOM = {"kg": "Kg", "gm": "Kg", "mtr": "Meter", "ltr": "Litre"}
TO_KG = {"kg": 1, "gm": 0.001}
COMPOUND_GROUP = "Rubber Compound"
RM_GROUP = "Raw Material"
MB_BATCH_KG = 70


def load(rm_master: str, recipes: str) -> dict:
	import openpyxl

	rm_wb = openpyxl.load_workbook(rm_master, data_only=True, read_only=True)
	rec_wb = openpyxl.load_workbook(recipes, data_only=True, read_only=True)
	issues = []

	materials = {}  # code -> dict
	for r in list(rm_wb["RawMaterial"].iter_rows(values_only=True, min_row=2, max_col=17)):
		code = clean(r[1])
		if not code:
			continue
		name, grade, desc, uom = clean(r[2]), clean(r[4]), clean(r[5]), (clean(r[12]) or "kg").lower()
		m = materials.setdefault(code, {"code": code, "name": name, "uom": uom, "sub_category": clean(r[7]),
			"line": clean(r[8]), "hsn": clean(r[15]), "grades": []})
		if name != m["name"]:
			issues.append(("Material code used for two names", code, f"{m['name']} / {name}", "kept the first"))
		variant = " · ".join(x for x in (grade, desc) if x)
		if variant and variant not in m["grades"]:
			m["grades"].append(variant)

	compounds = {}  # tally name -> code
	for r in rm_wb["WIP-RubberCompounds"].iter_rows(values_only=True, min_row=2, max_col=9):
		if clean(r[1]) and clean(r[2]):
			compounds[clean(r[2])] = clean(r[1])

	boms = []
	for ws in rec_wb.worksheets:
		if not ws.title.startswith("C_") or ws.title == "C_List":
			continue
		boms.extend(parse_recipe(ws, materials, compounds, issues))
	return {"materials": materials, "compounds": compounds, "boms": boms, "issues": issues}


def parse_recipe(ws, materials, compounds, issues):
	compound = ws.title[2:]
	rows = list(ws.iter_rows(values_only=True, max_col=16))
	head = [str(c) for r in rows[:4] for c in r if c and "Rev." in str(c)]
	rev = " ".join(" ".join(head).replace("Doc No:", "").split())
	# each recipe states its own master batch weight: "Batch Weight (70kg)", (85kg), (1kg)…
	weight = next((re.search(r"\(([\d.]+)\s*kg\)", str(c)) for r in rows[:8] for c in r if c and "Batch" in str(c) and "kg)" in str(c)), None)
	batch_kg = flt(weight.group(1)) if weight else MB_BATCH_KG
	if not any(c is not None for r in rows for c in r):
		issues.append(("Recipe sheet is empty", ws.title, "", "no BOM"))
		return []
	stage, lines = "MB", {"MB": [], "FB": []}
	for r in rows:
		text = " ".join(str(c) for c in r if c is not None)
		if "total PHR" in text or "Total PHR" in text:
			stage = "FB"
			continue
		idx = next((i for i, c in enumerate(r) if c and MCODE.match(str(c).strip())), None)
		if idx is None:
			continue
		code, qty, unit = str(r[idx]).strip(), r[idx + 5] if idx + 5 < len(r) else None, clean(r[idx + 6]) if idx + 6 < len(r) else None
		unit = (unit or "").lower()
		if unit not in TO_KG or not isinstance(qty, int | float):
			issues.append(("Recipe line not readable", f"{compound}-{stage}", code, f"qty {qty!r} {unit!r}"))
			continue
		if code not in materials:
			issues.append(("Material code not in RawMaterial master", f"{compound}-{stage}", code, clean(r[idx + 2]) or ""))
		lines[stage].append({"code": code, "material": clean(r[idx + 2]), "qty_kg": round(flt(qty) * TO_KG[unit], 4)})

	out = []
	mb_name, fb_name = f"Rubber Compound {compound}-MB", f"Rubber Compound {compound}-FB"
	mb_total = round(sum(x["qty_kg"] for x in lines["MB"]), 3)
	if lines["MB"] and abs(mb_total - batch_kg) > max(0.5, batch_kg * 0.01):
		issues.append(("Master batch does not add up to its batch weight", f"{compound}-MB", f"{mb_total} kg vs {batch_kg:g} kg", "BOM quantity set to the sum"))
	for stage, item_name, ops in (("MB", mb_name, "Compound Mixing"), ("FB", fb_name, "Sulphuring")):
		if not lines[stage]:
			continue
		item = compounds.get(item_name)
		if not item:
			issues.append(("Compound item not in WIP-RubberCompounds", f"{compound}-{stage}", item_name, "BOM skipped"))
			continue
		items = list(lines[stage])
		if stage == "FB":
			mb_item = compounds.get(mb_name)
			if not mb_item:
				issues.append(("Final batch without its master batch item", f"{compound}-FB", mb_name, "BOM skipped"))
				continue
			items.insert(0, {"code": mb_item, "material": mb_name, "qty_kg": mb_total or batch_kg})
		out.append({"compound": compound, "stage": stage, "item": item, "item_name": item_name, "operation": ops, "rev": rev,
			"quantity": round(sum(x["qty_kg"] for x in items), 3), "items": items})
	return out


def review(rm_master: str, recipes: str, out: str):
	"""Write the review workbook: what would be created, and every line that did not map."""
	import openpyxl

	data = load(rm_master, recipes)
	exists = lambda code: bool(frappe.db.exists("Item", code))
	wb = openpyxl.Workbook()
	ws = wb.active
	ws.title = "Summary"
	new_rm = [m for m in data["materials"].values() if not exists(m["code"])]
	new_cmp = [c for c in data["compounds"].values() if not exists(c)]
	ok_boms = [b for b in data["boms"] if all(x["code"] in data["materials"] or x["code"] in data["compounds"].values() for x in b["items"])]
	summary = [
		("Raw material codes in master", len(data["materials"])), ("…of which new items to create", len(new_rm)),
		("Compound items in master", len(data["compounds"])), ("…of which new items to create", len(new_cmp)),
		("Recipe sheets read", len({b["compound"] for b in data["boms"]})), ("BOMs parsed (MB + FB)", len(data["boms"])),
		("BOMs with every material known", len(ok_boms)), ("Issues to review", len(data["issues"])),
	]
	ws.append(["Check", "Count"])
	for row in summary:
		ws.append(row)
	ws = wb.create_sheet("Issues")
	ws.append(["Issue", "Where", "Value", "Note"])
	for row in data["issues"]:
		ws.append(list(row))
	ws = wb.create_sheet("Raw material items")
	ws.append(["Item code", "Item name", "UOM", "Sub-category", "Line", "HSN", "Grades / brands", "Exists"])
	for m in data["materials"].values():
		ws.append([m["code"], m["name"], UOM.get(m["uom"], m["uom"]), m["sub_category"], m["line"], m["hsn"], "; ".join(m["grades"]), "yes" if exists(m["code"]) else ""])
	ws = wb.create_sheet("Compound items")
	ws.append(["Item code", "Item name", "Exists"])
	for name, code in data["compounds"].items():
		ws.append([code, name, "yes" if exists(code) else ""])
	ws = wb.create_sheet("BOM lines")
	ws.append(["Compound", "Stage", "BOM item", "BOM qty (kg)", "Operation", "Revision", "Material code", "Material", "Qty (kg)", "Known"])
	known = set(data["materials"]) | set(data["compounds"].values())
	for b in data["boms"]:
		for x in b["items"]:
			ws.append([b["compound"], b["stage"], b["item"], b["quantity"], b["operation"], b["rev"], x["code"], x["material"], x["qty_kg"], "yes" if x["code"] in known else "NO"])
	for sheet in wb.worksheets:
		for col in sheet.columns:
			sheet.column_dimensions[col[0].column_letter].width = min(48, max(10, *(len(str(c.value or "")) for c in col)))
		sheet.freeze_panes = "A2"
	wb.save(out)
	for row in summary:
		print(f"{row[1]:5}  {row[0]}")
	return out


def run(rm_master: str, recipes: str, company: str):
	"""Create missing raw material and compound items, then the compound BOMs (submitted, default)."""
	data = load(rm_master, recipes)
	ensure_item_group(COMPOUND_GROUP)
	created = {"items": 0, "boms": 0}
	for m in data["materials"].values():
		if frappe.db.exists("Item", m["code"]):
			continue
		frappe.get_doc({
			"doctype": "Item", "item_code": m["code"], "item_name": m["name"][:140], "item_group": RM_GROUP,
			"stock_uom": UOM.get(m["uom"], "Kg"), "is_stock_item": 1, "include_item_in_manufacturing": 1,
			"jf_tally_name": m["name"], "description": "<br>".join([m["name"], *m["grades"]]),
			"gst_hsn_code": m["hsn"] if frappe.get_meta("Item").has_field("gst_hsn_code") else None,
			"quality_inspection_template": "JF Incoming Raw Material" if frappe.db.exists("Quality Inspection Template", "JF Incoming Raw Material") else None,
		}).insert(ignore_permissions=True)
		created["items"] += 1
	for name, code in data["compounds"].items():
		if frappe.db.exists("Item", code):
			continue
		frappe.get_doc({
			"doctype": "Item", "item_code": code, "item_name": name, "item_group": COMPOUND_GROUP, "stock_uom": "Kg",
			"is_stock_item": 1, "include_item_in_manufacturing": 1, "jf_tally_name": name,
			# every compound mix is a batch on the production sheets
			"has_batch_no": 1, "create_new_batch": 1, "batch_number_series": f"{re.sub(r'[^A-Za-z0-9-]', '', name.split()[-1]) or code}-.YY.MM.-.###",
			"quality_inspection_template": "JF Rubber Compound" if frappe.db.exists("Quality Inspection Template", "JF Rubber Compound") else None,
		}).insert(ignore_permissions=True)
		created["items"] += 1
	known = set(data["materials"]) | set(data["compounds"].values())
	for b in data["boms"]:
		if frappe.db.exists("BOM", {"item": b["item"], "docstatus": 1, "is_active": 1}):
			continue
		if not all(x["code"] in known for x in b["items"]):
			continue  # listed under Issues in the review
		bom = frappe.get_doc({
			"doctype": "BOM", "item": b["item"], "company": company, "quantity": b["quantity"], "uom": "Kg",
			"is_active": 1, "is_default": 1, "rm_cost_as_per": "Valuation Rate", "currency": frappe.get_cached_value("Company", company, "default_currency"),
			"conversion_rate": 1, "with_operations": 1, "description": f"Recipe {b['compound']}-{b['stage']} · {b['rev']}".strip(" ·"),
			"operations": [{"operation": b["operation"], "workstation": frappe.db.get_value("Operation", b["operation"], "workstation"), "time_in_mins": 60}],
			# the MB is mixed, QC-tested and stocked on its own: a final batch consumes it, never its raw materials
			"items": [{"item_code": x["code"], "qty": x["qty_kg"], "uom": frappe.db.get_value("Item", x["code"], "stock_uom"),
				"do_not_explode": 1 if x["code"] in data["compounds"].values() else 0} for x in b["items"]],
		})
		bom.insert(ignore_permissions=True)
		bom.submit()
		created["boms"] += 1
	frappe.db.commit()
	print(created)
	return created


def ensure_item_group(name: str):
	if not frappe.db.exists("Item Group", name):
		parent = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name")
		frappe.get_doc({"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent}).insert(ignore_permissions=True)


def clean(value) -> str | None:
	text = str(value).strip() if value is not None else ""
	return text or None
