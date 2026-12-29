"""Twelve months of Jollyflex demo data for the Insights dashboards (dev / demo sites only).

    bench --site <site> execute a3_jollyflex.setup.demo_data.create
    bench --site <site> execute a3_jollyflex.setup.demo_data.remove

Everything goes through the normal ERPNext flow (validations, stock and accounting, the Jollyflex
NPD / Material Request / store-release rules), in date order from 1 Jan 2026 to today:
enquiries -> quotations -> sales orders -> delivery -> invoice -> payment, requests -> RFQ -> PO ->
receipt into the Restricted Store -> quality inspection -> release, job work with Mixing
Instructions, work orders, FIM samples and complaints.

Every created document is written to <site>/jf_demo_registry.json; `remove` cancels and deletes
them newest first. Customers, suppliers and items are fictional. Items use the code prefix JFD-.
"""

import json
import os
import random
from datetime import date

import frappe
from frappe.utils import add_days, flt, getdate, today

from a3_jollyflex.dashboard import enabled

COMPANY = "Joll"
START = date(2026, 1, 1)
SEED = 26

REG_FILE = "jf_demo_registry.json"


# ---------------- registry ----------------


class Registry:
	def __init__(self):
		self.path = frappe.get_site_path(REG_FILE)
		self.rows = json.load(open(self.path)) if os.path.exists(self.path) else []

	def add(self, doctype, name):
		self.rows.append([doctype, name])

	def save(self):
		with open(self.path, "w") as f:
			json.dump(self.rows, f, indent=0)


REG = None
FAILED = []
DRY = 0


def commit():
	if not DRY:
		frappe.db.commit()


def keep(doc, submit=False):
	"""Insert (and submit) a document and remember it for `remove`."""
	# a doc built from a dict has no __islocal flag, so "new" means: not in the database yet
	if doc.is_new() or not doc.name or not frappe.db.exists(doc.doctype, doc.name):
		doc.insert()
		REG.add(doc.doctype, doc.name)
	if submit and doc.docstatus == 0:
		doc.submit()
	return doc


def new(doctype, **values):
	return frappe.get_doc({"doctype": doctype, **values})


def dated(doc, d, field="posting_date"):
	doc.set(field, d)
	if doc.meta.has_field("set_posting_time"):
		doc.set_posting_time = 1
	return doc


def backdate(doc, d):
	"""Creation is used by some dashboards (Leads, Batches); demo records get the event date."""
	frappe.db.set_value(doc.doctype, doc.name, "creation", f"{d} 10:00:00", update_modified=False)


# ---------------- masters ----------------

ITEM_GROUPS = ["Rubber Hoses", "NVC Hoses", "Thermoplastic Hose", "Rubber Sheets", "Moulded Parts", "End Fittings"]

# code, name, group, uom, selling rate, valuation rate, bom [(rm, qty per unit)]
PRODUCTS = [
	("JFD-RH-0001", "Rubber Hose 25mm ID 10 bar Water Delivery", "Rubber Hoses", "Meter", 240, 150, [("JFD-RM-NBR", 0.32), ("JFD-RM-CB", 0.14), ("JFD-RM-YARN", 0.05)]),
	("JFD-RH-0002", "Rubber Hose 50mm ID 20 bar Air Hose", "Rubber Hoses", "Meter", 520, 330, [("JFD-RM-NBR", 0.62), ("JFD-RM-CB", 0.26), ("JFD-RM-YARN", 0.11)]),
	("JFD-RH-0003", "Rubber Hose 75mm Suction & Delivery (Wire)", "Rubber Hoses", "Meter", 890, 560, [("JFD-RM-NBR", 0.95), ("JFD-RM-CB", 0.40), ("JFD-RM-WIRE", 0.30)]),
	("JFD-RH-0004", "Oil Resistant Hose 19mm ID 15 bar", "Rubber Hoses", "Meter", 310, 195, [("JFD-RM-NBR", 0.36), ("JFD-RM-CB", 0.15), ("JFD-RM-DOP", 0.03), ("JFD-RM-YARN", 0.05)]),
	("JFD-NVC-0001", "NVC Hose 38mm Fire Fighting", "NVC Hoses", "Meter", 410, 255, [("JFD-RM-EPDM", 0.45), ("JFD-RM-CB", 0.18), ("JFD-RM-YARN", 0.08)]),
	("JFD-NVC-0002", "NVC Hose 63mm Marine Wash Down", "NVC Hoses", "Meter", 690, 430, [("JFD-RM-EPDM", 0.78), ("JFD-RM-CB", 0.30), ("JFD-RM-YARN", 0.12)]),
	("JFD-TH-0001", "Thermoplastic Hydraulic Hose 1/4in", "Thermoplastic Hose", "Meter", 165, 98, [("JFD-RM-TPU", 0.12), ("JFD-RM-YARN", 0.04)]),
	("JFD-TH-0002", "Thermoplastic Hose 1/2in Paint Spray", "Thermoplastic Hose", "Meter", 285, 170, [("JFD-RM-TPU", 0.22), ("JFD-RM-YARN", 0.06)]),
	("JFD-RS-0001", "Rubber Sheet 3mm Neoprene", "Rubber Sheets", "Meter", 760, 470, [("JFD-RM-NBR", 0.90), ("JFD-RM-CB", 0.35), ("JFD-RM-ZNO", 0.04)]),
	("JFD-RS-0002", "Rubber Sheet 6mm EPDM Insertion", "Rubber Sheets", "Meter", 1240, 780, [("JFD-RM-EPDM", 1.45), ("JFD-RM-CB", 0.55), ("JFD-RM-YARN", 0.10)]),
	("JFD-MO-0001", "Moulded Gasket DN100 NBR", "Moulded Parts", "Nos", 95, 52, [("JFD-RM-NBR", 0.08), ("JFD-RM-CB", 0.03)]),
	("JFD-MO-0002", "Moulded Bellow Coupling 80mm", "Moulded Parts", "Nos", 420, 240, [("JFD-RM-EPDM", 0.35), ("JFD-RM-CB", 0.12)]),
	("JFD-FT-0001", "End Fitting SS304 Male Nipple 1in", "End Fittings", "Nos", 260, 170, []),
	("JFD-FT-0002", "End Fitting Hose Clamp Set 50mm", "End Fittings", "Set", 120, 70, []),
]
TRIAL = ("JFD-TRIAL-0001", "Trial: Fuel Dispenser Hose 16mm (NPD)", "NPD Trial", "Meter", 450, 0)

