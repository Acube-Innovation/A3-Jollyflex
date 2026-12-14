"""Load the Jollyflex item master from the client's Excel masters.

Sources (Documents folder from Jollyflex):
  SFG_MASTER.xlsm      sheets TALLY25_RH / _NVC / _TH / _RS / _MO  -> hoses, rubber sheets, moulded parts
  Fittings_MASTER.xlsm sheet Fittings                             -> end fittings
  DELIVERY_Orders/     (optional) kg and metres per roll, to fill weight per metre the master leaves blank

Rules
  * One item per Tally stock-item name. The Job Order Names under it are kept in jf_job_order_names.
  * Fittings: one item per Material Code. Rows sharing a code (Universal second choice, SS304/SS316)
    are kept together; the SKU / batch values go in the description.
  * Item code: fittings keep the Material Code, moulded parts the JF SKU; hoses and sheets get
    JF-RH-0001, JF-NVC-0001, JF-TH-0001, JF-RS-0001 (allocated once, kept on re-runs).
  * Stock unit: plain hose and rubber sheet in Meter; fixed-length hose ("...x20m") and hose with
    fittings in Nos (fixed length also gets a Meter conversion); moulded parts Nos; fittings Nos / Set.
  * Re-runnable: an existing item (matched by jf_tally_name, or by code for fittings / moulded parts)
    is updated, never duplicated. Items are never deleted.

Run (dry run writes a preview CSV and changes nothing):
  bench --site jollyflex.localhost execute a3_jollyflex.setup.item_master.load \
    --kwargs "{'source_dir': '/home/acubeadmin/Project/JollyFlex/Documents', 'dry_run': 1}"
"""

import csv
import os
import re
import statistics
import warnings
from collections import OrderedDict, defaultdict

import frappe
from frappe.utils import cint, flt

HOSE_SHEETS = [
	# sheet, item group, code prefix
	("TALLY25_RH", "Rubber Hoses", "JF-RH-"),
	("TALLY25_NVC", "NVC Hoses", "JF-NVC-"),
	("TALLY25_TH", "Thermoplastic Hose", "JF-TH-"),
	("TALLY25_RS", "Rubber Sheets", "JF-RS-"),
]
MO_GROUP = "Moulded Parts"
FITTINGS_GROUP = "End Fittings"
PRODUCTS = "Products"

LENGTH_RE = re.compile(r"x\s*(\d+(?:\.\d+)?)\s*(cm|m)\b", re.I)


def clean(value) -> str:
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		value = int(value)
	return re.sub(r"\s+", " ", str(value)).strip()


def num(value) -> float:
	try:
		return float(str(value).strip())
	except (TypeError, ValueError):
		return 0.0


def fixed_length_m(name: str) -> float:
	"""Length in metres when the name fixes it, e.g. 'NVC Air Hose 1/2"x20m' -> 20."""
	m = LENGTH_RE.search(name)
	if not m:
		return 0.0
	length = float(m.group(1))
	return length / 100 if m.group(2).lower() == "cm" else length


def id_od(value) -> str:
	"""'0615' -> 'ID 6 / OD 15 mm'; '102127' -> 'ID 102 / OD 127 mm'."""
	s = clean(value)
	if not s.isdigit() or s in ("0",):
		return ""
	if len(s) == 3:
		s = "0" + s  # leading zero lost in Excel
	if len(s) not in (4, 6):
		return ""
	half = len(s) // 2
	return f"ID {int(s[:half])} / OD {int(s[half:])} mm"


def _workbook(path):
	import openpyxl

	with warnings.catch_warnings():
		warnings.simplefilter("ignore")
		return openpyxl.load_workbook(path, read_only=True, data_only=True)


# ---------------------------------------------------------------- parse


