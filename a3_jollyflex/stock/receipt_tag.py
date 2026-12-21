"""Batch tagging of received material (store notes 3 Dec: tag, supplier batch, L1 / L2 / L3).

On submit of a Purchase Receipt every batch-tracked line without a batch gets one:
  * a new delivery of a supplier batch already received (same item, supplier, supplier batch no.) keeps that batch's base number
    and takes the next lot: <base>-L1, <base>-L2, <base>-L3 ...
  * otherwise a new base number is drawn from the item's own series (<item>-YYMM-###) and the first lot is L1.
The Batch carries supplier, supplier batch no. and manufacturing date; the Material Tag print format prints them on the label.
"""

import frappe
from frappe import _
from frappe.model.naming import make_autoname


def before_submit(doc, method=None):
	"""Runs before ERPNext's on_submit, which builds the serial and batch bundle from batch_no."""
	made: dict[tuple, int] = {}  # lots taken within this receipt, for repeated lines of one supplier batch
	for row in doc.items:
		if not (row.qty and frappe.db.get_value("Item", row.item_code, "has_batch_no")):
			continue
		if row.batch_no or row.serial_and_batch_bundle:
			continue
		supplier_batch = (row.get("jf_supplier_batch_no") or "").strip()
		base, lot = _next_lot(row.item_code, doc.supplier, supplier_batch, made)
		batch = frappe.get_doc(
			{
				"doctype": "Batch",
				"batch_id": f"{base}-L{lot}",
				"item": row.item_code,
				"supplier": doc.supplier,
				"manufacturing_date": row.get("jf_mfg_date"),
				"reference_doctype": doc.doctype,
				"reference_name": doc.name,
				"jf_supplier_batch_no": supplier_batch,
				"jf_base_batch": base,
				"jf_lot_no": lot,
			}
		).insert(ignore_permissions=True)
		row.use_serial_batch_fields = 1
		row.batch_no = batch.name


def _next_lot(item: str, supplier: str, supplier_batch: str, made: dict) -> tuple[str, int]:
	if supplier_batch:
		key = (item, supplier, supplier_batch)
		prior = frappe.get_all(
			"Batch",
			filters={"item": item, "supplier": supplier, "jf_supplier_batch_no": supplier_batch},
			fields=["jf_base_batch", "jf_lot_no"],
			order_by="jf_lot_no desc",
			limit=1,
		)
		if prior and prior[0].jf_base_batch:
			lot = max(prior[0].jf_lot_no or 0, made.get(key, 0)) + 1
			made[key] = lot
			return prior[0].jf_base_batch, lot
		if key in made:  # a second line of the same new supplier batch inside this receipt
			made[key] += 1
			return made[(*key, "base")], made[key]
	base = make_autoname(f"{item}-.YY.MM.-.###")
	if supplier_batch:
		made[(item, supplier, supplier_batch)] = 1
		made[(item, supplier, supplier_batch, "base")] = base
	return base, 1
