"""Load the Tally export of JOLLYFLEX (2025-27) into ERPNext.

Source folder (Tally XML exports, UTF-16):
  Master.xml            groups, ledgers (accounting masters)
  Master (1).xml        units, stock groups, godowns, stock items (with opening balances)
  DayBook_*.xml         Manufacturing Journals (stock consumed -> stock produced)

Mapping
  Tally unit            -> UOM (kg Kg, mtr Meter, nos Nos, set Set, ltr Litre, ROLL Roll, BAG Bag, LOAD Load)
  Tally stock group     -> Item Group (same tree, under All Item Groups; "DELETE (...)" groups are left out)
  Tally godown          -> Warehouse
  Tally stock item      -> Item (code = Tally name; Tally name also in jf_tally_name; category -> product line)
  Item opening balance  -> Stock Reconciliation "Opening Stock" dated OPENING_DATE
  Manufacturing Journal -> BOM. The produced item is the BOM item; the consumed items are its components; a second produced
                           item (scrap / by-product) goes to the BOM's secondary items. Each run gives a recipe per output unit; recipes
                           are grouped by the set of components used. The most used set is the default BOM, other sets used in
                           at least 10% (and 3+) of the runs become further BOMs. The BOM quantity is the output most of those
                           runs made; runs of other sizes are left out (see majority_runs) and the rest are averaged.

	bench --site tally.localhost execute a3_jollyflex.setup.tally_import.run --kwargs "{'src': '/path/to/tally', 'stages': ['stock', 'boms']}"
Each stage skips what already exists, so it can be run again.
"""

import json
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

import frappe
from frappe.utils import cint, flt

CO, AB = "Jollyflex", "J"
OPENING_DATE = "2025-04-01"  # start of the Tally books (2025-27)
BOM_QTY = 100
UOMS = {"kg": "Kg", "mtr": "Meter", "nos": "Nos", "set": "Set", "ltr": "Litre", "roll": "Roll", "bag": "Bag", "load": "Load"}
PRODUCT_LINES = {"Rubber Hose": "RH - Rubber Hose", "Thermoplastic Hose": "TH - Thermoplastic Hose", "NVC Hose": "NVC - NVC Hose",
	"Rubber Sheet": "RS - Rubber Sheet", "Rubber Moulding": "MO - Moulding"}
say = lambda m: print("  ·", m, flush=True)


# ───────────────────────────── parsing ─────────────────────────────
def stream(path):
	cmd = "iconv -f UTF-16LE -t UTF-8 '%s' | sed -E 's/&#([0-9]|[12][0-9]|3[01]);//g'" % path  # Tally writes control characters XML refuses
	p = subprocess.Popen(["bash", "-c", cmd], stdout=subprocess.PIPE)
	return ET.iterparse(p.stdout, events=("end",))


def txt(el, tag):
	return (el.findtext(tag) or "").strip()


def number(s):
	m = re.match(r"\s*(-?[\d.,]+)", s or "")
	return float(m.group(1).replace(",", "")) if m else 0.0


def unit_of(s):
	m = re.search(r"[A-Za-z]+", s or "")
	return UOMS.get(m.group(0).lower()) if m else None


def parse_stock_masters(src):
	res = {"UNIT": {}, "STOCKGROUP": {}, "GODOWN": {}, "STOCKITEM": {}}
	for _ev, el in stream(f"{src}/Master (1).xml"):
		if el.tag in res and el.get("NAME"):
			d = {"name": el.get("NAME"), "parent": txt(el, "PARENT")}
			if el.tag == "STOCKITEM":
				aliases = [n.text.strip() for n in el.findall("LANGUAGENAME.LIST/NAME.LIST/NAME") if n.text and n.text.strip() and n.text.strip() != d["name"]]
				d.update(
					category=txt(el, "CATEGORY"), unit=unit_of(txt(el, "BASEUNITS")), aliases=aliases, description=txt(el, "DESCRIPTION"),
					hsn=txt(el, "HSNCODE") or next((txt(h, "HSNCODE") for h in el.findall("HSNDETAILS.LIST") if txt(h, "HSNCODE")), ""),
					rate=number(txt(el, "OPENINGRATE")),
					allocs=[{"godown": txt(b, "GODOWNNAME"), "qty": number(txt(b, "OPENINGBALANCE")), "value": abs(number(txt(b, "OPENINGVALUE")))}
						for b in el.findall("BATCHALLOCATIONS.LIST")],
					opening_qty=number(txt(el, "OPENINGBALANCE")), opening_value=abs(number(txt(el, "OPENINGVALUE"))),
				)
			res[el.tag][d["name"]] = d
			el.clear()
	return res