def parse_hoses(sfg_path) -> list[dict]:
	wb = _workbook(sfg_path)
	items = []
	for sheet, group, prefix in HOSE_SHEETS:
		rows = list(wb[sheet].iter_rows(values_only=True))[1:]
		by_name: OrderedDict[str, list] = OrderedDict()
		for r in rows:
			name = clean(r[1]) if len(r) > 1 else ""
			if name:
				by_name.setdefault(name, []).append(r)
		for name, rs in by_name.items():
			first = lambda col: next((clean(r[col]) for r in rs if len(r) > col and clean(r[col]) not in ("", "0")), "")  # noqa: E731
			jobs = list(OrderedDict.fromkeys(clean(r[2]) for r in rs if clean(r[2])))
			item = {
				"source": sheet,
				"tally_name": name,
				"item_group": group,
				"prefix": prefix,
				"item_code": None,
				"job_orders": jobs,
				"spec_no": "",
				"specs": [],
				"wt_per_m": 0.0,
			}
			if sheet == "TALLY25_RS":
				sizes = list(OrderedDict.fromkeys(f"{clean(r[4])} x {clean(r[5])} mm" for r in rs if clean(r[4]) and clean(r[5])))
				if sizes:
					item["specs"].append("Thickness x width: " + ", ".join(sizes))
				item["wt_per_m"] = num(first(6))
			else:
				item["spec_no"] = first(3)
				if first(4):
					item["specs"].append(f"Ref. {first(4)}")
				if first(5):
					item["specs"].append(f"WP {first(5)} bar")
				if first(6):
					item["specs"].append(f"BP {first(6)} bar")
				size = id_od(first(7))
				if size:
					item["specs"].append(size)
				item["wt_per_m"] = num(first(8))
			items.append(item)

	for r in list(wb["TALLY25_MO"].iter_rows(values_only=True))[1:]:
		name = clean(r[2]) if len(r) > 2 else ""
		if not name:
			continue
		specs = [s for s in (clean(r[4]),) if s and s != name]
		suited = clean(r[5]).replace(" ", ", ") if len(r) > 5 else ""
		if suited and suited != clean(r[1]):
			specs.append(f"Suits: {suited}")
		items.append(
			{
				"source": "TALLY25_MO",
				"tally_name": name,
				"item_group": MO_GROUP,
				"prefix": None,
				"item_code": clean(r[1]),
				"part_type": clean(r[3]),
				"job_orders": [],
				"spec_no": "",
				"specs": specs,
				"wt_per_m": 0.0,
			}
		)
	return items


def parse_fittings(fittings_path) -> list[dict]:
	wb = _workbook(fittings_path)
	rows = [r for r in list(wb["Fittings"].iter_rows(values_only=True))[1:] if len(r) > 2 and clean(r[2])]
	by_code: OrderedDict[str, list] = OrderedDict()
	for r in rows:
		code = clean(r[1])
		if code:
			by_code.setdefault(code, []).append(r)

	name_count = defaultdict(int)
	for rs in by_code.values():
		name_count[clean(rs[0][2])] += 1

	items = []
	for code, rs in by_code.items():
		name = clean(rs[0][2])
		skus = list(OrderedDict.fromkeys(clean(r[4]) for r in rs if clean(r[4])))
		notes = list(OrderedDict.fromkeys(clean(r[5]) for r in rs if clean(r[5])))
		uom = "Set" if clean(rs[0][6]).lower() == "set" else "Nos"
		item_name = name
		if name_count[name] > 1 and skus:
			# Tally keeps these as batches of one stock item; in ERPNext each code is its own item
			item_name = f"{name} [{skus[0]}]"
		specs = []
		if skus:
			specs.append("Variant: " + ", ".join(skus))
		specs += notes
		items.append(
			{
				"source": "Fittings",
				"tally_name": name,
				"item_name": item_name,
				"item_group": FITTINGS_GROUP,
				"prefix": None,
				"item_code": code,
				"job_orders": [],
				"spec_no": "",
				"specs": specs,
				"wt_per_m": 0.0,
				"uom": uom,
			}
		)
	return items


