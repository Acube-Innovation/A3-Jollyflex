"""Tally transactions (Day Book export) -> ERPNext documents on the tally site.

Runs after setup/tally_import.py (masters, opening balances, BOMs). Source: the 'Transactions(...).xml' Day Book exports.

How each Tally voucher lands (Tally amounts: negative = debit):
  DTA SALES, Export Invoices (items) -> Sales Invoice, updates stock          Credit Note (items) -> Sales Invoice return
  Service Bills                       -> Sales Invoice with the non-stock item
  Purchase (items)                    -> Purchase Invoice, updates stock      Debit Note (items)  -> Purchase Invoice return
  Other Purchase, Purchase (no items) -> Purchase Invoice with the non-stock item
  Receipt Note                        -> Purchase Receipt; a Purchase line tracked to it does not move stock again
  Manufacturing Journal               -> Stock Entry (Manufacture), linked to the item's default BOM
  Stock Journal                       -> Stock Entry (Material Transfer / Receipt / Issue / Repack); pure batch relabels are skipped
  Physical Stock                      -> Stock Reconciliation
  Payments / Receipts with one party and one bank or cash ledger -> Payment Entry (other ledgers as deductions)
  Every other accounting voucher (Journal, Contra, Payroll, multi-party payments) -> Journal Entry
An invoice whose party ledger is not a Customer / Supplier, or whose total cannot be rebuilt, falls back to a Journal Entry.

Perpetual inventory is off for the company, as in Tally: stock documents move quantity and valuation, and the ledgers are
exactly the Tally ledgers. Manufacturing Journal ledger lines (Processing Charges etc.) carry no credit side in Tally,
so they are left out of the books, as Tally does.

Every document carries jf_tally_guid, so the run resumes where it stopped. Failures go to failures.jsonl, not an abort.

	bench --site tally.localhost execute a3_jollyflex.setup.tally_transactions.run --kwargs "{'stages': ['parse']}"
	stages: parse, prepare, opening, stock_docs, accounting, reconcile
"""

import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from multiprocessing import Pool

import frappe
from frappe.utils import flt

CO, AB = "Jollyflex", "J"
SRC = "/home/ajin-b-jose/Downloads/Transactions"
DOCTYPES = ("Sales Invoice", "Purchase Invoice", "Purchase Receipt", "Stock Entry", "Stock Reconciliation", "Journal Entry", "Payment Entry")
NON_STOCK_ITEM = "TALLY-SERVICE"
SALES = {"DTA SALES", "Export Invoices"}
PAYMENT_TYPES = {"SIB Payment", "Cash Payment", "ICICI Payment", "Payment", "Receipt"}
PAYMENT_ACCOUNTS = ("SIB Cash Credit A/c.0532083000000019", "ICICI Dropline OD A/c No:116005000317", "SIB Dropline OD A/c No.0532081000000063",
	"ICICI Credit Card No.4029")
# order of stock-moving vouchers within one day
STOCK_RANK = {"Receipt Note": 0, "Purchase": 1, "Other Purchase": 1, "Debit Note": 2, "Stock Journal": 3, "Manufacturing Journal": 4,
	"DTA SALES": 5, "Export Invoices": 5, "Service Bills": 5, "Credit Note": 6, "Physical Stock": 7}
UOM = {"mtr": "Meter", "kg": "Kg", "nos": "Nos", "set": "Set", "ltr": "Litre", "roll": "Roll", "bag": "Bag", "load": "Load"}


def cache_dir():
	d = frappe.get_site_path("private", "tally_tx")
	os.makedirs(d, exist_ok=True)
	return d


def say(msg):
	print(f"  · {msg}", flush=True)


def run(stages=None, limit=None, until=None):
	frappe.set_user("Administrator")
	frappe.flags.mute_emails = True
	for fn in (parse, prepare, opening, stock_docs, accounting, reconcile):
		if stages and fn.__name__ not in stages:
			continue
		print(f"== {fn.__name__}", flush=True)
		fn(limit=limit, until=until) if fn in (stock_docs, accounting) else fn()
		frappe.db.commit()


# ───────────────────────────── parse ─────────────────────────────
def _t(e, tag):
	return (e.findtext(tag) or "").strip()


def _num(s):
	s = (s or "").strip()
	if not s:
		return 0.0
	if "=" in s:  # foreign currency: '... = -₹ 9018909.29'
		s = s.split("=")[-1]
	m = re.search(r"-?\d*\.?\d+", s.replace(",", ""))
	return float(m.group()) if m else 0.0


def _unit(s):
	m = re.search(r"[\d.]+\s*([A-Za-z]+)", s or "")
	return m.group(1) if m else ""


def _ledgers(el):
	rows = []
	for tag in ("LEDGERENTRIES.LIST", "ALLLEDGERENTRIES.LIST"):
		for le in el.findall(tag):
			if not _t(le, "LEDGERNAME"):
				continue
			r = {"ledger": _t(le, "LEDGERNAME"), "amount": _num(_t(le, "AMOUNT"))}
			bills = [{"name": _t(b, "NAME"), "type": _t(b, "BILLTYPE"), "amount": _num(_t(b, "AMOUNT"))} for b in le.findall("BILLALLOCATIONS.LIST") if _t(b, "BILLTYPE")]
			if bills:
				r["bills"] = bills
			bk = le.find("BANKALLOCATIONS.LIST")
			if bk is not None:
				r["bank"] = {k: _t(bk, k) for k in ("TRANSACTIONTYPE", "INSTRUMENTNUMBER", "INSTRUMENTDATE", "BANKERSDATE") if _t(bk, k)}
			rows.append(r)
	return rows