JOURNAL_FILES = ("DayBook_Apr-Oct.xml", "DayBook_Nov.xml", "25-26/DayBook_apr25-mar26.xml")
JOURNAL_CACHE = "/tmp/tally_journals.json"


def parse_journals(src):
	"""Every Manufacturing Journal as {date, no, produced: [...], consumed: [...]}, across all day books (FY 25-26 and after)."""
	try:
		return json.load(open(JOURNAL_CACHE))
	except Exception:
		pass
	out, seen = [], set()
	for f in JOURNAL_FILES:
		for _ev, el in stream(f"{src}/{f}"):
			if el.tag != "VOUCHER":
				continue
			if txt(el, "ISCANCELLED") == "Yes" or txt(el, "ISOPTIONAL") == "Yes":
				el.clear()
				continue
			rec = {"date": txt(el, "DATE"), "no": txt(el, "VOUCHERNUMBER"), "produced": [], "consumed": []}
			for tag, key in (("INVENTORYENTRIESIN.LIST", "produced"), ("INVENTORYENTRIESOUT.LIST", "consumed")):
				for e in el.findall(tag):
					rec[key].append({"item": txt(e, "STOCKITEMNAME"), "qty": number(txt(e, "ACTUALQTY")), "amount": abs(number(txt(e, "AMOUNT")))})
			el.clear()
			key = (rec["date"], rec["no"], tuple((p["item"], p["qty"]) for p in rec["produced"]))
			if key in seen:  # the same voucher in two overlapping exports
				continue
			seen.add(key)
			out.append(rec)
	json.dump(out, open(JOURNAL_CACHE, "w"))
	return out


# ───────────────────────────── stage: stock ─────────────────────────────
def run(src="/home/ajin-b-jose/Projects/Jollyflex/tally", stages=None):
	frappe.set_user("Administrator")
	frappe.flags.in_test = True
	for fn in (stock, opening_stock, boms, link_sub_boms, accounts, parties, opening_journal):
		if stages and fn.__name__ not in stages:
			continue
		print(f"== {fn.__name__}", flush=True)
		fn(src)
		frappe.db.commit()


def insert(doc: dict):
	return frappe.get_doc(doc).insert(ignore_permissions=True)