# code, name, valuation rate, needs inspection, batch tracked
RAW = [
	("JFD-RM-NBR", "NBR Rubber Compound Base", 210, 1, 0),
	("JFD-RM-EPDM", "EPDM Polymer", 245, 1, 0),
	("JFD-RM-CB", "Carbon Black N330", 98, 1, 0),
	("JFD-RM-YARN", "Polyester Reinforcement Yarn", 310, 0, 0),
	("JFD-RM-WIRE", "Helical Steel Wire 2.5mm", 120, 0, 0),
	("JFD-RM-DOP", "Plasticizer DOP", 135, 0, 0),
	("JFD-RM-ZNO", "Zinc Oxide", 180, 0, 0),
	("JFD-RM-TPU", "TPU Granules", 290, 0, 0),
	# batch tracked (origin Imported / Domestic on the Batch); purchased only, not in any BOM
	("JFD-RM-NR", "Natural Rubber RSS-4", 195, 0, 1),
]
COMPOUND = ("JFD-CMP-NBR70", "NBR 70 Shore Mixed Compound (job work)", [("JFD-RM-NBR", 0.62), ("JFD-RM-CB", 0.30), ("JFD-RM-ZNO", 0.03)])
MIX_SERVICE = ("JFD-MIX-SVC", "Compound Mixing Job Work Charge")

# name, group, territory, products bought (group names)
CUSTOMERS = [
	("Sagar Marine Engineering", "Commercial", "India", ["NVC Hoses", "Rubber Hoses"]),
	("Bharat Fluid Systems", "Commercial", "India", ["Rubber Hoses", "End Fittings"]),
	("Coastal Defence Stores Depot", "Government", "India", ["NVC Hoses", "Rubber Sheets"]),
	("Deccan Hydraulics", "Commercial", "India", ["Thermoplastic Hose", "End Fittings"]),
	("Ganga Petrochem", "Commercial", "India", ["Rubber Hoses", "Rubber Sheets"]),
	("Shakti Fire Safety Works", "Commercial", "India", ["NVC Hoses"]),
	("Vindhya Mining Services", "Commercial", "India", ["Rubber Hoses", "Moulded Parts"]),
	("Konkan Port Services", "Government", "India", ["Rubber Hoses", "NVC Hoses"]),
	("Aravalli Cement Works", "Commercial", "India", ["Rubber Sheets", "Moulded Parts"]),
	("Malwa Dairy Cooperative", "Non Profit", "India", ["Rubber Hoses", "Moulded Parts"]),
	("Sahyadri Auto Components", "Commercial", "India", ["Thermoplastic Hose", "Moulded Parts"]),
	("Nilgiri Plantation Machinery", "Commercial", "India", ["Rubber Hoses"]),
	("Gulf Industrial Supplies LLC", "Commercial", "Rest Of The World", ["Rubber Hoses", "NVC Hoses"]),
	("Eastern Railway Workshops", "Government", "India", ["Rubber Sheets", "Moulded Parts"]),
]

# name, group, what they supply (RM codes) ; the last one is the mixing job worker
SUPPLIERS = [
	("Mahalaxmi Polymers", "Raw Material", ["JFD-RM-NBR", "JFD-RM-EPDM", "JFD-RM-NR"]),
	("Raghav Carbon Industries", "Raw Material", ["JFD-RM-CB", "JFD-RM-ZNO"]),
	("Sri Balaji Yarns", "Raw Material", ["JFD-RM-YARN"]),
	("Precision Wire Products", "Hardware", ["JFD-RM-WIRE"]),
	("Orbit Chemicals", "Raw Material", ["JFD-RM-DOP", "JFD-RM-TPU"]),
	("Unique Fittings Works", "Hardware", ["JFD-FT-0001", "JFD-FT-0002"]),
	("Euro Elastomers Trading GmbH", "Distributor", ["JFD-RM-EPDM", "JFD-RM-NBR", "JFD-RM-NR"]),
	("Kalpataru Rubber Mixers", "Services", []),
]