def weights_from_delivery_orders(do_dir) -> dict[str, list[float]]:
	"""kg per metre per Tally name, read from the MTR and KG (per roll) columns of delivery orders."""
	samples = defaultdict(list)
	if not do_dir or not os.path.isdir(do_dir):
		return samples
	for dirpath, _dirs, files in os.walk(do_dir):
		for f in files:
			if not f.endswith(".xlsx") or f.startswith("~$") or "Template" in f:
				continue
			try:
				ws = _workbook(os.path.join(dirpath, f)).worksheets[0]
			except Exception:
				continue
			mtr_col = kg_col = None
			for r in ws.iter_rows(max_row=120, values_only=True):
				cells = [clean(c).upper() for c in r]
				if "MTR" in cells and "KG" in cells:
					mtr_col, kg_col = cells.index("MTR"), cells.index("KG")
					continue
				if mtr_col is None or len(r) <= max(mtr_col, kg_col):
					continue
				if not isinstance(r[0], (int, float)) or not isinstance(r[1], str):
					continue
				mtr, kg = num(r[mtr_col]), num(r[kg_col])
				if mtr > 0 and kg > 0 and 0.01 <= kg / mtr <= 50:
					samples[clean(r[1])].append(kg / mtr)
	return samples


# ---------------------------------------------------------------- load