def _inventory(el, tag):
	rows = []
	for ie in el.findall(tag):
		if not _t(ie, "STOCKITEMNAME"):
			continue
		q = _t(ie, "ACTUALQTY") or _t(ie, "BILLEDQTY")
		r = {"item": _t(ie, "STOCKITEMNAME"), "qty": _num(q), "unit": _unit(q), "amount": _num(_t(ie, "AMOUNT")),
			"batches": [{"godown": _t(b, "GODOWNNAME"), "dest": _t(b, "DESTINATIONGODOWNNAME"), "qty": _num(_t(b, "ACTUALQTY") or _t(b, "BILLEDQTY")),
				"track": _t(b, "TRACKINGNUMBER")} for b in ie.findall("BATCHALLOCATIONS.LIST")],
			"alloc": [{"ledger": _t(a, "LEDGERNAME"), "amount": _num(_t(a, "AMOUNT"))} for a in ie.findall("ACCOUNTINGALLOCATIONS.LIST") if _t(a, "LEDGERNAME")]}
		rows.append(r)
	return rows


def _parse_file(path):
	cmd = f"iconv -f UTF-16LE -t UTF-8 '{path}' | tr -d '\\000-\\010\\013\\014\\016-\\037' | sed -E 's/&#([0-9]|[12][0-9]|3[01]);//g'"
	p = subprocess.Popen(["bash", "-c", cmd], stdout=subprocess.PIPE)
	out = []
	for _ev, el in ET.iterparse(p.stdout):
		if el.tag != "VOUCHER":
			continue
		rec = {"guid": _t(el, "GUID"), "vt": el.get("VCHTYPE") or _t(el, "VOUCHERTYPENAME"), "date": _t(el, "DATE"), "no": _t(el, "VOUCHERNUMBER"),
			"ref": _t(el, "REFERENCE"), "refdate": _t(el, "REFERENCEDATE"), "party": _t(el, "PARTYLEDGERNAME"), "narr": _t(el, "NARRATION"),
			"skip": _t(el, "ISCANCELLED") == "Yes" or _t(el, "ISOPTIONAL") == "Yes", "alterid": int(_t(el, "ALTERID") or 0),
			"ledgers": _ledgers(el), "inv": _inventory(el, "ALLINVENTORYENTRIES.LIST") + _inventory(el, "INVENTORYENTRIES.LIST"),
			"inv_in": _inventory(el, "INVENTORYENTRIESIN.LIST"), "inv_out": _inventory(el, "INVENTORYENTRIESOUT.LIST")}
		pay = [{"ledger": _t(ph, "PAYHEADNAME"), "amount": _num(_t(ph, "AMOUNT"))}
			for ce in el.findall("CATEGORYENTRY.LIST") for ee in ce.findall("EMPLOYEEENTRIES.LIST") for ph in ee.findall("PAYHEADALLOCATIONS.LIST")]
		if pay:
			rec["payheads"] = pay
		out.append(rec)
		el.clear()
	return out


def parse(**_):
	files = sorted(os.path.join(SRC, f) for f in os.listdir(SRC) if f.endswith(".xml"))
	with Pool(len(files)) as pool:
		parts = pool.map(_parse_file, files)
	seen, vouchers = set(), []
	for part in parts:
		for r in part:
			if r["guid"] in seen or r["skip"]:  # overlapping months appear in two files
				continue
			seen.add(r["guid"])
			vouchers.append(r)
	vouchers.sort(key=lambda r: (r["date"], STOCK_RANK.get(r["vt"], 9), r["alterid"]))
	with open(os.path.join(cache_dir(), "vouchers.jsonl"), "w") as f:
		for r in vouchers:
			f.write(json.dumps(r) + "\n")
	say(f"{len(vouchers)} vouchers ({dict(Counter(r['vt'] for r in vouchers))})")


def vouchers():
	with open(os.path.join(cache_dir(), "vouchers.jsonl")) as f:
		for line in f:
			yield json.loads(line)


# ───────────────────────────── prepare ─────────────────────────────
def prepare(**_):
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	field = [{"fieldname": "jf_tally_guid", "label": "Tally GUID", "fieldtype": "Data", "read_only": 1, "no_copy": 1,
		"search_index": 1, "insert_after": "amended_from", "print_hide": 1}]
	create_custom_fields({dt: field for dt in DOCTYPES}, update=True)
	create_custom_fields({"Sales Invoice": [{"fieldname": "jf_tally_no", "label": "Tally Voucher No", "fieldtype": "Data", "read_only": 1, "no_copy": 1,
		"search_index": 1, "insert_after": "jf_tally_guid", "in_standard_filter": 1}]}, update=True)
	for dt, values in {
		"Stock Settings": {"allow_negative_stock": 1, "auto_insert_price_list_rate_if_missing": 0},
		"Selling Settings": {"validate_selling_price": 0},
		"Buying Settings": {"maintain_same_rate": 0},
		"Accounts Settings": {"add_taxes_from_item_tax_template": 0},
	}.items():
		for k, v in values.items():
			frappe.db.set_single_value(dt, k, v)
	if not frappe.db.exists("Item", NON_STOCK_ITEM):
		frappe.get_doc({"doctype": "Item", "item_code": NON_STOCK_ITEM, "item_name": "Tally ledger line (non-stock)", "item_group": "All Item Groups",
			"stock_uom": "Nos", "is_stock_item": 0, "include_item_in_manufacturing": 0,
			"description": "Stands for a Tally ledger line on an invoice (services, expenses, charges). The ledger is the row's account."}).insert(ignore_permissions=True)
	# Overdraft / cash-credit / card ledgers Tally pays through: Bank type, so payments through them become Payment Entries
	for ledger in PAYMENT_ACCOUNTS:
		name = frappe.db.get_value("Account", {"account_name": ledger, "company": CO, "is_group": 0})
		if name:
			frappe.db.set_value("Account", name, "account_type", "Bank")
	frappe.db.set_value("System Settings", None, "enable_scheduler", 0)
	frappe.clear_cache()
	say("custom field jf_tally_guid, negative stock allowed, scheduler off for the import, non-stock item ready")