UTM = ["Exhibition", "Reference", "Existing Customer", "Cold Calling", "Advertisement", "Walk In", "Campaign"]
CONTACTS = ["Arjun Mehta", "Priya Nair", "Rahul Deshpande", "Sneha Kulkarni", "Vikram Rao", "Anita Sharma", "Karthik Iyer",
	"Meera Joshi", "Suresh Patil", "Divya Menon", "Rohit Verma", "Lakshmi Reddy", "Imran Shaikh", "Pooja Gupta"]
LEAD_COS = ["Orion Agro Pumps", "Trident Dredging", "Navkar Chemicals", "Pioneer Sugar Mills", "Zenith Breweries",
	"Apex Shipbreakers", "Sunrise Textiles", "Metro Water Board", "Everest Paints", "Bluewave Aquaculture",
	"Kesari Foundry", "Highway Infra Projects", "Royal Tanneries", "Silverline Pharma"]
STAGES_OPEN = ["Enquiry received", "Negotiation", "Awaiting customer feedback / TC", "Quotation sent"]
NPD_ASKS = ["Fuel dispenser hose 16mm", "Food grade milk hose 38mm", "High-temp steam hose 25mm", "Acid transfer hose 50mm",
	"Anti-static powder hose 63mm", "Marine bunkering hose 100mm", "Silicone radiator hose 40mm", "Custom bellow 120mm"]


def wh(name):
	return frappe.db.get_value("Warehouse", {"company": COMPANY, "warehouse_name": name, "is_group": 0})


def setup_masters():
	abbr = frappe.get_cached_value("Company", COMPANY, "abbr")
	if not frappe.db.exists("Fiscal Year", "2025-2026"):
		keep(new("Fiscal Year", year="2025-2026", year_start_date="2025-04-01", year_end_date="2026-03-31"))

	bank = f"Demo Bank Current Account - {abbr}"
	if not frappe.db.exists("Account", bank):
		parent = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Bank", "is_group": 1}) or frappe.db.get_value(
			"Account", {"company": COMPANY, "account_name": "Bank Accounts"}
		)
		keep(new("Account", account_name="Demo Bank Current Account", parent_account=parent, company=COMPANY, account_type="Bank"))

	root_group = "Products" if frappe.db.exists("Item Group", "Products") else "All Item Groups"
	for g in ITEM_GROUPS:
		if not frappe.db.exists("Item Group", g):
			keep(new("Item Group", item_group_name=g, parent_item_group=root_group))

	batches_on = frappe.get_single_value("Stock Settings", "enable_serial_and_batch_no_for_item")
	for code, name, rate, inspect, batch in RAW:
		batch = batch if batches_on else 0  # site has batch numbers switched off: no batch tracking
		if not frappe.db.exists("Item", code):
			keep(
				new(
					"Item",
					item_code=code,
					item_name=name,
					item_group="Raw Material",
					stock_uom="Kg",
					is_stock_item=1,
					valuation_rate=rate,
					inspection_required_before_purchase=inspect,
					has_batch_no=batch,
					create_new_batch=batch,
					batch_number_series="JFD-NR-.#####" if batch else None,
				)
			)
	for code, name, group, uom, rate, val, _bom in PRODUCTS:
		if not frappe.db.exists("Item", code):
			keep(new("Item", item_code=code, item_name=name, item_group=group, stock_uom=uom, is_stock_item=1, valuation_rate=val, standard_rate=rate))
	code, name, group, uom, rate, _ = TRIAL
	if not frappe.db.exists("Item", code):
		keep(new("Item", item_code=code, item_name=name, item_group=group, stock_uom=uom, is_stock_item=1, valuation_rate=280, standard_rate=rate))
	if not frappe.db.exists("Item", COMPOUND[0]):
		keep(new("Item", item_code=COMPOUND[0], item_name=COMPOUND[1], item_group="Sub Assemblies" if frappe.db.exists("Item Group", "Sub Assemblies") else "Raw Material",
			stock_uom="Kg", is_stock_item=1, is_sub_contracted_item=1, valuation_rate=230))
	if not frappe.db.exists("Item", MIX_SERVICE[0]):
		keep(new("Item", item_code=MIX_SERVICE[0], item_name=MIX_SERVICE[1], item_group="Services", stock_uom="Kg", is_stock_item=0))

	for name, group, territory, _lines in CUSTOMERS:
		if not frappe.db.exists("Customer", name):
			keep(new("Customer", customer_name=name, customer_group=group if frappe.db.exists("Customer Group", group) else "Commercial", territory=territory))
	for name, group, _ in SUPPLIERS:
		if not frappe.db.exists("Supplier", name):
			keep(new("Supplier", supplier_name=name, supplier_group=group if frappe.db.exists("Supplier Group", group) else "Raw Material"))

	# moulding has an operation, so its work orders get job cards
	for ws in ("Moulding Press 1", "Moulding Press 2"):
		if not frappe.db.exists("Workstation", ws):
			keep(new("Workstation", workstation_name=ws, hour_rate=450))
	if not frappe.db.exists("Operation", "Moulding"):
		keep(new("Operation", name="Moulding", workstation="Moulding Press 1"))

	boms = {}
	for code, _n, group, _u, _r, _v, lines in PRODUCTS:
		if not lines:
			continue
		existing = frappe.db.get_value("BOM", {"item": code, "is_default": 1, "docstatus": 1})
		if existing:
			boms[code] = existing
			continue
		values = {"item": code, "company": COMPANY, "quantity": 1, "is_active": 1, "is_default": 1,
			"items": [{"item_code": rm, "qty": q} for rm, q in lines]}
		if group == "Moulded Parts" and enabled("Manufacturing Settings", "enable_operations_and_job_cards"):
			values.update(with_operations=1, operations=[{"operation": "Moulding", "workstation": random.choice(["Moulding Press 1", "Moulding Press 2"]), "time_in_mins": 6}])
		boms[code] = keep(new("BOM", **values), submit=True).name
	if not frappe.db.get_value("BOM", {"item": COMPOUND[0], "is_default": 1, "docstatus": 1}):
		keep(new("BOM", item=COMPOUND[0], company=COMPANY, quantity=1, is_active=1, is_default=1,
			items=[{"item_code": rm, "qty": q} for rm, q in COMPOUND[2]]), submit=True)
	return boms, bank