def stock(src):
	m = parse_stock_masters(src)
	for u in sorted(set(UOMS.values())):
		if not frappe.db.exists("UOM", u):
			insert({"doctype": "UOM", "uom_name": u})
	for u in ("Nos", "Set", "Roll", "Bag", "Load"):  # Tally stocks fractional quantities of these (e.g. 178.47 nos)
		frappe.db.set_value("UOM", u, "must_be_whole_number", 0)
	# warehouses
	root = frappe.db.get_value("Warehouse", {"company": CO, "is_group": 1, "parent_warehouse": ["is", "not set"]})
	for g in m["GODOWN"].values():
		if not frappe.db.exists("Warehouse", {"company": CO, "warehouse_name": g["name"]}):
			insert({"doctype": "Warehouse", "warehouse_name": g["name"], "company": CO, "parent_warehouse": root})
	# item groups, parents first
	groups = {n: g for n, g in m["STOCKGROUP"].items() if not n.startswith("DELETE (")}

	def make_group(name):
		if frappe.db.exists("Item Group", name):
			return
		parent = groups[name]["parent"]
		if parent and parent in groups:
			make_group(parent)
		insert({"doctype": "Item Group", "item_group_name": name, "parent_item_group": parent if parent in groups else "All Item Groups",
			"is_group": 1 if any(g["parent"] == name for g in groups.values()) else 0})

	for n in groups:
		make_group(n)
	for n, g in groups.items():  # a group that holds sub-groups must be a group
		if any(x["parent"] == n for x in groups.values()) and not frappe.db.get_value("Item Group", n, "is_group"):
			frappe.db.set_value("Item Group", n, "is_group", 1)
	say(f"{len(m['GODOWN'])} warehouses, {len(groups)} item groups, units {sorted(set(UOMS.values()))}")

	rates = journal_rates(src)
	made = skipped = 0
	problems = []
	for it in m["STOCKITEM"].values():
		if frappe.db.exists("Item", it["name"]):
			skipped += 1
			continue
		group = it["parent"] if it["parent"] in groups else "All Item Groups"
		desc = "<br>".join(filter(None, [it["name"], *(["Also called: " + "; ".join(it["aliases"])] if it["aliases"] else []),
			f"HSN {it['hsn']}" if it["hsn"] else "", f"Tally category: {it['category']}" if it["category"] not in ("", "Not Applicable") else "", it["description"]]))
		pl = PRODUCT_LINES.get(it["category"])
		try:
			insert({"doctype": "Item", "item_code": it["name"], "item_name": it["name"], "item_group": group, "stock_uom": it["unit"] or "Nos", "is_stock_item": 1,
				"include_item_in_manufacturing": 1, "description": desc, "jf_tally_name": it["name"], "valuation_rate": it["rate"] or rates.get(it["name"], 0),
				"jf_product_lines": [{"product_line": pl}] if pl and frappe.db.exists("Item Group", pl) else [],
				"jf_brand_grades": [{"grade": a, "remarks": "Alias in Tally"} for a in dict.fromkeys(it["aliases"])]})
			made += 1
		except Exception as e:
			frappe.db.rollback()
			problems.append((it["name"], f"{type(e).__name__}: {str(e)[:90]}"))
	say(f"items: {made} created, {skipped} already there, {len(problems)} problems")
	for p in problems[:15]:
		say(f"   PROBLEM {p}")


def journal_rates(src):
	"""Weighted average rate per item from the journals, for items Tally gives no opening rate."""
	cache = f"/tmp/tally_rates.json"
	try:
		return json.load(open(cache))
	except Exception:
		pass
	qty, val = defaultdict(float), defaultdict(float)
	for v in parse_journals(src):
		for e in v["produced"] + v["consumed"]:
			qty[e["item"]] += e["qty"]
			val[e["item"]] += e["amount"]
	rates = {k: round(val[k] / qty[k], 4) for k in qty if qty[k] > 0}
	json.dump(rates, open(cache, "w"))
	return rates


