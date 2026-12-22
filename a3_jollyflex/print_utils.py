"""Helpers for the Jollyflex print formats (exposed to Jinja through hooks.jinja)."""

import frappe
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
	co = frappe.db.get_value("Company", company, ["tax_id", "phone_no", "email", "website", "default_bank_account", "jf_gst_jurisdiction"], as_dict=True) or {}
	link = frappe.db.get_value("Dynamic Link", {"link_doctype": "Company", "link_name": company, "parenttype": "Address"}, "parent")
	a = frappe.db.get_value("Address", link, ["address_line1", "address_line2", "city", "state", "pincode"], as_dict=True) if link else None
	co["address"] = ", ".join(x for x in (a.address_line1, a.address_line2, a.city, a.state, a.pincode) if x) if a else ""
	if co.get("default_bank_account"):
		co["bank"] = frappe.db.get_value("Bank Account", {"account": co.default_bank_account, "company": company}, ["bank", "bank_account_no", "branch_code", "account_name"], as_dict=True)
		co["swift"] = frappe.db.get_value("Bank", co["bank"].bank, "swift_number") if co["bank"] else None
	return co


# Code 128 symbol patterns (value 0-105 data and start codes, 106 stop with its end bar), 1 = bar module, 0 = space.
_CODE128 = "11011001100,11001101100,11001100110,10010011000,10010001100,10001001100,10011001000,10011000100,10001100100,11001001000,11001000100,11000100100,10110011100,10011011100,10011001110,10111001100,10011101100,10011100110,11001110010,11001011100,11001001110,11011100100,11001110100,11101101110,11101001100,11100101100,11100100110,11101100100,11100110100,11100110010,11011011000,11011000110,11000110110,10100011000,10001011000,10001000110,10110001000,10001101000,10001100010,11010001000,11000101000,11000100010,10110111000,10110001110,10001101110,10111011000,10111000110,10001110110,11101110110,11010001110,11000101110,11011101000,11011100010,11011101110,11101011000,11101000110,11100010110,11101101000,11101100010,11100011010,11101111010,11001000010,11110001010,10100110000,10100001100,10010110000,10010000110,10000101100,10000100110,10110010000,10110000100,10011010000,10011000010,10000110100,10000110010,11000010010,11001010000,11110111010,11000010100,10001111010,10100111100,10010111100,10010011110,10111100100,10011110100,10011110010,11110100100,11110010100,11110010010,11011011110,11011110110,11110110110,10101111000,10100011110,10001011110,10111101000,10111100010,11110101000,11110100010,10111011110,10111101110,11101011110,11110101110,11010000100,11010010000,11010011100,1100011101011".split(",")


def code128_svg(value, height: int = 40) -> str:
	"""Code 128-B barcode as an inline SVG, so print formats need no JavaScript. Printable ASCII only."""
	text = str(value or "")
	if not text or any(not 32 <= ord(c) <= 126 for c in text):
		return ""
	codes = [104] + [ord(c) - 32 for c in text]
	codes.append((104 + sum(i * v for i, v in enumerate(codes[1:], 1))) % 103)
	bits = "".join(_CODE128[c] for c in codes) + _CODE128[106]
	x, rects = 0, []
	while x < len(bits):
		if bits[x] == "1":
			run = len(bits[x:]) - len(bits[x:].lstrip("1"))
			rects.append(f'<rect x="{x}" y="0" width="{run}" height="{height}"/>')
			x += run
		else:
			x += 1
	quiet = 10
	return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-quiet} 0 {len(bits) + 2 * quiet} {height}" '
		f'preserveAspectRatio="none" style="width:100%;height:{height}px" fill="#000">{"".join(rects)}</svg>')


def qr_svg(value, size_mm: int = 28) -> str:
	"""QR code as an inline SVG (pyqrcode ships with Frappe), so tags need no JavaScript or image files."""
	import pyqrcode

	if not value:
		return ""
	rows = pyqrcode.create(str(value), error="M").code  # matrix of 0/1, no quiet zone
	n, quiet = len(rows), 4
	cells = "".join(f'<rect x="{x}" y="{y}" width="1" height="1"/>' for y, r in enumerate(rows) for x, v in enumerate(r) if v)
	return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-quiet} {-quiet} {n + 2 * quiet} {n + 2 * quiet}" '
		f'shape-rendering="crispEdges" style="width:{size_mm}mm;height:{size_mm}mm" fill="#000">{cells}</svg>')


def fg_label_rows(doc) -> list[dict]:
	"""One label per finished item of a Manufacture Stock Entry. The code in the QR is the batch, or the work order for items without batches (hose)."""
	from a3_jollyflex.buying.stores import single_batch

	wo = frappe.db.get_value("Work Order", doc.work_order, ["sales_order", "bom_no", "production_item"], as_dict=True) if doc.get("work_order") else None
	customer = frappe.db.get_value("Sales Order", wo.sales_order, "customer_name") if wo and wo.sales_order else None
	rows = []
	for row in doc.items:
		if not (row.is_finished_item and row.t_warehouse):
			continue
		batch = row.get("batch_no") or single_batch(row.get("serial_and_batch_bundle"))
		item = frappe.db.get_value("Item", row.item_code, ["jf_spec_no", "item_name"], as_dict=True)
		rows.append({
			"row": row, "batch": batch, "code": batch or doc.get("work_order") or doc.name,
			"spec_no": item.jf_spec_no, "sales_order": wo.sales_order if wo else None, "customer": customer,
			"bom": row.get("bom_no") or (wo.bom_no if wo else None),
			"qc_pending": frappe.db.get_value("Warehouse", row.t_warehouse, "warehouse_name") == "Restricted Store",
		})
	return rows