def opening_stock(u, fg):
	if frappe.db.exists("Stock Entry", {"remarks": "JFD opening stock", "docstatus": 1}):
		return
	items = [{"item_code": c, "qty": 18000, "basic_rate": r, "t_warehouse": u} for c, _n, r, _i, b in RAW if not b]
	items += [{"item_code": c, "qty": 2500 if uom == "Meter" else 3000, "basic_rate": v, "t_warehouse": fg} for c, _n, _g, uom, _r, v, _b in PRODUCTS]
	items.append({"item_code": TRIAL[0], "qty": 1500, "basic_rate": 280, "t_warehouse": fg})
	se = new("Stock Entry", stock_entry_type="Material Receipt", purpose="Material Receipt", company=COMPANY, remarks="JFD opening stock", items=items)
	keep(dated(se, "2026-01-01"), submit=True)


# ---------------- the year ----------------


def create(company: str = COMPANY, months: int = 12, dry_run: int = 0):
	"""Create the demo year. Re-running adds another round of transactions on top of the first.

	dry_run=1 runs the first `months` months, reports what failed, and rolls everything back."""
	global REG, COMPANY, DRY
	COMPANY, DRY = company, int(dry_run)
	REG = Registry()
	frappe.set_user("Administrator")
	rule_was_disabled = frappe.db.get_value("Assignment Rule", "NPD Review", "disabled")
	try:
		if rule_was_disabled == 0:  # it has no users yet and would refuse every NPD enquiry
			frappe.db.set_value("Assignment Rule", "NPD Review", "disabled", 1)
			frappe.clear_cache(doctype="Assignment Rule")
		random.seed(SEED)
		boms, bank = setup_masters()
		commit()
		Year(boms, bank, int(months)).run()
	finally:
		if DRY:
			frappe.db.rollback()
			print("dry run: rolled back")
		else:
			REG.save()
		if rule_was_disabled == 0:
			frappe.db.set_value("Assignment Rule", "NPD Review", "disabled", 0)
		frappe.db.commit()
	print(f"Created {len(REG.rows)} demo records. {len(FAILED)} steps skipped.")
	for f in FAILED[:40]:
		print("  skipped:", f)


