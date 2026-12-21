"""Master batch needs no QC, final batch always does (store notes 3 Dec, points 8-10).

A master batch (MB, RCM-) is an intermediate with a long shelf life: bought or made in-house, it goes straight to the
Unrestricted Store. A final batch (FB, RCF-) is inspected before use, including one made in-house from a master batch,
so it must land in the Restricted Store until its Quality Inspection releases it (buying/stores.py).
shortcut: the stage is read from the item code prefix (RCM / RCF), as the compound import names them; add an item field if codes change.
"""

import frappe
from frappe import _

from a3_jollyflex.buying.stores import RESTRICTED, UNRESTRICTED, get_warehouse


def compound_stage(item_code: str | None) -> str | None:
	code = (item_code or "").upper()
	return "MB" if code.startswith("RCM") else "FB" if code.startswith("RCF") else None


def validate(doc, method=None):
	if doc.doctype == "Stock Entry":
		if doc.purpose != "Manufacture":
			return
		rows = [(r, "t_warehouse") for r in doc.items if r.is_finished_item]
	else:
		rows = [(r, "warehouse") for r in doc.items]
	restricted, unrestricted = get_warehouse(doc.company, RESTRICTED), get_warehouse(doc.company, UNRESTRICTED)
	for row, field in rows:
		stage = compound_stage(row.item_code)
		if stage == "MB" and row.get(field) == restricted:
			row.set(field, unrestricted)
			frappe.msgprint(_("Row {0}: master batch {1} needs no QC, so it goes to {2}.").format(row.idx, row.item_code, unrestricted), alert=True)
		elif stage == "FB" and row.get(field) == unrestricted:
			frappe.throw(
				_("Row {0}: final batch {1} needs QC approval. Receive it into {2}; the Quality Inspection releases it.").format(row.idx, frappe.bold(row.item_code), restricted),
				title=_("QC Required"),
			)