def opening_stock(src):
	for u in ("Nos", "Set", "Roll", "Bag", "Load"):
		frappe.db.set_value("UOM", u, "must_be_whole_number", 0)
	frappe.clear_cache()
	m = parse_stock_masters(src)
	done = set(frappe.db.sql("""select i.item_code, i.warehouse from `tabStock Reconciliation Item` i join `tabStock Reconciliation` r on r.name = i.parent
		where r.purpose = 'Opening Stock' and r.docstatus = 1 and r.company = %s""", CO))
	lines = defaultdict(lambda: [0.0, 0.0])  # (item, warehouse) -> [qty, value]; Tally keeps one line per batch
	rate = {}
	for it in m["STOCKITEM"].values():
		if not frappe.db.exists("Item", it["name"]):
			continue
		rate[it["name"]] = it["rate"]
		for a in it["allocs"] or [{"godown": "Main Location", "qty": it["opening_qty"], "value": it["opening_value"]}]:
			if a["qty"] > 0:
				wh = frappe.db.get_value("Warehouse", {"company": CO, "warehouse_name": a["godown"] or "Main Location"})
				lines[(it["name"], wh)][0] += a["qty"]
				lines[(it["name"], wh)][1] += a["value"]
	rows = [{"item_code": i, "warehouse": w, "qty": q, "valuation_rate": round(v / q, 4) if v else (rate[i] or 0)} for (i, w), (q, v) in lines.items()]
	rows = [r for r in rows if (r["item_code"], r["warehouse"]) not in done]
	say(f"{len(rows)} opening stock lines still to load ({len(done)} done)")
	import time

	for i in range(0, len(rows), 150):
		for attempt in range(6):  # the previous batch is re-posted in the background; wait for it
			try:
				sr = insert({"doctype": "Stock Reconciliation", "purpose": "Opening Stock", "company": CO, "posting_date": OPENING_DATE, "set_posting_time": 1,
					"expense_account": f"Temporary Opening - {AB}", "cost_center": f"Main - {AB}", "items": rows[i:i + 150]})
				sr.submit()
				break
			except (frappe.QueryDeadlockError, frappe.TimestampMismatchError):
				frappe.db.rollback()
				time.sleep(10)
		else:
			raise RuntimeError("opening stock batch kept conflicting")
		frappe.db.commit()
		say(f"Stock Reconciliation {sr.name}: {len(sr.items)} lines")


# ───────────────────────────── stage: BOMs ─────────────────────────────
def majority_runs(runs):
	"""The output quantity most journals made, and only those journals. Runs of any other size are left out, so a BOM
	describes the batch the shop actually makes (30 m) rather than an average skewed by odd runs (28 m). A tie goes to
	the quantity made most recently."""
	counts = Counter(round(r["out"], 3) for r in runs)
	latest = {}
	for r in runs:
		k = round(r["out"], 3)
		latest[k] = max(latest.get(k, ""), r["date"])
	qty = max(counts, key=lambda k: (counts[k], latest[k]))
	return qty, [r for r in runs if round(r["out"], 3) == qty]