# ───────────────────────────── opening ─────────────────────────────
def opening(**_):
	"""Perpetual inventory off, opening stock re-posted at 00:00 on the opening date, opening stock value on Stock In Hand."""
	if frappe.db.get_value("Company", CO, "enable_perpetual_inventory"):
		# ERPNext refuses to switch perpetual inventory off while stock ledger entries exist, and cancelling the opening
		# reconciliations queues reposts that race the cancel. They are this importer's own records, so they are removed outright.
		recos = frappe.get_all("Stock Reconciliation", {"docstatus": 1, "company": CO, "purpose": "Opening Stock"}, pluck="name")
		other = frappe.db.sql("select count(*) from `tabStock Ledger Entry` where voucher_no not in %s", [tuple(recos) or ("",)])[0][0]
		if other:
			frappe.throw(f"{other} stock ledger entries besides the opening stock: switch perpetual inventory off by hand")
		rows = frappe.db.sql("""select item_code, warehouse, qty, valuation_rate from `tabStock Reconciliation Item` where parent in %s order by parent, idx""",
			[tuple(recos)], as_dict=True)
		for table, field in (("Stock Ledger Entry", "voucher_no"), ("GL Entry", "voucher_no"), ("Stock Reconciliation Item", "parent"),
				("Stock Reconciliation", "name"), ("Repost Item Valuation", "voucher_no")):
			frappe.db.sql(f"delete from `tab{table}` where {field} in %s", [tuple(recos)])
		frappe.db.sql("delete from tabBin")
		frappe.db.set_value("Company", CO, "enable_perpetual_inventory", 0)
		frappe.db.commit()
		frappe.clear_cache()
		for i in range(0, len(rows), 150):
			for attempt in range(10):
				wait_for_reposts()
				try:
					sr = frappe.get_doc({"doctype": "Stock Reconciliation", "purpose": "Opening Stock", "company": CO, "posting_date": "2025-04-01",
						"posting_time": "00:00:00", "set_posting_time": 1, "expense_account": f"Temporary Opening - {AB}", "cost_center": f"Main - {AB}",
						"items": [{k: r[k] for k in ("item_code", "warehouse", "qty", "valuation_rate")} for r in rows[i:i + 150]]})
					sr.insert(ignore_permissions=True)
					sr.submit()
					frappe.db.commit()
					break
				except (frappe.QueryDeadlockError, frappe.TimestampMismatchError):
					frappe.db.rollback()
					time.sleep(5)
			else:
				raise RuntimeError("opening stock batch kept conflicting with background reposts")
		say(f"perpetual inventory off; {len(rows)} opening stock lines re-posted at 00:00 in {len(range(0, len(rows), 150))} reconciliations")
	je = frappe.db.get_value("Journal Entry", {"title": "Tally Opening Balances", "docstatus": 1}, "name")
	if je and frappe.db.exists("Journal Entry Account", {"parent": je, "account": f"Temporary Opening - {AB}"}):
		old = frappe.get_doc("Journal Entry", je)
		old.flags.ignore_links = True
		old.cancel()
		frappe.db.commit()
		new = frappe.copy_doc(frappe.get_doc("Journal Entry", je))
		new.amended_from = None  # a fresh entry; the cancelled one stays as the record of the old version
		for row in new.accounts:
			if row.account == f"Temporary Opening - {AB}":
				row.account = f"Stock In Hand - {AB}"  # Tally carries opening stock outside its ledgers; this is the balancing value
		new.user_remark = (new.user_remark or "") + " Opening stock value booked to Stock In Hand."
		new.insert(ignore_permissions=True)
		new.submit()
		say(f"opening balances {new.name}: stock value moved from Temporary Opening to Stock In Hand")


def wait_for_reposts(timeout=300):
	"""A worker (bench start) re-posts valuation in the background; let it finish before posting the next stock document."""
	end = time.time() + timeout
	while time.time() < end:
		frappe.db.rollback()  # fresh snapshot
		if not frappe.db.exists("Repost Item Valuation", {"docstatus": 1, "status": ["in", ["Queued", "In Progress"]]}):
			return
		time.sleep(2)


# ───────────────────────────── lookups ─────────────────────────────
class Maps:
	def __init__(self):
		self.account = {}
		for name, acc_name, is_group, acc_type, report in frappe.db.sql(
			"select name, account_name, is_group, account_type, report_type from tabAccount where company=%s", CO):
			if is_group:
				continue
			key = acc_name[:-len(" (Ledger)")] if acc_name.endswith(" (Ledger)") else acc_name
			if key not in self.account or acc_name.endswith(" (Ledger)"):
				self.account[key] = name
		self.acc_type = dict(frappe.db.sql("select name, account_type from tabAccount where company=%s", CO))
		self.customer = dict(frappe.db.sql("select customer_name, name from tabCustomer"))
		self.supplier = dict(frappe.db.sql("select supplier_name, name from tabSupplier"))
		self.uom = dict(frappe.db.sql("select name, stock_uom from tabItem"))
		self.default_bom = dict(frappe.db.sql("select item, name from tabBOM where is_default=1 and docstatus=1"))
		self.warehouse = {w: n for n, w in frappe.db.sql("select name, warehouse_name from tabWarehouse where company=%s and is_group=0", CO)}
		self.done = set()
		for dt in DOCTYPES:
			self.done |= set(frappe.db.sql_list(f"select jf_tally_guid from `tab{dt}` where docstatus=1 and ifnull(jf_tally_guid,'')!=''"))
		self.cost_center = f"Main - {AB}"

	def party(self, ledger):
		if ledger in self.customer:
			return "Customer", self.customer[ledger], f"Debtors - {AB}"
		if ledger in self.supplier:
			return "Supplier", self.supplier[ledger], f"Creditors - {AB}"
		return None

	def wh(self, godown):
		return self.warehouse.get(godown or "Main Location") or self.warehouse["Main Location"]


def date(d):
	return f"{d[:4]}-{d[4:6]}-{d[6:]}"


