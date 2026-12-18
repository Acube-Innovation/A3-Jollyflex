"""One-time import of the Excel hose trial register (04_INDEX-HOSE-TRIALS.xlsm) into Hose Trial.

	bench --site <site> execute a3_jollyflex.setup.import_hose_trials.run --kwargs "{'path': '<xlsm>', 'dry_run': 1}"

Keeps the register's trial numbers as names. Skips trials already imported, so it can be run again.
Free text that does not map (machine names, odd dates, notes in the spec column) goes to Remarks, nothing is dropped.
"""

import re
from datetime import date, datetime

import frappe
from frappe.utils import flt

SHEETS = {
	"Rubber_Hose": "Rubber Hose",
	"NVC_Hose": "NVC Hose",
	"Rubber_Hose_(Extruded)": "Extruded Rubber Hose",
	"Thermoplastic_Hose": "Thermoplastic Hose",
}
MACHINES = {
	"NVC LINE": "NVC Extrusion High Speed Line",
	"HIGHSPEED LINE": "Rubber Extrusion High Speed Line",
	"THERMOPLASTIC HOSE": "TH Extruder",
}
TRIAL_NO = re.compile(r"^T[RNET]\d{4}-\d+$")
SPEC_NO = re.compile(r"^[A-Z]{2,4}-?\d+[A-Z]?$")


def run(path: str, dry_run: int = 1):
	import openpyxl

	wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
	stats, created, series = {}, [], {}
	frappe.flags.in_import = True
	try:
		for sheet, line in SHEETS.items():
			for row in wb[sheet].iter_rows(values_only=True):
				row = list(row) + [None] * 16
				no = str(row[2] or "").strip()
				if not TRIAL_NO.match(no):
					continue
				doc = make_trial(no, line, row)
				name = unique_name(no, created)
				if frappe.db.exists("Hose Trial", name) and name == no:
					stats["skipped (already imported)"] = stats.get("skipped (already imported)", 0) + 1
					continue
				doc.insert(ignore_permissions=True, set_name=name)
				created.append(name)
				stats[f"{line} · {doc.outcome}"] = stats.get(f"{line} · {doc.outcome}", 0) + 1
				prefix, num = no.rsplit("-", 1)
				series[prefix + "-"] = max(series.get(prefix + "-", 0), int(num))
		for prefix, current in series.items():
			# new trials of an imported month continue after the register's last number
			frappe.db.sql(
				"insert into `tabSeries` (name, current) values (%s, %s) on duplicate key update current = greatest(current, values(current))",
				(prefix, current),
			)
	finally:
		frappe.flags.in_import = False
		if dry_run:
			frappe.db.rollback()
	for k, v in sorted(stats.items()):
		print(f"{v:4}  {k}")
	print(f"{len(created)} trials {'would be ' if dry_run else ''}imported", "(dry run, rolled back)" if dry_run else "")
	if not dry_run:
		frappe.db.commit()
	return created


def make_trial(no: str, line: str, r: list):
	remarks = []
	outcome_text = clean(r[12])
	spec = clean(r[13])
	outcome = map_outcome(outcome_text)
	spec_no = None
	if spec and SPEC_NO.match(spec.upper()):
		spec_no = spec.upper()
	elif spec and spec.lower() in ("pass", "fail"):  # Thermoplastic sheet puts the result in the spec column
		outcome = map_outcome(spec)
	elif spec:
		remarks.append(spec)
	machine = clean(r[9])
	workstation = MACHINES.get((machine or "").upper())
	if machine and not workstation:
		remarks.append(f"Machine in register: {machine}")
	initiated, trial_date = to_date(r[3], remarks, "Initiated"), to_date(r[10], remarks, "Trial date")
	customer_name = clean(r[6])
	customer = customer_name and frappe.db.get_value("Customer", {"customer_name": customer_name})
	if clean(r[14]):
		remarks.append(clean(r[14]))
	dev = clean(r[1])
	return frappe.get_doc(
		{
			"doctype": "Hose Trial",
			"product_line": line,
			"development_type": dev.title() if dev and dev.title() in ("New", "Repeat", "Optimize", "Existing") else None,
			"hose_name": clean(r[7]) or no,
			"hose_length": flt(r[8]) if is_number(r[8]) else None,
			"initiated_on": initiated,
			"initiated_by_name": clean(r[4]),
			"followed_up_by_name": clean(r[5]),
			"customer": customer or None,
			"customer_name": customer_name,
			"workstation": workstation,
			"trial_date": trial_date,
			"trial_spec": clean(r[11]),
			"outcome": outcome,
			"outcome_remarks": outcome_text,
			"spec_no": spec_no,
			"remarks": "\n".join(remarks) or None,
		}
	)


def map_outcome(text: str | None) -> str:
	t = (text or "").upper()
	if "AWAIT" in t:
		return "Awaiting customer feedback"
	if "APPROVED BY CUSTOMER" in t:
		return "Approved by customer"
	if "FAIL" in t:
		return "Failed"
	if any(w in t for w in ("PASS", "SUCCESS", "READY FOR PRODU", "APPROVED FOR PRODU")):
		return "Passed"
	return "Pending"


def unique_name(no: str, created: list) -> str:
	"""The register repeats a number for a Repeat run (TN2610-06): later ones get -2, -3."""
	name, n = no, 1
	while name in created:
		n += 1
		name = f"{no}-{n}"
	return name


def to_date(value, remarks: list, label: str):
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	text = clean(value)
	if not text:
		return None
	m = re.match(r"^(\d{1,2})[/.-]+(\d{1,2})[/.-]*(\d{4})$", text)
	if m:
		d, mth, y = map(int, m.groups())
		try:
			return date(y, mth, d)
		except ValueError:
			pass
	remarks.append(f"{label} in register: {text}")
	return None


def clean(value) -> str | None:
	text = str(value).strip() if value is not None else ""
	return text or None


def is_number(value) -> bool:
	try:
		float(value)
		return True
	except (TypeError, ValueError):
		return False