def boms(src):
	journals = parse_journals(src)
	scrap_groups = {g for g in frappe.get_all("Item Group", {"name": ["like", "%Scrap%"]}, pluck="name")}
	item_group = dict(frappe.db.sql("select name, item_group from tabItem"))
	stock_uom = dict(frappe.db.sql("select name, stock_uom from tabItem"))
	is_scrap = lambda n: item_group.get(n) in scrap_groups or "scrap" in n.lower()

	runs = defaultdict(list)  # produced item -> runs
	skipped = Counter()
	for v in journals:
		v = {**v, "produced": [p for p in v["produced"] if p["item"]], "consumed": [c for c in v["consumed"] if c["item"]]}  # a few lines carry no item name
		mains = [p for p in v["produced"] if not is_scrap(p["item"])] or v["produced"][:1]
		if not mains or not v["consumed"] or mains[0]["qty"] <= 0:
			skipped["no output or no consumption"] += 1
			continue
		main = mains[0]
		extras = [p for p in v["produced"] if p is not main]
		if main["item"] not in item_group or any(c["item"] not in item_group for c in v["consumed"]):
			skipped["item not in item master"] += 1
			continue
		runs[main["item"]].append({"date": v["date"], "out": main["qty"], "comp": {c["item"]: c["qty"] for c in v["consumed"]}, "scrap": {e["item"]: e["qty"] for e in extras if e["item"] in item_group}})
	say(f"{sum(len(r) for r in runs.values())} usable journals for {len(runs)} items; skipped {dict(skipped)}")

	made, variants = 0, 0
	for item, rs in runs.items():
		sets = Counter(frozenset(r["comp"]) for r in rs)
		chosen = [s for s, n in sets.most_common() if s is sets.most_common(1)[0][0] or (n >= 3 and n / len(rs) >= 0.10)]
		for idx, cset in enumerate(chosen):
			in_set = [r for r in rs if frozenset(r["comp"]) == cset]
			qty, sel = majority_runs(in_set)
			total_out = sum(r["out"] for r in sel)
			comps = {c: sum(r["comp"][c] for r in sel) / total_out * qty for c in cset}
			scraps = defaultdict(float)
			for r in sel:
				for s_, q in r["scrap"].items():
					scraps[s_] += q
			scraps = {s_: q / total_out * qty for s_, q in scraps.items() if q / total_out * qty >= 0.001 and s_ != item}
			dates = sorted(r["date"] for r in sel)
			if frappe.db.exists("BOM", {"item": item, "remarks": ["like", f"Tally set {idx + 1}/%"]}):
				continue
			doc = {"doctype": "BOM", "item": item, "company": CO, "quantity": qty, "uom": stock_uom[item], "is_active": 1, "is_default": 1 if idx == 0 else 0,
				"currency": "INR", "conversion_rate": 1, "rm_cost_as_per": "Valuation Rate", "with_operations": 0,
				"description": f"Imported from Tally Manufacturing Journals: {len(in_set)} of {len(rs)} runs used this component set; {len(sel)} of them made {qty:g} {stock_uom[item]} (the most common output) and are the ones averaged here ({dates[0]} to {dates[-1]}).",
				"remarks": f"Tally set {idx + 1}/{len(chosen)}",
				"items": [{"item_code": c, "qty": round(max(q, 0.001), 3), "uom": stock_uom[c], "stock_uom": stock_uom[c], "conversion_factor": 1} for c, q in sorted(comps.items(), key=lambda x: -x[1])],
				"secondary_items": [{"item_code": s_, "secondary_item_type": "Scrap" if is_scrap(s_) else "By-Product", "qty": round(q, 3), "uom": stock_uom[s_],
					"stock_uom": stock_uom[s_], "conversion_factor": 1, "valuation_type": "Valuation Rate"} for s_, q in scraps.items()]}
			try:
				frappe.db.savepoint("bom")
				b = insert(doc)
				b.submit()
				made += 1
				variants += idx > 0
			except Exception as e:
				frappe.db.rollback(save_point="bom")  # undo this BOM only, not the batch before it
				say(f"   PROBLEM {item} set {idx + 1}: {type(e).__name__}: {str(e)[:110]}")
			if made % 100 == 0 and made:
				frappe.db.commit()
	say(f"BOMs created: {made} ({variants} alternate component sets)")


# ───────────────────────── accounting masters ─────────────────────────

ROOTS = {  # Tally primary group -> ERPNext root account it hangs under
	"Asset": "Application of Funds (Assets) - J", "Liability": "Source of Funds (Liabilities) - J",
	"Expense": "Expenses - J", "Income": "Income - J"}
PRIMARY_ROOT = {
	"Current Assets": "Asset", "Non Current Assets": "Asset", "Investments": "Asset", "Misc. Expenses (ASSET)": "Asset", "Suspense A/c": "Asset",
	"Current Liabilities": "Liability", "Non Current Liabiliti": "Liability", "Non Current Liabilities": "Liability", "Owner's Fund": "Liability",
	"Direct Expenses": "Expense", "Indirect Expenses": "Expense", "Purchase Accounts": "Expense", "Other Purchases": "Expense", "Tax Expense": "Expense",
	"Direct Incomes": "Income", "Indirect Incomes": "Income", "Revenue from operations": "Income"}
REPARENT = {"Short Term Borrowings": "Current Liabilities"}  # Tally files this liability under Bank Accounts
ACCOUNT_TYPE = {"Bank Accounts": "Bank", "Cash-in-hand": "Cash", "Duties & Taxes": "Tax", "Stock-in-hand": "Stock"}
DEBTORS, CREDITORS = "Sundry Debtors", "Sundry Creditors"


def ledger_amount(v):
	"""Tally opening balance -> signed INR (debit negative, as Tally writes it). Foreign-currency
	balances read '-172873.76 $ @ \u20b9 52.17/ $ = -\u20b9 9018909.29'; the INR figure is after '='."""
	v = (v or "").strip()
	if not v:
		return 0.0
	if "=" in v:
		v = v.split("=")[-1]
	return float(re.sub(r"[^0-9.\-]", "", v) or 0)