def ensure_item_groups(dry_run):
	if frappe.db.exists("Item Group", "NBR Hoses") and not frappe.db.exists("Item Group", "NVC Hoses"):
		if not dry_run:
			frappe.rename_doc("Item Group", "NBR Hoses", "NVC Hoses", force=True)
	if not dry_run and not cint(frappe.db.get_value("Item Group", PRODUCTS, "is_group")):
		frappe.db.set_value("Item Group", PRODUCTS, "is_group", 1)
	wanted = [(g, PRODUCTS) for _s, g, _p in HOSE_SHEETS] + [(MO_GROUP, PRODUCTS), (FITTINGS_GROUP, "All Item Groups")]
	for name, parent in wanted:
		if not frappe.db.exists("Item Group", name) and not dry_run:
			frappe.get_doc({"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent, "is_group": 0}).insert()


def next_code(prefix, taken) -> str:
	existing = frappe.get_all("Item", filters={"name": ["like", f"{prefix}%"]}, pluck="name")
	nums = [cint(c[len(prefix):]) for c in existing + list(taken) if c.startswith(prefix) and c[len(prefix):].isdigit()]
	return f"{prefix}{(max(nums) if nums else 0) + 1:04d}"


def resolve_codes(items):
	taken = set()
	for it in items:
		if it["item_code"]:
			it["existing"] = frappe.db.exists("Item", it["item_code"])
			continue
		existing = frappe.db.get_value(
			"Item", {"jf_tally_name": it["tally_name"], "item_group": it["item_group"]}, "name"
		)
		it["existing"] = existing
		it["item_code"] = existing or next_code(it["prefix"], taken)
		taken.add(it["item_code"])


def build(it, do_weights) -> dict:
	name = it.get("item_name") or it["tally_name"]
	length = fixed_length_m(it["tally_name"])
	with_fittings = "with fitting" in it["tally_name"].lower()

	if it["source"] == "Fittings":
		stock_uom = it["uom"]
	elif it["source"] == "TALLY25_MO" or length or with_fittings:
		stock_uom = "Nos"
	else:
		stock_uom = "Meter"

	wt, wt_source = it["wt_per_m"], "master" if it["wt_per_m"] else ""
	if not wt and do_weights.get(it["tally_name"]):
		wt, wt_source = round(statistics.median(do_weights[it["tally_name"]]), 3), "delivery orders"

	weight_per_unit = 0.0
	if wt and stock_uom == "Meter":
		weight_per_unit = wt
	elif wt and length:
		weight_per_unit = round(wt * length, 3)

	specs = list(it["specs"])
	if wt and it["source"] != "Fittings":
		specs.append(f"{wt:g} kg/m")
	description = " · ".join(specs) or name

	uoms = [{"uom": stock_uom, "conversion_factor": 1}]
	if length and stock_uom == "Nos":
		uoms.append({"uom": "Meter", "conversion_factor": round(1 / length, 9)})

	return {
		"item_code": it["item_code"],
		"item_name": name[:140],
		"item_group": it["item_group"],
		"stock_uom": stock_uom,
		"description": description,
		"is_stock_item": 1,
		"include_item_in_manufacturing": 1,
		"is_sales_item": 1,
		"is_purchase_item": 1 if it["source"] == "Fittings" else 0,
		"weight_per_unit": weight_per_unit,
		"weight_uom": "Kg" if weight_per_unit else None,
		"jf_tally_name": it["tally_name"],
		"jf_spec_no": it["spec_no"],
		"jf_job_order_names": "\n".join(it["job_orders"]),
		"uoms": uoms,
		"_weight_source": wt_source if weight_per_unit else "",
		"_length_m": length,
		"_action": "update" if it["existing"] else "create",
		"_source": it["source"],
	}


def upsert(row):
	data = {k: v for k, v in row.items() if not k.startswith("_")}
	uoms = data.pop("uoms")
	if row["_action"] == "update":
		doc = frappe.get_doc("Item", row["item_code"])
		if doc.stock_uom != data["stock_uom"] and frappe.db.exists("Stock Ledger Entry", {"item_code": doc.name}):
			data.pop("stock_uom")  # cannot change once stock exists
		doc.update(data)
		have = {d.uom for d in doc.uoms}
		for u in uoms:
			if u["uom"] not in have:
				doc.append("uoms", u)
		doc.save()
	else:
		doc = frappe.get_doc({"doctype": "Item", **data, "uoms": uoms})
		doc.insert()
	return doc.name


def load(source_dir, dry_run=1, preview_csv=None, use_delivery_orders=1):
	"""Parse the masters, then create / update items. dry_run=1 only writes the preview CSV."""
	dry_run = cint(dry_run)
	sfg = os.path.join(source_dir, "SFG_MASTER.xlsm")
	fittings = os.path.join(source_dir, "Fittings_MASTER.xlsm")
	do_dir = os.path.join(source_dir, "DELIVERY_Orders") if cint(use_delivery_orders) else None

	items = parse_hoses(sfg) + parse_fittings(fittings)
	do_weights = weights_from_delivery_orders(do_dir)

	ensure_item_groups(dry_run)
	resolve_codes(items)
	rows = [build(it, do_weights) for it in items]

	preview_csv = preview_csv or os.path.join(source_dir, "..", "docs", "data", "item_master_preview.csv")
	os.makedirs(os.path.dirname(preview_csv), exist_ok=True)
	cols = ["_action", "_source", "item_code", "item_name", "item_group", "stock_uom", "_length_m",
		"weight_per_unit", "_weight_source", "description", "jf_spec_no", "jf_job_order_names"]
	with open(preview_csv, "w", newline="") as fh:
		w = csv.writer(fh)
		w.writerow([c.lstrip("_") for c in cols])
		for r in rows:
			w.writerow([str(r.get(c) or "").replace("\n", " | ") for c in cols])

	summary = defaultdict(lambda: defaultdict(int))
	for r in rows:
		summary[r["item_group"]][r["_action"]] += 1
		summary[r["item_group"]][r["stock_uom"]] += 1
		if r["weight_per_unit"]:
			summary[r["item_group"]]["weight:" + r["_weight_source"]] += 1

	errors = []
	if not dry_run:
		for r in rows:
			try:
				upsert(r)
			except Exception as e:
				errors.append((r["item_code"], r["item_name"], str(e)[:200]))
				frappe.db.rollback()
			else:
				frappe.db.commit()

	result = {
		"dry_run": dry_run,
		"items": len(rows),
		"preview_csv": os.path.abspath(preview_csv),
		"by_group": {g: dict(v) for g, v in summary.items()},
		"errors": errors,
	}
	print(frappe.as_json(result))
	return result