class Clock:
	"""Strictly increasing posting times within a day, so stock is posted in import order (no back-dated reposts)."""

	def __init__(self):
		self.day, self.n = None, 0

	def next(self, d):
		if d != self.day:
			self.day, self.n = d, 0
		self.n += 1
		s = min(self.n, 86399)
		return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def fail(r, err):
	with open(os.path.join(cache_dir(), "failures.jsonl"), "a") as f:
		f.write(json.dumps({"guid": r["guid"], "vt": r["vt"], "no": r["no"], "date": r["date"], "error": f"{type(err).__name__}: {str(err)[:400]}"}) + "\n")


def save(doc, r):
	doc.jf_tally_guid = r["guid"]
	doc.flags.ignore_permissions = True
	doc.flags.ignore_version = True
	doc.insert()
	if doc.doctype == "Journal Entry":
		doc._submit()  # Journal Entry.submit() queues entries over 100 rows to a worker; the import needs it now
	else:
		doc.submit()
	return doc


def godown_of(line):
	for b in line.get("batches") or []:
		if b.get("godown"):
			return b["godown"]
	return "Main Location"


# ───────────────────────────── stock documents ─────────────────────────────
def stock_docs(limit=None, until=None):
	m, clock = Maps(), Clock()
	todo = [r for r in vouchers() if r["vt"] in STOCK_RANK and (r.get("inv") or r.get("inv_in") or r.get("inv_out") or r["vt"] in ("Service Bills", "Other Purchase", "Purchase", "Debit Note", "Credit Note"))]
	tracked = tracked_receipts(todo)
	made, failed, skipped = Counter(), Counter(), Counter()
	start = time.time()
	for k, r in enumerate(todo):
		if until and r["date"] > until:
			break
		if limit and sum(made.values()) + sum(failed.values()) >= limit:
			break
		posting_time = clock.next(r["date"])  # always advance, so a resumed run keeps the same times
		if r["guid"] in m.done:
			continue
		try:
			frappe.db.savepoint("v")
			doc = build_stock_doc(r, m, posting_time, tracked)
			if doc is None:
				skipped[r["vt"]] += 1
				continue
			for d in doc if isinstance(doc, list) else [doc]:
				save(d, r)
				made[d.doctype] += 1
		except Exception as e:
			frappe.db.rollback(save_point="v")
			failed[r["vt"]] += 1
			fail(r, e)
		if (k + 1) % 100 == 0:
			frappe.db.commit()
		if (k + 1) % 1000 == 0:
			say(f"{k + 1}/{len(todo)} up to {r['date']}: made {dict(made)}, failed {dict(failed)} ({time.time() - start:.0f}s)")
	frappe.db.commit()
	say(f"done: made {dict(made)}, skipped {dict(skipped)}, failed {dict(failed)}")


def tracked_receipts(todo):
	"""Receipt Note tracking numbers. A Purchase line tracked to one was already received, so it bills without moving stock."""
	return {r["no"] for r in todo if r["vt"] == "Receipt Note"}


def build_stock_doc(r, m, posting_time, tracked):
	vt = r["vt"]
	if vt == "Manufacturing Journal":
		return manufacture(r, m, posting_time)
	if vt == "Stock Journal":
		return stock_journal(r, m, posting_time)
	if vt == "Physical Stock":
		return physical_stock(r, m, posting_time)
	if vt == "Receipt Note":
		return receipt_note(r, m, posting_time)
	if vt in SALES or vt in ("Service Bills", "Credit Note"):
		return invoice(r, m, posting_time, "Sales Invoice", is_return=vt == "Credit Note")
	if vt in ("Purchase", "Other Purchase", "Debit Note"):
		return invoice(r, m, posting_time, "Purchase Invoice", is_return=vt == "Debit Note", tracked=tracked)


def stock_row(m, line, warehouse_field, warehouse, **extra):
	return {"item_code": line["item"], "qty": abs(line["qty"]), "uom": m.uom[line["item"]], "stock_uom": m.uom[line["item"]],
		"conversion_factor": 1, warehouse_field: warehouse, **extra}


def secondary_value(line):
	"""Scrap / by-product at Tally's own value. The item's running valuation rate can be negative under negative stock."""
	if line.get("amount"):
		return {"valuation_type": "Manual", "set_basic_rate_manually": 1, "basic_rate": round(abs(line["amount"]) / abs(line["qty"]), 6)}
	return {"valuation_type": "Manual", "set_basic_rate_manually": 1, "basic_rate": 0, "allow_zero_valuation_rate": 1}


def manufacture(r, m, posting_time):
	ins = [l for l in r.get("inv_in", []) if l["qty"]]
	outs = [l for l in r.get("inv_out", []) if l["qty"]]
	if not ins and not outs:
		return None
	if not ins:  # consumption booked without an output: an issue
		return frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Issue", "purpose": "Material Issue", "company": CO,
			"posting_date": date(r["date"]), "posting_time": posting_time, "set_posting_time": 1,
			"remarks": f"Tally Manufacturing Journal {r['no']} (no output). {r['narr']}".strip(),
			"items": [stock_row(m, l, "s_warehouse", m.wh(godown_of(l))) for l in outs]})
	if not outs:  # output without consumption (scrap booked on its own): a receipt at Tally's value, usually zero
		return frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": CO,
			"posting_date": date(r["date"]), "posting_time": posting_time, "set_posting_time": 1,
			"remarks": f"Tally Manufacturing Journal {r['no']} (no consumption). {r['narr']}".strip(),
			"items": [stock_row(m, l, "t_warehouse", m.wh(godown_of(l)), basic_rate=round(abs(l.get("amount") or 0) / abs(l["qty"]), 6),
				allow_zero_valuation_rate=0 if l.get("amount") else 1) for l in ins]})
	main = next((l for l in ins if "scrap" not in l["item"].lower()), ins[0])
	items = [stock_row(m, l, "s_warehouse", m.wh(godown_of(l))) for l in outs]
	items.append(stock_row(m, main, "t_warehouse", m.wh(godown_of(main)), is_finished_item=1))
	items += [stock_row(m, l, "t_warehouse", m.wh(godown_of(l)), secondary_item_type="Scrap" if "scrap" in l["item"].lower() else "By-Product",
		**secondary_value(l)) for l in ins if l is not main]
	return frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Manufacture", "purpose": "Manufacture", "company": CO,
		"posting_date": date(r["date"]), "posting_time": posting_time, "set_posting_time": 1, "from_bom": 0,
		"bom_no": m.default_bom.get(main["item"]), "fg_completed_qty": abs(main["qty"]),
		"remarks": f"Tally Manufacturing Journal {r['no']}. {r['narr']}".strip(), "items": items})


