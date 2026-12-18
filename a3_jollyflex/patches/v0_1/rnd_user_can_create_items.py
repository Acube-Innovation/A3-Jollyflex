"""R&D creates the Item of a new product from its NPD (lines with only an item name). Runs once, so a later
change in Role Permission Manager is not undone by migrate."""

import frappe
from frappe.permissions import add_permission, update_permission_property

RND_ROLE = "R&D User"


def execute():
	if not frappe.db.exists("Role", RND_ROLE):
		return
	if not frappe.db.exists("Custom DocPerm", {"parent": "Item", "role": RND_ROLE, "permlevel": 0, "if_owner": 0}):
		add_permission("Item", RND_ROLE)
	for right in ("read", "write", "create"):
		update_permission_property("Item", RND_ROLE, 0, right, 1)