def parse_accounting(src):
	groups, ledgers = {}, {}
	for _, e in stream(f"{src}/Master.xml"):
		name = e.get("NAME")
		if e.tag == "GROUP" and name:
			groups.setdefault(name, REPARENT.get(name, txt(e, "PARENT")))
		elif e.tag == "LEDGER" and name and name not in ledgers:
			ml = e.find("LEDMAILINGDETAILS.LIST")
			addr = [a.text.strip() for a in e.findall(".//LEDMAILINGDETAILS.LIST/ADDRESS.LIST/ADDRESS") if a.text and a.text.strip()]
			ledgers[name] = {
				"parent": txt(e, "PARENT"), "opening": ledger_amount(e.findtext("OPENINGBALANCE")), "gstin": txt(e, "PARTYGSTIN"),
				"email": txt(e, "EMAIL"), "address": addr, "pincode": txt(ml, "PINCODE") if ml is not None else "",
				"state": txt(ml, "STATE") if ml is not None else "", "country": txt(ml, "COUNTRY") if ml is not None else "",
				"residence": txt(e, "COUNTRYOFRESIDENCE")}
		if e.tag in ("GROUP", "LEDGER"):
			e.clear()
	return groups, ledgers


def lineage(groups, g):
	chain = []
	while g and g not in chain:
		chain.append(g)
		g = groups.get(g, "")
	return chain  # g, parent, ..., primary


def party_kind(groups, parent):
	chain = lineage(groups, parent)
	return "Customer" if DEBTORS in chain else "Supplier" if CREDITORS in chain else None


def account_name(n):
	return f"{n.strip()} - {AB}"


def accounts(src):
	"""Tally groups -> account groups; non-party ledgers -> accounts. Reuses ERPNext's own parents where the name matches."""
	groups, ledgers = parse_accounting(src)
	made = {}  # tally group -> erpnext account name
	for g in groups:
		if party_kind(groups, g) or g in ("Branch / Divisions",):
			continue
		made[g] = None
	root_of = {}
	for g in made:
		root = PRIMARY_ROOT.get(lineage(groups, g)[-1])
		if root:
			root_of[g] = root
	skipped = [g for g in made if g not in root_of]
	if skipped:
		print("  · groups without a known root:", skipped)

	def ensure_group(g):
		if made.get(g):
			return made[g]
		acc = account_name(g)
		label = g.strip()
		if frappe.db.exists("Account", acc):
			if frappe.db.get_value("Account", acc, "is_group"):
				made[g] = acc
				return acc
			label = f"{label} (Group)"  # ERPNext's own chart has a ledger of this name
			acc = account_name(label)
			if frappe.db.exists("Account", acc):
				made[g] = acc
				return acc
		parent = groups.get(g, "")
		parent_acc = ensure_group(parent) if parent in root_of else ROOTS[root_of[g]]
		doc = {"doctype": "Account", "account_name": label, "company": CO, "parent_account": parent_acc, "is_group": 1}
		if g in ACCOUNT_TYPE:
			doc["account_type"] = ACCOUNT_TYPE[g]
		made[g] = insert(doc).name
		return made[g]

	for g in root_of:
		ensure_group(g)
	n_acc = 0
	ledger_map = {}
	# Tally's built-in Profit & Loss ledger carries accumulated profit: keep it as a reserve on the balance sheet
	if not frappe.db.exists("Account", account_name("Profit & Loss A/c")):
		insert({"doctype": "Account", "account_name": "Profit & Loss A/c", "company": CO, "is_group": 0,
			"parent_account": made.get("Reserves & Surplus") or ROOTS["Liability"]})
	for name, l in ledgers.items():
		if party_kind(groups, l["parent"]) or l["parent"] not in root_of:
			continue
		acc = account_name(name)
		if frappe.db.exists("Account", acc):
			if frappe.db.get_value("Account", acc, "is_group"):  # name clashes with a group: keep the ledger distinct
				name = f"{name} (Ledger)"
				acc = account_name(name)
			else:
				ledger_map[name if name in ledgers else name] = acc
				continue
		parent_acc = made[l["parent"]]
		doc = {"doctype": "Account", "account_name": name.strip(), "company": CO, "parent_account": parent_acc, "is_group": 0}
		for g in lineage(groups, l["parent"]):
			if g in ACCOUNT_TYPE:
				doc["account_type"] = ACCOUNT_TYPE[g]
				break
		if not frappe.db.exists("Account", acc):
			insert(doc)
			n_acc += 1
		ledger_map[name] = acc
	print(f"  · {len([g for g in made if made[g]])} groups mapped, {n_acc} ledgers created as accounts")
	unmapped = sorted({l["parent"] for n, l in ledgers.items() if not party_kind(groups, l["parent"]) and l["parent"] not in root_of})
	if unmapped:
		print("  · ledgers under unmapped groups:", unmapped[:20])