def stock_journal(r, m, posting_time):
	ins = [l for l in r.get("inv_in", []) if l["qty"]]
	outs = [l for l in r.get("inv_out", []) if l["qty"]]
	key = lambda ls: sorted((l["item"], round(abs(l["qty"]), 3), godown_of(l)) for l in ls)
	if ins and outs and key(ins) == key(outs):
		return None  # batch relabel inside one godown: no movement
	common = dict(company=CO, posting_date=date(r["date"]), posting_time=posting_time, set_posting_time=1,
		remarks=f"Tally Stock Journal {r['no']}. {r['narr']}".strip())
	if ins and outs and sorted((l["item"], round(abs(l["qty"]), 3)) for l in ins) == sorted((l["item"], round(abs(l["qty"]), 3)) for l in outs):
		dest = {l["item"]: godown_of(l) for l in ins}
		items = [stock_row(m, l, "s_warehouse", m.wh(godown_of(l)), t_warehouse=m.wh(dest[l["item"]])) for l in outs]
		return frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Transfer", "purpose": "Material Transfer", "items": items, **common})
	purpose = "Repack" if ins and outs else "Material Receipt" if ins else "Material Issue"
	manual = purpose == "Repack" and len(ins) > 1  # ERPNext wants every output's rate set when a repack has several; use Tally's
	items = [stock_row(m, l, "s_warehouse", m.wh(godown_of(l))) for l in outs] + [stock_row(m, l, "t_warehouse", m.wh(godown_of(l)),
		**({"set_basic_rate_manually": 1, "basic_rate": round(abs(l.get("amount") or 0) / abs(l["qty"]), 6),
			"allow_zero_valuation_rate": 0 if l.get("amount") else 1} if manual else {})) for l in ins]
	return frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": purpose, "purpose": purpose, "items": items, **common})


def physical_stock(r, m, posting_time):
	rows = defaultdict(float)
	for l in r.get("inv", []) + r.get("inv_in", []):
		rows[(l["item"], m.wh(godown_of(l)))] += abs(l["qty"])
	if not rows:
		return None
	return frappe.get_doc({"doctype": "Stock Reconciliation", "purpose": "Stock Reconciliation", "company": CO, "posting_date": date(r["date"]),
		"posting_time": posting_time, "set_posting_time": 1, "expense_account": f"Stock Adjustment - {AB}", "cost_center": m.cost_center,
		"items": [{"item_code": i, "warehouse": w, "qty": q} for (i, w), q in rows.items()]})


def receipt_note(r, m, posting_time):
	party = m.party(r["party"])
	if not party or party[0] != "Supplier":
		raise ValueError(f"Receipt Note party {r['party']!r} is not a Supplier")
	items = []
	for l in r["inv"]:
		row = stock_row(m, l, "warehouse", m.wh(godown_of(l)))
		row.update(rate=abs(l["amount"]) / abs(l["qty"]) if l["amount"] else 0, allow_zero_valuation_rate=0 if l["amount"] else 1)
		items.append(row)
	return frappe.get_doc({"doctype": "Purchase Receipt", "company": CO, "supplier": party[1], "posting_date": date(r["date"]),
		"posting_time": posting_time, "set_posting_time": 1, "supplier_delivery_note": r["ref"] or None,
		"remarks": f"Tally Receipt Note {r['no']}. {r['narr']}".strip(), "items": items})


