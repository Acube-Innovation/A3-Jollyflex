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
