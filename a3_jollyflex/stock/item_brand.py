"""Brands and grades of an item: one item, many brands / trade names it is bought as (Item > Brands / Grades).

The table's names are also kept in one hidden line (jf_brand_search) that is part of the Item search fields, so typing
"Pilcure CBS" in any item field finds Accelerator CBS.
"""

import re

import frappe
from frappe import _
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

SEARCH_FIELD = "jf_brand_search"
ROUTE_FIELD = "jf_route_codes"  # the item's other WIP codes, so searching WIP-5009 finds the item


def validate(doc, method=None):
	rows = doc.get("jf_brand_grades") or []
	seen = set()
	for row in rows:
		for f in ("grade", "remarks"):
			if row.get(f):
				row.set(f, row.get(f).strip())
		if not (row.brand or row.grade):
			frappe.throw(_("Brands / Grades row #{0}: enter a Brand or a Grade / Trade Name.").format(row.idx))
		key = ((row.brand or "").lower(), (row.grade or "").lower())
		if key in seen:
			frappe.throw(_("Brands / Grades row #{0}: {1} is entered twice.").format(row.idx, " ".join(filter(None, [row.brand, row.grade]))))
		seen.add(key)
	defaults = [r for r in rows if r.is_default]
	if len(defaults) > 1:
		frappe.throw(_("Brands / Grades: only one row can be the Default (rows {0}).").format(", ".join(str(r.idx) for r in defaults)))
	names = []
	for row in rows:
		for name in (row.brand, row.grade, row.manufacturer):
			if name and name.lower() not in (n.lower() for n in names):
				names.append(name)
	doc.set(SEARCH_FIELD, ", ".join(names) or None)
	if doc.meta.has_field(ROUTE_FIELD):
		codes = list(dict.fromkeys(r.wip_code.strip() for r in doc.get("jf_station_routes") or [] if r.wip_code and r.wip_code.strip() != doc.name))
		doc.set(ROUTE_FIELD, ", ".join(codes) or None)


def add_to_item_search():
	"""Make the alias (job order name) and the brand / grade names part of the Item search (link fields, list search).
	Run on install and migrate."""
	meta = frappe.get_meta("Item")
	fields = [f.strip() for f in (meta.search_fields or "").split(",") if f.strip()]
	add = [f for f in ("jf_alias_name", SEARCH_FIELD, ROUTE_FIELD, "jf_mpn") if f not in fields and meta.has_field(f)]
	if not add:
		return
	make_property_setter("Item", None, "search_fields", ",".join([*fields, *add]), "Data", for_doctype=True,
		validate_fields_for_doctype=False)


def fill_from_tally_aliases():
	"""Items imported from Tally carry their alias as 'Also called: ...' in the description. Add each one as a grade row.
	Skips aliases the item already has, so it can be run again."""
	made = 0
	for name, description in frappe.db.sql("select name, description from tabItem where description like '%%Also called:%%'"):
		match = re.search(r"Also called: (.*?)(?:<br>|$)", description or "")
		if not match:
			continue
		doc = frappe.get_doc("Item", name)
		have = {(r.grade or "").lower() for r in doc.get("jf_brand_grades") or []}
		new = [a.strip() for a in match.group(1).split(";") if a.strip() and a.strip().lower() not in have]
		if not new:
			continue
		for alias in new:
			doc.append("jf_brand_grades", {"grade": alias, "remarks": "Alias in Tally"})
		doc.flags.ignore_permissions = True
		doc.save()
		made += len(new)
	frappe.db.commit()
	print(f"added {made} brand / grade rows from Tally aliases")