def invoice(r, m, posting_time, doctype, is_return=False, tracked=()):
	"""Rebuild a Tally invoice. Sales: party debit = grand total; credits on income ledgers are lines, credits on tax / charge
	ledgers are 'Actual' tax rows. Purchases mirror it. Returns flip every sign. Falls back to a Journal Entry."""
	sales = doctype == "Sales Invoice"
	party_lines = [l for l in r["ledgers"] if m.party(l["ledger"])]
	party = m.party(party_lines[0]["ledger"]) if len(party_lines) == 1 else None
	if not party or party[0] != ("Customer" if sales else "Supplier"):
		return journal_with_stock(r, m, posting_time, outward=sales != is_return, tracked=tracked)
	sign = -1 if sales else 1  # the side of the party line on a normal (non-return) invoice: sales debit (-), purchase credit (+)
	if is_return:
		sign = -sign
	total = party_lines[0]["amount"] * sign  # positive on every document
	items, taxes, stock_moved = [], [], False
	tracked_lines = untracked_stock = 0
	for l in r.get("inv", []):
		if not l["qty"]:
			continue
		alloc = l["alloc"][0]["ledger"] if l["alloc"] else None
		amount = abs(l["amount"])
		account = m.account.get(alloc) if alloc else None
		row = {"item_code": l["item"], "qty": -abs(l["qty"]) if is_return else abs(l["qty"]), "uom": m.uom[l["item"]], "stock_uom": m.uom[l["item"]],
			"conversion_factor": 1, "rate": round(amount / abs(l["qty"]), 6), "warehouse": m.wh(godown_of(l)), "cost_center": m.cost_center}
		if account:
			row["income_account" if sales else "expense_account"] = account
		is_tracked = any(b.get("track") and b["track"] in tracked for b in l.get("batches") or [])
		tracked_lines += is_tracked
		untracked_stock += not is_tracked
		items.append(row)
	for l in r["ledgers"]:
		if l is party_lines[0] or not l["amount"]:
			continue
		account = m.account.get(l["ledger"])
		if not account:
			return journal(r, m, voucher_type="Journal Entry")
		# the line's own side relative to the income / expense side of this invoice
		natural = (l["amount"] * -sign) > 0  # same side as the income (sales credit) / expense (purchase debit) lines
		amount = abs(l["amount"])
		if m.acc_type.get(account) == "Tax" or not natural or l["ledger"].lower().startswith(("round", "rounding")):
			taxes.append({"charge_type": "Actual", "account_head": account, "description": l["ledger"], "tax_amount": (amount if natural else -amount) * (-1 if is_return else 1),
				"cost_center": m.cost_center, **({} if sales else {"category": "Total", "add_deduct_tax": "Add"})})
		else:
			items.append({"item_code": NON_STOCK_ITEM, "item_name": l["ledger"][:140], "description": l["ledger"], "qty": -1 if is_return else 1,
				"uom": "Nos", "conversion_factor": 1, "rate": amount, "cost_center": m.cost_center, ("income_account" if sales else "expense_account"): account})
	if not items:
		return journal(r, m, voucher_type="Journal Entry")
	has_stock = any(i["item_code"] != NON_STOCK_ITEM for i in items)
	update_stock = has_stock and not (tracked_lines and not untracked_stock)
	extra = []
	if tracked_lines and untracked_stock:  # mixed: bill without stock, receive the untracked lines on their own
		update_stock = False
		extra.append(frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": CO,
			"posting_date": date(r["date"]), "posting_time": posting_time, "set_posting_time": 1,
			"remarks": f"Stock of untracked lines of Tally {r['vt']} {r['no']}",
			"items": [{"item_code": i["item_code"], "qty": abs(i["qty"]), "t_warehouse": i["warehouse"], "basic_rate": i["rate"], "conversion_factor": 1,
				"uom": i["uom"], "stock_uom": i["stock_uom"]} for i, l in zip([i for i in items if i["item_code"] != NON_STOCK_ITEM], [l for l in r["inv"] if l["qty"]])
				if not any(b.get("track") and b["track"] in tracked for b in l.get("batches") or [])]}))
	doc = {"doctype": doctype, "company": CO, "posting_date": date(r["date"]), "posting_time": posting_time, "set_posting_time": 1,
		"due_date": date(r["date"]), "currency": "INR", "conversion_rate": 1, "disable_rounded_total": 1, "is_return": int(is_return),
		"update_stock": int(update_stock), "items": items, "taxes": taxes, "remarks": f"Tally {r['vt']} {r['no']}. {r['narr']}".strip()[:1000]}
	if sales:
		doc.update(customer=party[1], debit_to=party[2], po_no=None)
	else:
		doc.update(supplier=party[1], credit_to=party[2], bill_no=r["ref"] or r["no"], bill_date=date(r["refdate"]) if r["refdate"] else None)
	inv = frappe.get_doc(doc)
	inv.run_method("set_missing_values")
	inv.calculate_taxes_and_totals()
	target = -total if is_return else total  # a return carries negative totals
	diff = round(target - flt(inv.grand_total), 2)
	if diff:  # rate rounding: keep the party amount exact
		inv.append("taxes", {"charge_type": "Actual", "account_head": f"Rounded Off - {AB}", "description": "Rounding difference (Tally)",
			"tax_amount": diff, "cost_center": m.cost_center, **({} if sales else {"category": "Total", "add_deduct_tax": "Add"})})
		inv.calculate_taxes_and_totals()
	if abs(flt(inv.grand_total) - target) > 0.01:
		raise ValueError(f"grand total {inv.grand_total} != Tally {target}")
	if sales:
		inv.jf_tally_no = r["no"]
	return [*extra, inv]


def journal_with_stock(r, m, posting_time, outward, tracked=()):
	"""An invoice whose party is of the other kind (a sale to a ledger that is only a supplier): the books as a Journal
	Entry, the goods as a Material Issue / Receipt (perpetual inventory is off, so that posts no GL of its own)."""
	docs = [journal(r, m, voucher_type="Journal Entry")]
	lines = [l for l in r.get("inv", []) if l["qty"] and not any(b.get("track") and b["track"] in tracked for b in l.get("batches") or [])]
	if lines:
		purpose = "Material Issue" if outward else "Material Receipt"
		field = "s_warehouse" if outward else "t_warehouse"
		docs.append(frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": purpose, "purpose": purpose, "company": CO,
			"posting_date": date(r["date"]), "posting_time": posting_time, "set_posting_time": 1,
			"remarks": f"Stock of Tally {r['vt']} {r['no']} (party {r['party']})",
			"items": [stock_row(m, l, field, m.wh(godown_of(l)), **({} if outward else {"basic_rate": round(abs(l["amount"]) / abs(l["qty"]), 6)}))
				for l in lines]}))
	return docs


# ───────────────────────────── accounting documents ─────────────────────────────
def accounting(limit=None, until=None):
	m = Maps()
	bills = bill_index()
	made, failed = Counter(), Counter()
	start, k = time.time(), 0
	for r in vouchers():
		if r["vt"] in STOCK_RANK or r["vt"] == "Manufacturing Journal":
			continue
		if until and r["date"] > until:
			break
		if limit and sum(made.values()) + sum(failed.values()) >= limit:
			break
		k += 1
		if r["guid"] in m.done:
			continue
		try:
			frappe.db.savepoint("v")
			doc = payment(r, m, bills) if r["vt"] in PAYMENT_TYPES else None
			if doc is None:
				doc = journal(r, m, bills=bills, voucher_type="Contra Entry" if r["vt"] == "Contra" else "Journal Entry")
			if doc is None:
				continue
			save(doc, r)
			made[doc.doctype] += 1
		except Exception as e:
			frappe.db.rollback(save_point="v")
			failed[r["vt"]] += 1
			fail(r, e)
		if k % 100 == 0:
			frappe.db.commit()
		if k % 1000 == 0:
			say(f"{k} up to {r['date']}: made {dict(made)}, failed {dict(failed)} ({time.time() - start:.0f}s)")
	frappe.db.commit()
	say(f"done: made {dict(made)}, failed {dict(failed)}")