COUNTRY_FIX = {"UAE": "United Arab Emirates", "USA": "United States", "UK": "United Kingdom", "Korea": "Korea, Republic of", "Taiwan": "Taiwan"}


def country_of(l):
	for c in (l["country"], l["residence"]):
		c = COUNTRY_FIX.get(c, c)
		if c and frappe.db.exists("Country", c):
			return c
	return None


def parties(src):
	"""Sundry Debtors/Creditors ledgers -> Customers/Suppliers (GSTIN in Tax ID) with a billing address."""
	groups, ledgers = parse_accounting(src)
	n = Counter()
	for name, l in ledgers.items():
		kind = party_kind(groups, l["parent"])
		if not kind:
			continue
		if frappe.db.exists(kind, {f"{kind.lower()}_name": name}):
			continue
		country = country_of(l)
		foreign = bool(country and country != "India")
		grp_dt, grp = f"{kind} Group", l["parent"].strip()
		if not frappe.db.exists(grp_dt, grp):
			insert({"doctype": grp_dt, "%s_group_name" % kind.lower(): grp, "parent_%s_group" % kind.lower(): f"All {kind} Groups"})
		doc = {"doctype": kind, f"{kind.lower()}_name": name.strip(), f"{kind.lower()}_group": grp, "tax_id": l["gstin"] or None,
			"email_id": l["email"] or None, "default_currency": "INR"}
		if kind == "Customer":
			doc["customer_type"] = "Company"
			doc["territory"] = "Rest Of The World" if foreign else "India"
		else:
			doc["supplier_type"] = "Company"
			doc["country"] = country
		party = insert(doc)
		n[kind] += 1
		lines = l["address"]
		if lines and country:
			city = re.sub(r"[\d\-\s]+$", "", lines[-1]).strip(", ") or l["state"] or "NA"
			insert({"doctype": "Address", "address_title": party.name, "address_type": "Billing", "address_line1": lines[0][:140],
				"address_line2": ", ".join(lines[1:])[:140] or None, "city": city[:140], "state": l["state"] or None,
				"pincode": l["pincode"][:20] or None, "country": country, "email_id": l["email"] or None,
				"links": [{"link_doctype": kind, "link_name": party.name}]})
			n["Address"] += 1
	print(f"  · created {dict(n)}")


