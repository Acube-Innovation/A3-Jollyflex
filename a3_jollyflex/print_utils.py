"""Helpers for the Jollyflex print formats (exposed to Jinja through hooks.jinja)."""

from frappe.utils import flt


def group_by_family(items) -> list[dict]:
	"""Item rows grouped by Item Group (product family), in order of first appearance.

	Each group carries its rows, its quantity per unit (MTR and NOS are never added together)
	and its amount.
	"""
	groups: dict[str, dict] = {}
	for row in items or []:
		family = row.get("item_group") or "Other"
		group = groups.setdefault(
			family, {"family": family, "rows": [], "qty_by_uom": {}, "amount": 0.0}
		)
		group["rows"].append(row)
		uom = row.get("uom") or row.get("stock_uom") or ""
		group["qty_by_uom"][uom] = group["qty_by_uom"].get(uom, 0.0) + flt(row.get("qty"))
		group["amount"] += flt(row.get("amount"))
	return list(groups.values())


def total_qty_by_uom(items) -> dict[str, float]:
	"""Document quantity per unit, e.g. {"Meter": 120, "Nos": 20}."""
	totals: dict[str, float] = {}
	for row in items or []:
		uom = row.get("uom") or row.get("stock_uom") or ""
		totals[uom] = totals.get(uom, 0.0) + flt(row.get("qty"))
	return totals


MATERIAL_CATEGORY = {
	"STR": "Synthetic Rubber", "NTR": "Natural Rubber", "SPA": "Special Additive", "BLF": "Black Filler", "WHF": "White Filler",
	"PLZ": "Plasticizer", "ANO": "Antioxidant", "AOZ": "Antiozonant", "PGT": "Pigment", "ACC": "Accelerator", "ACT": "Activator",
	"CAG": "Curing Agent", "RET": "Retarder", "PRA": "Processing Aid", "TAK": "Tackifier", "RUA": "Rubber Auxiliary", "BOA": "Bonding Agent",
}
RUBBER = ("STR", "NTR")  # PHR = parts per 100 parts of these


def fmt_weight(kg) -> str:
	"""0.041 kg -> '41 gm'; 14.236 -> '14.236 kg' (the unit the compound sheets use)."""
	kg = flt(kg)
	if abs(kg) < 1:
		return f"{round(kg * 1000):,} gm"
	return f"{kg:,.3f}".rstrip("0").rstrip(".") + " kg"


def compound_recipe(bom) -> dict:
	"""Recipe lines of a compound BOM with category, grade and PHR.

	A final-batch BOM that consumes a master-batch compound (RCM-/RCX- with its own default BOM) is
	opened up so the sheet lists the master-batch materials first, then the additions, as the client's sheet does.
	shortcut: expands one level only, the compound recipes are two-stage (MB -> FB); deeper nesting prints as one line.
	"""
	import frappe

	def lines(b, scale, stage):
		out = []
		for r in b.items:
			sub = frappe.db.get_value("BOM", {"item": r.item_code, "is_default": 1, "docstatus": 1}, "name") if stage == "FB" and r.item_code[:2] == "RC" else None
			if sub:
				mb = frappe.get_doc("BOM", sub)
				out += lines(mb, flt(r.stock_qty) / flt(mb.quantity or 1), "MB")
			else:
				out.append({"stage": stage, "item_code": r.item_code, "item": r.item_name, "qty": flt(r.stock_qty) * scale,
					"grade": ((r.description or "").split("<br>", 1) + [""])[1].split(";")[0].strip(),
					"category": MATERIAL_CATEGORY.get(r.item_code[:3], "")})
		return out

	rows = lines(bom, 1.0, "FB" if bom.item.startswith(("RCF", "RCX")) else "MB")
	base = sum(r["qty"] for r in rows if r["item_code"][:3] in RUBBER) or 0
	for r in rows:
		r["phr"] = round(r["qty"] / base * 100, 2) if base else 0
	stages = []
	for stage in ("MB", "FB"):
		part = [r for r in rows if r["stage"] == stage]
		if part:
			stages.append({"stage": stage, "rows": part, "phr": round(sum(r["phr"] for r in part), 2), "qty": sum(r["qty"] for r in part)})
	if len(stages) == 2:  # FB total PHR includes the master batch
		stages[1]["phr"] = round(stages[0]["phr"] + stages[1]["phr"], 2)
	return {"stages": stages, "base": base}


def company_header(company) -> dict:
	"""GSTIN, phone, email, website, one-line address and default bank account of a company, for print headers."""
	import frappe

	if not company:
		return {}
	co = frappe.db.get_value("Company", company, ["tax_id", "phone_no", "email", "website", "default_bank_account"], as_dict=True) or {}
	link = frappe.db.get_value("Dynamic Link", {"link_doctype": "Company", "link_name": company, "parenttype": "Address"}, "parent")
	a = frappe.db.get_value("Address", link, ["address_line1", "address_line2", "city", "state", "pincode"], as_dict=True) if link else None
	co["address"] = ", ".join(x for x in (a.address_line1, a.address_line2, a.city, a.state, a.pincode) if x) if a else ""
	if co.get("default_bank_account"):
		co["bank"] = frappe.db.get_value("Bank Account", {"account": co.default_bank_account, "company": company}, ["bank", "bank_account_no", "branch_code", "account_name"], as_dict=True)
		co["swift"] = frappe.db.get_value("Bank", co["bank"].bank, "swift_number") if co["bank"] else None
	return co