def bill_index():
	"""(party, Tally bill name) -> invoice, for 'Agst Ref' allocations. Sales bills are the Tally voucher number, purchase bills the supplier's reference."""
	idx = {}
	for name, party, no in frappe.db.sql("select name, customer, jf_tally_no from `tabSales Invoice` where docstatus=1 and ifnull(jf_tally_no,'')!='' order by is_return desc"):
		idx[(party, no)] = ("Sales Invoice", name)
	for name, party, bill in frappe.db.sql("select name, supplier, bill_no from `tabPurchase Invoice` where docstatus=1 and ifnull(bill_no,'')!='' order by is_return desc"):
		# a debit note carries the original bill's number: originals come last so they win the key
		idx[(party, bill)] = ("Purchase Invoice", name)
	return idx


def ledger_lines(r):
	lines = [dict(l) for l in r["ledgers"]]
	if r.get("payheads"):  # Tally exports the pay heads only; the net goes to the voucher's party (salary payable)
		heads = defaultdict(float)
		for p in r["payheads"]:
			heads[p["ledger"]] += p["amount"]
		lines += [{"ledger": k, "amount": v} for k, v in heads.items() if round(v, 2)]
		net = round(sum(l["amount"] for l in lines), 2)
		if net:
			lines.append({"ledger": r["party"], "amount": -net})
	if r.get("inv") and round(sum(l["amount"] for l in lines), 2):
		# an invoice posted as a Journal Entry (e.g. a sale to a ledger that is only a supplier): the item values sit in the
		# inventory lines' accounting allocations, not in the ledger list
		for l in r["inv"]:
			lines += [{"ledger": a["ledger"], "amount": a["amount"]} for a in l.get("alloc") or []]
	return [l for l in lines if round(l["amount"], 2)]


def payment(r, m, bills):
	"""One party and one bank / cash ledger -> Payment Entry. Other ledgers are deductions, which ERPNext posts as debits
	(a negative deduction is a credit), so each is minus its Tally amount. Party amount = bank +/- deductions, as in Tally."""
	lines = ledger_lines(r)
	banks = [l for l in lines if m.acc_type.get(m.account.get(l["ledger"])) in ("Bank", "Cash")]
	parties = [l for l in lines if m.party(l["ledger"])]
	if len(banks) != 1 or len(parties) != 1:
		return None
	bank, pl = banks[0], parties[0]
	others = [l for l in lines if l is not bank and l is not pl]
	if any(not m.account.get(l["ledger"]) for l in others):
		return None
	receive = bank["amount"] < 0  # bank debited
	if (pl["amount"] > 0) != receive:  # party must sit on the other side of the bank, else it is a journal
		return None
	party_type, party, party_account = m.party(pl["ledger"])
	bank_account = m.account[bank["ledger"]]
	doc = frappe.get_doc({"doctype": "Payment Entry", "payment_type": "Receive" if receive else "Pay", "company": CO,
		"posting_date": date(r["date"]), "party_type": party_type, "party": party,
		"paid_from": party_account if receive else bank_account, "paid_to": bank_account if receive else party_account,
		"paid_amount": abs(bank["amount"]), "received_amount": abs(bank["amount"]), "source_exchange_rate": 1, "target_exchange_rate": 1,
		"reference_no": (bank.get("bank") or {}).get("INSTRUMENTNUMBER") or r["no"], "reference_date": date(r["date"]),
		"remarks": f"Tally {r['vt']} {r['no']}. {r['narr']}".strip()[:1000],
		"deductions": [{"account": m.account[l["ledger"]], "cost_center": m.cost_center, "amount": round(-l["amount"], 2)} for l in others]})
	if (party_type, receive) in (("Customer", True), ("Supplier", False)):
		allocate(doc, pl, party, bills, abs(pl["amount"]))
	return doc


def allocate(doc, pl, party, bills, cap):
	for b in pl.get("bills") or []:
		ref = bills.get((party, b["name"])) if b["type"] == "Agst Ref" else None
		if not ref or cap <= 0:
			continue
		outstanding = flt(frappe.db.get_value(ref[0], ref[1], "outstanding_amount"))
		amount = round(min(abs(b["amount"]), outstanding, cap), 2)
		if amount <= 0:
			continue
		doc.append("references", {"reference_doctype": ref[0], "reference_name": ref[1], "allocated_amount": amount})
		cap -= amount