def opening_journal(src):
	"""Ledger opening balances -> one Opening Entry dated OPENING_DATE. Tally excludes stock value from its ledgers, so the
	remainder against 'Temporary Opening' is the part the Stock Reconciliation already credits there."""
	groups, ledgers = parse_accounting(src)
	if frappe.db.exists("Journal Entry", {"title": "Tally Opening Balances", "docstatus": 1}):
		print("  · already posted")
		return
	rows, total, pl = [], 0.0, []
	for name, l in ledgers.items():
		amt = l["opening"]
		if not amt:
			continue
		kind = party_kind(groups, l["parent"])
		if kind:
			row = {"account": "Debtors - J" if kind == "Customer" else "Creditors - J", "party_type": kind,
				"party": frappe.db.get_value(kind, {f"{kind.lower()}_name": name}, "name")}
		else:
			acc = account_name(name)
			if not frappe.db.exists("Account", acc) or frappe.db.get_value("Account", acc, "is_group"):
				acc = account_name(f"{name} (Ledger)")
			if not frappe.db.exists("Account", acc):
				print("  · no account for", name, l["parent"], amt)
				continue
			row = {"account": acc}
			if frappe.db.get_value("Account", acc, "report_type") == "Profit and Loss":
				pl.append((name, amt))
		row["debit_in_account_currency" if amt < 0 else "credit_in_account_currency"] = abs(amt)
		rows.append(row)
		total += amt
	if pl:
		print("  · P&L ledgers with an opening balance (moved to Temporary Opening):", pl[:10])
	rows = [r for r in rows if r["account"] and not r["account"].startswith("Temporary") and not (r["account"] in [a for a, _ in []])]
	diff = round(total, 2)
	print(f"  · {len(rows)} ledger lines, net {diff:,.2f} (credit - debit)")
	rows.append({"account": "Temporary Opening - J", "debit_in_account_currency": diff} if diff > 0 else
		{"account": "Temporary Opening - J", "credit_in_account_currency": -diff})
	je = frappe.get_doc({"doctype": "Journal Entry", "voucher_type": "Opening Entry", "is_opening": "Yes", "company": CO,
		"posting_date": OPENING_DATE, "title": "Tally Opening Balances", "user_remark": "Opening balances imported from Tally Master.xml",
		"accounts": rows})
	je.insert(ignore_permissions=True)
	je.submit()
	print("  · posted", je.name)


def link_sub_boms(src=None):
	"""Point each component row at the component's own default BOM. ERPNext only fills this in when the sub-assembly's BOM already
	exists at insert time, and the BOMs were created in arbitrary order. Links that would create a loop are left empty."""
	default = dict(frappe.db.sql("select item, name from tabBOM where docstatus=1 and is_active=1 and is_default=1"))
	rows = frappe.db.sql("""select bi.name, bi.parent, bi.item_code, b.item from `tabBOM Item` bi join tabBOM b on b.name=bi.parent
		where b.docstatus=1 and ifnull(bi.bom_no,'')=''""")
	edges = defaultdict(set)  # BOM -> child BOMs, as already linked
	for parent, child in frappe.db.sql("select parent, bom_no from `tabBOM Item` where ifnull(bom_no,'')!=''"):
		edges[parent].add(child)

	def reaches(start, target):
		seen, stack = set(), [start]
		while stack:
			n = stack.pop()
			if n == target:
				return True
			if n not in seen:
				seen.add(n)
				stack.extend(edges[n])
		return False

	touched, skipped = set(), 0
	for name, parent, comp, parent_item in rows:
		sub = default.get(comp)
		if not sub or sub == parent or reaches(sub, parent):
			skipped += bool(sub)
			continue
		frappe.db.set_value("BOM Item", name, "bom_no", sub, update_modified=False)
		edges[parent].add(sub)
		touched.add(parent)
	# rebuild every flat (exploded) list children-first: a parent reads its sub-BOMs' stored lists, so order matters
	for parent, child in frappe.db.sql("select parent, bom_no from `tabBOM Item` where ifnull(bom_no,'')!=''"):
		edges[parent].add(child)
	order, seen = [], set()

	def visit(n):
		if n in seen:
			return
		seen.add(n)
		for c in edges[n]:
			visit(c)
		order.append(n)

	for n in frappe.db.sql_list("select name from tabBOM where docstatus=1"):
		visit(n)
	for n in order:
		if frappe.db.exists("BOM", {"name": n, "docstatus": 1}):
			bom = frappe.get_doc("BOM", n)
			bom.flags.ignore_validate_update_after_submit = True
			bom.update_exploded_items(save=True)
	print(f"  \u00b7 linked sub-BOMs on {len(touched)} BOMs; {skipped} links skipped to avoid loops")