class Year:
	def __init__(self, boms, bank, months=12):
		self.boms, self.bank, self.months = boms, bank, months
		self.r = random.Random(SEED)
		self.today = getdate(today())
		self.events = []
		self.U, self.R, self.FG, self.WIP = wh("Unrestricted Store"), wh("Restricted Store"), wh("Finished Goods"), wh("Work In Progress")
		self.customers = [c[0] for c in CUSTOMERS]
		self.by_group = {}
		for code, _n, group, *_ in PRODUCTS:
			self.by_group.setdefault(group, []).append(code)
		self.rate = {p[0]: p[4] for p in PRODUCTS}
		self.rate[TRIAL[0]] = TRIAL[4]
		self.uom = {p[0]: p[3] for p in PRODUCTS}
		self.uom[TRIAL[0]] = TRIAL[3]
		self.rm_rate = {r[0]: r[2] for r in RAW}
		self.recent_so = []
		self.recent_wo = []
		self.npd_opps = []

	# scheduling: every step is (date, fn); run in date order so stock and ledgers post in sequence
	def at(self, d, fn, label):
		d = getdate(d)
		if START <= d <= self.today:
			self.events.append((d, len(self.events), fn, label))

	def run(self):
		opening_stock(self.U, self.FG)
		for month in range(1, self.months + 1):
			self.plan_month(month)
		self.events.sort(key=lambda e: (e[0], e[1]))
		for i, (d, _seq, fn, label) in enumerate(self.events):
			frappe.db.savepoint("jf_event")
			try:
				fn(str(d))
				commit()
			except Exception as e:
				frappe.db.rollback(save_point="jf_event")
				frappe.clear_messages()
				FAILED.append(f"{d} {label}: {str(e)[:160]}")
			if i % 100 == 0:
				print(f"  {i}/{len(self.events)} {d}")
				if not DRY:
					REG.save()

	def day(self, month, lo=1, hi=27):
		return date(2026, month, self.r.randint(lo, hi))

	def plan_month(self, m):
		r = self.r
		for _ in range(r.randint(5, 9)):
			self.at(self.day(m), self.lead, "lead")
		for _ in range(r.randint(3, 5)):
			self.plan_enquiry(self.day(m), npd=r.random() < 0.35)
		for _ in range(r.randint(5, 8)):
			self.plan_order(self.day(m))
		for _ in range(r.randint(3, 5)):
			self.plan_purchase(self.day(m))
		self.plan_job_work(self.day(m))
		for _ in range(r.randint(5, 8)):
			self.plan_work_order(self.day(m), late=m >= 11)
		self.at(self.day(m), self.fim, "fim")
		if r.random() < 0.7:
			self.at(self.day(m, 10), self.issue, "issue")

	# ---------- CRM ----------

	def lead(self, d):
		r = self.r
		doc = new("Lead", first_name=r.choice(CONTACTS), company_name=r.choice(LEAD_COS), company=COMPANY,
			utm_source=r.choice(UTM), status="Lead")
		keep(doc)
		status = r.choices(["Lead", "Open", "Replied", "Interested", "Opportunity", "Converted", "Do Not Contact"], [3, 3, 2, 2, 2, 2, 1])[0]
		frappe.db.set_value("Lead", doc.name, "status", status, update_modified=False)
		backdate(doc, d)

	def plan_enquiry(self, d, npd):
		r = self.r
		state = {}
		customer = r.choice(self.customers)
		tender = customer in ("Coastal Defence Stores Depot", "Konkan Port Services", "Eastern Railway Workshops") and r.random() < 0.7

		def enquiry(d):
			if npd:
				ask = r.choice(NPD_ASKS)
				items = [{"item_name": ask, "qty": r.choice([100, 200, 500]), "rate": r.choice([380, 520, 760]), "uom": "Meter"}]
			else:
				group = r.choice([g for c in CUSTOMERS if c[0] == customer for g in c[3]])
				code = r.choice(self.by_group[group])
				items = [{"item_code": code, "qty": r.choice([100, 250, 500, 1000]), "rate": self.rate[code], "uom": self.uom[code]}]
			amount = sum(i["qty"] * i["rate"] for i in items)
			values = {"opportunity_from": "Customer", "party_name": customer, "company": COMPANY, "transaction_date": d,
				"items": items, "opportunity_amount": amount, "sales_stage": "Enquiry received", "utm_source": r.choice(UTM)}
			if tender:
				values.update(tender_no=f"TND/{d[:4]}/{r.randint(1000, 9999)}", tender_due_date=add_days(d, r.randint(20, 75)))
			state["opp"] = keep(new("Opportunity", **values)).name
			if npd:
				self.npd_opps.append(state["opp"])

		def progress(d):
			if not state.get("opp"):
				return
			opp = frappe.get_doc("Opportunity", state["opp"])
			opp.sales_stage = "R&D sample in progress" if npd else r.choice(STAGES_OPEN)
			opp.save()  # NPD at this stage opens the R&D project (crm.opportunity.on_update)
			if npd:
				for p in frappe.get_all("Project", filters={"opportunity": opp.name}, pluck="name"):
					REG.add("Project", p)

		def quote(d):
			if not state.get("opp"):
				return
			from erpnext.crm.doctype.opportunity.opportunity import make_quotation

			q = make_quotation(state["opp"])
			q.transaction_date, q.valid_till = d, add_days(d, 30)
			q.quotation_type = "Budgetary" if r.random() < 0.25 else "Firm"
			for row in q.items:
				if not row.item_code:  # NPD lines are quoted as the trial product
					row.item_code, row.item_name, row.uom = TRIAL[0], TRIAL[1], TRIAL[3]
			q.run_method("set_missing_values")
			q.calculate_taxes_and_totals()
			state["q"] = keep(q, submit=True).name
			frappe.db.set_value("Opportunity", state["opp"], "sales_stage", "Quotation sent", update_modified=False)

		def close(d):
			if not state.get("opp") or state.get("ordered"):
				return
			outcome = r.choices(["Lost", "Closed", "Open"], [4, 1, 3])[0]
			if outcome != "Open":
				frappe.db.set_value("Opportunity", state["opp"], "status", outcome, update_modified=False)

		self.at(d, enquiry, "enquiry")
		self.at(add_days(d, r.randint(2, 6)), progress, "enquiry stage")
		if r.random() < 0.75:
			qd = add_days(d, r.randint(8, 25 if npd else 12))
			self.at(qd, quote, "quotation")
			if r.random() < (0.55 if npd else 0.6):
				self.plan_order(add_days(qd, r.randint(6, 20)), from_quote=state, trial=npd)
				return
		self.at(add_days(d, r.randint(30, 60)), close, "enquiry outcome")

	# ---------- sales ----------

	def plan_order(self, d, from_quote=None, trial=False):
		r = self.r
		state = {}
		customer = r.choice(self.customers)

		def order(d):
			if from_quote is not None:
				if not from_quote.get("q"):
					return
				from erpnext.selling.doctype.quotation.quotation import make_sales_order

				# ERPNext checks validity against the real today, which every backdated quote fails
				valid_till = frappe.db.get_value("Quotation", from_quote["q"], "valid_till")
				frappe.db.set_value("Quotation", from_quote["q"], "valid_till", None, update_modified=False)
				so = make_sales_order(from_quote["q"])
				frappe.db.set_value("Quotation", from_quote["q"], "valid_till", valid_till, update_modified=False)
				from_quote["ordered"] = True
			else:
				groups = [g for c in CUSTOMERS if c[0] == customer for g in c[3]]
				lines = []
				for g in r.sample(groups, k=min(len(groups), r.randint(1, 2))):
					code = r.choice(self.by_group[g])
					qty = r.choice([50, 100, 150, 200, 300, 500]) if self.uom[code] == "Meter" else r.choice([100, 200, 500, 1000])
					lines.append({"item_code": code, "qty": qty, "rate": self.rate[code] * r.uniform(0.92, 1.05)})
				so = new("Sales Order", customer=customer, company=COMPANY, items=lines)
			so.transaction_date = d
			for row in so.items:
				row.delivery_date = add_days(d, r.randint(10, 30))
				row.warehouse = self.FG
			so.delivery_date = max(row.delivery_date for row in so.items)
			keep(so)
			if trial:
				from frappe.model.workflow import apply_workflow

				apply_workflow(so, "Send for TC")
				if getdate(d) < add_days(self.today, -45):  # recent trial orders still wait for TC
					apply_workflow(frappe.get_doc("Sales Order", so.name), "Approve")
			else:
				so.submit()
			if frappe.db.get_value("Sales Order", so.name, "docstatus") == 1:
				state["so"] = so.name
				self.recent_so.append(so.name)

		def deliver(d):
			if not state.get("so"):
				return
			from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

			dn = make_delivery_note(state["so"])
			for row in dn.items:
				row.warehouse = self.FG
			state["dn"] = keep(dated(dn, d), submit=True).name

		def bill(d):
			if not state.get("dn"):
				return
			from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

			si = dated(make_sales_invoice(state["dn"]), d)
			si.due_date = add_days(d, r.choice([30, 30, 45, 60]))
			si.payment_schedule = []
			state["si"] = keep(si, submit=True).name

		def collect(d):
			if not state.get("si"):
				return
			self.payment("Sales Invoice", state["si"], d, "Receive")

		self.at(d, order, "sales order")
		dd = add_days(d, r.randint(8, 25))
		self.at(dd, deliver, "delivery")
		self.at(dd, bill, "sales invoice")
		if r.random() < 0.82:
			self.at(add_days(dd, r.randint(20, 75)), collect, "customer payment")

	def payment(self, dt, name, d, kind):
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		pe = get_payment_entry(dt, name)
		pe.posting_date = pe.reference_date = d
		pe.reference_no = f"DEMO-{name[-5:]}-{d[5:7]}"
		pe.mode_of_payment = self.r.choice(["Wire Transfer", "Wire Transfer", "Cheque", "Bank Draft"])
		if kind == "Receive":
			pe.paid_to = self.bank
		else:
			pe.paid_from = self.bank
		pe.setup_party_account_field()
		pe.set_missing_values()
		pe.set_amounts()
		keep(pe, submit=True)

	# ---------- procurement ----------

	def plan_purchase(self, d):
		r = self.r
		state = {}
		supplier, _g, materials = r.choice(SUPPLIERS[:7])
		code = r.choice(materials)
		is_fitting = code.startswith("JFD-FT")
		rate = self.rm_rate.get(code) or next(p[5] for p in PRODUCTS if p[0] == code)
		qty = r.choice([200, 500, 800, 1000, 1500]) if not is_fitting else r.choice([200, 500, 1000])
		inspected = any(x[0] == code and x[3] for x in RAW)
		batch = bool(frappe.db.get_value("Item", code, "has_batch_no"))
		dept = r.choices(["Production", "R&D", "Other"], [6, 2, 1])[0]

		def request(d):
			values = {"material_request_type": "Purchase", "company": COMPANY, "transaction_date": d, "schedule_date": add_days(d, 10),
				"items": [{"item_code": code, "qty": qty, "schedule_date": add_days(d, 10), "warehouse": self.R if inspected else self.U}]}
			if dept == "Production" and self.recent_wo:  # raised for a work order: the plan is the source
				values.update(jf_requesting_department="Production", work_order=self.recent_wo[-1])
			elif dept == "R&D" and self.npd_opps:
				values.update(jf_requesting_department="R&D", jf_opportunity=self.npd_opps[-1])
			else:
				values["jf_requesting_department"] = "Other"
			state["mr"] = keep(new("Material Request", **values), submit=True).name

		def rfq(d):
			if not state.get("mr"):
				return
			from erpnext.stock.doctype.material_request.material_request import make_request_for_quotation

			doc = make_request_for_quotation(state["mr"])
			doc.transaction_date = d
			doc.message_for_supplier = doc.message_for_supplier or "Please quote your best price and delivery."
			others = [s[0] for s in SUPPLIERS[:7] if code in s[2] and s[0] != supplier]
			doc.set("suppliers", [{"supplier": s} for s in [supplier, *others]])
			keep(doc, submit=True)

		def order(d):
			if not state.get("mr"):
				return
			from erpnext.stock.doctype.material_request.material_request import make_purchase_order

			po = make_purchase_order(state["mr"])
			po.supplier, po.transaction_date, po.schedule_date = supplier, d, add_days(d, 8)
			for row in po.items:
				row.rate = rate * r.uniform(0.95, 1.08)
				row.schedule_date = add_days(d, 8)
			po.run_method("set_missing_values")
			po.calculate_taxes_and_totals()
			state["po"] = keep(po, submit=True).name

		def receive(d):
			if not state.get("po"):
				return
			from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

			pr = dated(make_purchase_receipt(state["po"]), d)
			target = self.R if inspected else self.U
			pr.set_warehouse = target
			for row in pr.items:
				row.warehouse = target
			keep(pr)
			state["pr"] = pr.name
			if not inspected:
				pr.submit()
				state["submitted"] = True
				if batch:
					self.tag_batches(pr.name, d)
				return
			# recent receipts wait for the lab; a few fail inspection and stay in draft
			if getdate(d) > add_days(self.today, -6):
				return
			status = "Rejected" if r.random() < 0.08 else "Accepted"
			qi = new("Quality Inspection", inspection_type="Incoming", reference_type="Purchase Receipt", reference_name=pr.name,
				item_code=code, sample_size=r.choice([1, 2, 5]), status=status, inspected_by="Administrator", company=COMPANY,
				report_date=d, remarks="Hardness and tensile within spec" if status == "Accepted" else "Hardness out of range")
			keep(qi, submit=True)
			state["qi"] = qi.name
			if status == "Accepted":
				frappe.get_doc("Purchase Receipt", pr.name).submit()
				state["submitted"] = True

		def release(d):
			if not state.get("qi") or not state.get("submitted"):
				return
			from a3_jollyflex.buying.stores import release_to_store

			se = frappe.get_doc("Stock Entry", release_to_store(state["qi"]))
			REG.add("Stock Entry", se.name)
			dated(se, d).save()
			se.submit()

		def bill(d):
			if not state.get("submitted"):
				return
			from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice

			pi = dated(make_purchase_invoice(state["pr"]), d)
			pi.bill_no, pi.bill_date = f"INV-{r.randint(10000, 99999)}", d
			pi.due_date = add_days(d, 30)
			pi.payment_schedule = []
			state["pi"] = keep(pi, submit=True).name

		def pay(d):
			if state.get("pi"):
				self.payment("Purchase Invoice", state["pi"], d, "Pay")

		self.at(d, request, "material request")
		if r.random() < 0.35:
			self.at(add_days(d, 1), rfq, "rfq")
		od = add_days(d, r.randint(2, 6))
		self.at(od, order, "purchase order")
		rd = add_days(od, r.randint(4, 10))
		self.at(rd, receive, "purchase receipt")
		self.at(add_days(rd, 1), release, "store release")
		self.at(add_days(rd, r.randint(2, 6)), bill, "purchase invoice")
		if r.random() < 0.75:
			self.at(add_days(rd, r.randint(25, 50)), pay, "supplier payment")

	def tag_batches(self, receipt, d):
		bundles = frappe.get_all("Purchase Receipt Item", filters={"parent": receipt}, pluck="serial_and_batch_bundle")
		for batch in frappe.get_all("Serial and Batch Entry", filters={"parent": ["in", [b for b in bundles if b]]}, pluck="batch_no"):
			frappe.db.set_value("Batch", batch, "jf_origin", self.r.choice(["Imported", "Imported", "Domestic"]), update_modified=False)
			frappe.db.set_value("Batch", batch, "creation", f"{d} 10:00:00", update_modified=False)
			REG.add("Batch", batch)

	def plan_job_work(self, d):
		r = self.r
		state = {}
		qty = r.choice([300, 500, 800])

		def order(d):
			worker = SUPPLIERS[-1][0]
			po = new("Purchase Order", supplier=worker, company=COMPANY, is_subcontracted=1, transaction_date=d, schedule_date=add_days(d, 12),
				supplier_warehouse=self.WIP, set_warehouse=self.R,
				items=[{"item_code": MIX_SERVICE[0], "qty": qty, "rate": r.choice([18, 20, 22]), "fg_item": COMPOUND[0], "fg_item_qty": qty,
					"warehouse": self.R, "schedule_date": add_days(d, 12)}])
			keep(po, submit=True)
			from erpnext.buying.doctype.purchase_order.purchase_order import make_subcontracting_order

			sco = make_subcontracting_order(po.name)
			sco.transaction_date = d
			state["sco"] = keep(sco, submit=True).name

		def instruct(d):
			if not state.get("sco"):
				return
			mi = new("Mixing Instruction", subcontracting_order=state["sco"], item_code=COMPOUND[0], company=COMPANY)
			mi.insert()
			REG.add("Mixing Instruction", mi.name)
			for row in mi.items:
				row.supplier_held_qty = round(row.required_qty * r.choice([0, 0, 0.2, 0.4]), 2)
			mi.save()
			mi.submit()
			backdate(mi, d)
			if r.random() < 0.25:  # revised instruction supersedes the first
				mi2 = frappe.copy_doc(mi)
				mi2.insert()
				REG.add("Mixing Instruction", mi2.name)
				mi2.submit()
				backdate(mi2, add_days(d, 2))

		self.at(d, order, "job work order")
		self.at(add_days(d, 1), instruct, "mixing instruction")

	# ---------- production ----------

	def plan_work_order(self, d, late=False):
		r = self.r
		state = {}
		code = r.choice([c for c in self.boms])
		qty = r.choice([100, 200, 300, 500]) if self.uom.get(code) == "Meter" else r.choice([200, 500, 1000])
		moulded = code.startswith("JFD-MO") and bool(frappe.db.get_value("BOM", self.boms[code], "with_operations"))

		def create(d):
			wo = new("Work Order", production_item=code, bom_no=self.boms[code], qty=qty, company=COMPANY,
				planned_start_date=f"{d} 09:00:00", expected_delivery_date=add_days(d, 7),
				wip_warehouse=self.WIP, fg_warehouse=self.FG, source_warehouse=self.U)
			state["wo"] = keep(wo, submit=True).name
			self.recent_wo.append(wo.name)
			for jc in frappe.get_all("Job Card", filters={"work_order": wo.name}, pluck="name"):
				REG.add("Job Card", jc)
				frappe.db.set_value("Job Card", jc, "posting_date", d, update_modified=False)

		def entry(purpose):
			def run(d):
				if not state.get("wo"):
					return
				from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry

				se = frappe.get_doc(make_stock_entry(state["wo"], purpose, qty))
				keep(dated(se, d), submit=True)

			return run

		self.at(d, create, "work order")
		if late and r.random() < 0.4:
			return  # not started yet
		self.at(add_days(d, 1), entry("Material Transfer for Manufacture"), "material transfer")
		if moulded or (late and r.random() < 0.5):
			return  # in process (moulding waits on its job cards)
		self.at(add_days(d, r.randint(2, 5)), entry("Manufacture"), "manufacture")

	# ---------- stores extras ----------

	def fim(self, d):
		from a3_jollyflex.stock.fim import receive_fim

		customer = self.r.choice(self.customers)
		opp = self.npd_opps[-1] if self.npd_opps else None
		name = receive_fim(company=COMPANY, customer=customer, opportunity=opp, posting_date=d,
			items=[{"item_name": f"Customer sample - {self.r.choice(NPD_ASKS)}", "qty": self.r.choice([1, 2, 5]), "uom": "Nos"}],
			remarks="Sample received with RFQ")
		se = frappe.get_doc("Stock Entry", name)
		for row in se.items:
			REG.add("Item", row.item_code)
		REG.add("Stock Entry", name)

	def issue(self, d):
		if not self.recent_so:
			return
		so = self.r.choice(self.recent_so[-15:])
		doc = new("Issue", subject=self.r.choice(["Hose burst below rated pressure", "Wrong fitting size supplied", "Delivery short by one roll",
			"Surface cracks after two weeks", "Test certificate not received"]), customer=frappe.db.get_value("Sales Order", so, "customer"),
			sales_order=so, opening_date=d, raised_by="customer@example.com", priority=None)
		keep(doc)
		if self.r.random() < 0.6:
			frappe.db.set_value("Issue", doc.name, "status", "Closed", update_modified=False)


# ---------------- removal ----------------


def remove():
	"""Cancel and delete every demo record, newest first. Safe to run more than once."""
	frappe.set_user("Administrator")
	reg = Registry()
	left = []
	for doctype, name in reversed(reg.rows):
		if not frappe.db.exists(doctype, name):
			continue
		try:
			doc = frappe.get_doc(doctype, name)
			if doc.docstatus == 1:
				doc.flags.ignore_links = True
				doc.cancel()
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True, delete_permanently=True)
			frappe.db.commit()
		except Exception as e:
			frappe.db.rollback()
			left.append([doctype, name])
			print("  could not remove", doctype, name, str(e)[:120])
	reg.rows = list(reversed(left))
	reg.save()
	print(f"Removed demo data. {len(left)} records left (run remove again or delete by hand).")