def journal(r, m, bills=None, voucher_type="Journal Entry"):
	rows, used = [], Counter()  # used: what this voucher already allocated per invoice (a bill can repeat in one voucher)
	for l in ledger_lines(r):
		party = m.party(l["ledger"])
		amount = round(l["amount"], 2)
		side = "debit_in_account_currency" if amount < 0 else "credit_in_account_currency"
		if party:
			base = {"account": party[2], "party_type": party[0], "party": party[1], "cost_center": m.cost_center}
			left = abs(amount)
			for b in (l.get("bills") or []) if bills else []:
				ref = bills.get((party[1], b["name"])) if b["type"] == "Agst Ref" else None
				if not ref or left <= 0:
					continue
				outstanding = flt(frappe.db.get_value(ref[0], ref[1], "outstanding_amount")) - used[ref]  # only what is still due
				# a reference must settle the invoice: debit a purchase bill, credit a sales bill
				if (ref[0] == "Purchase Invoice") != (side == "debit_in_account_currency"):
					continue
				a = round(min(abs(b["amount"]), outstanding, left), 2)
				if a <= 0:
					continue
				rows.append({**base, side: a, "reference_type": ref[0], "reference_name": ref[1]})
				used[ref] += a
				left = round(left - a, 2)
			if left > 0:
				rows.append({**base, side: left})
		else:
			account = m.account.get(l["ledger"])
			if not account:
				raise ValueError(f"no account for ledger {l['ledger']!r}")
			rows.append({"account": account, side: abs(amount), "cost_center": m.cost_center})
	if not rows:
		return None
	return frappe.get_doc({"doctype": "Journal Entry", "voucher_type": voucher_type, "company": CO, "posting_date": date(r["date"]),
		"cheque_no": r["ref"] or r["no"], "cheque_date": date(r["refdate"] or r["date"]), "title": f"{r['vt']} {r['no']}"[:140],
		"user_remark": f"Tally {r['vt']} {r['no']}. {r['narr']}".strip()[:1000], "accounts": rows})


# ───────────────────────────── reconcile ─────────────────────────────
def reconcile(**_):
	"""Counts per voucher type, failures, and per-ledger Tally movement vs ERPNext GL movement (excluding the opening entry)."""
	m = Maps()
	vt_count, tally_move = Counter(), defaultdict(float)
	for r in vouchers():
		vt_count[r["vt"]] += 1
		if r["vt"] in ("Manufacturing Journal", "Receipt Note"):  # their ledger lines are outside Tally's books
			continue
		lines = ledger_lines(r)  # includes the inventory lines' allocations
		for l in lines:
			p = m.party(l["ledger"])
			key = p[1] if p else m.account.get(l["ledger"], l["ledger"])
			tally_move[key] += -l["amount"]  # debit positive
	erp = defaultdict(float)
	for acc, party, dr in frappe.db.sql("""select account, party, sum(debit-credit) from `tabGL Entry` where is_cancelled=0 and company=%s
		and voucher_no not in (select name from `tabJournal Entry` where title='Tally Opening Balances') group by account, party""", CO):
		erp[party or acc] += flt(dr)
	diffs = sorted(((k, round(tally_move.get(k, 0), 2), round(erp.get(k, 0), 2)) for k in set(tally_move) | set(erp)
		if abs(tally_move.get(k, 0) - erp.get(k, 0)) > 1), key=lambda x: -abs(x[1] - x[2]))
	failures = Counter()
	path = os.path.join(cache_dir(), "failures.jsonl")
	if os.path.exists(path):
		done = m.done
		for line in open(path):
			f = json.loads(line)
			if f["guid"] not in done:
				failures[f["vt"]] += 1
	posted = Counter()
	for dt in DOCTYPES:
		for n, in frappe.db.sql(f"select count(*) from `tab{dt}` where docstatus=1 and ifnull(jf_tally_guid,'')!=''"):
			posted[dt] = n
	say(f"vouchers per type: {dict(vt_count)}")
	say(f"documents posted: {dict(posted)}")
	say(f"open failures by type: {dict(failures)}")
	say(f"ledgers/parties whose movement differs from Tally by more than ₹1: {len(diffs)}")
	for k, t, e in diffs[:40]:
		say(f"   {k}: Tally {t:,.2f}  ERPNext {e:,.2f}  diff {e - t:,.2f}")
	json.dump(diffs, open(os.path.join(cache_dir(), "ledger_diffs.json"), "w"))
	reconcile_stock(m)


IN_TYPES = {"Purchase", "Receipt Note", "Credit Note"}
OUT_TYPES = {"DTA SALES", "Export Invoices", "Debit Note"}


def reconcile_stock(m):
	"""Tally quantity per item and godown (opening + every inward - every outward voucher) vs ERPNext's Bin."""
	tracked = {r["no"] for r in vouchers() if r["vt"] == "Receipt Note"}
	qty = defaultdict(float)
	for item, wh, q in frappe.db.sql("""select i.item_code, i.warehouse, i.qty from `tabStock Reconciliation Item` i
		join `tabStock Reconciliation` r on r.name = i.parent where r.docstatus = 1 and r.purpose = 'Opening Stock'"""):
		qty[(item, wh)] += flt(q)

	def move(line, sign):
		bs = [b for b in line.get("batches") or [] if b.get("qty")] or [{"godown": godown_of(line), "qty": line["qty"]}]
		for b in bs:
			qty[(line["item"], m.wh(b.get("godown")))] += sign * abs(b["qty"])

	for r in vouchers():
		if r["vt"] in ("Manufacturing Journal", "Stock Journal"):
			for l in r.get("inv_in", []):
				move(l, 1)
			for l in r.get("inv_out", []):
				move(l, -1)
		elif r["vt"] in IN_TYPES | OUT_TYPES:
			for l in r.get("inv", []):
				if r["vt"] == "Purchase" and any(b.get("track") in tracked for b in l.get("batches") or []):
					continue  # received on its Receipt Note
				move(l, 1 if r["vt"] in IN_TYPES else -1)
	erp = defaultdict(float)
	for item, wh, q in frappe.db.sql("select item_code, warehouse, actual_qty from tabBin"):
		erp[(item, wh)] = flt(q)
	diffs = sorted(((k, round(qty.get(k, 0), 3), round(erp.get(k, 0), 3)) for k in set(qty) | set(erp)
		if abs(qty.get(k, 0) - erp.get(k, 0)) > 0.001), key=lambda x: -abs(x[1] - x[2]))
	say(f"stock: {len(qty)} item/godown balances checked, {len(diffs)} differ from Tally")
	for (item, wh), t, e in diffs[:30]:
		say(f"   {item} @ {wh}: Tally {t:,.3f}  ERPNext {e:,.3f}")
	json.dump([[list(k), t, e] for k, t, e in diffs], open(os.path.join(cache_dir(), "stock_diffs.json"), "w"))
