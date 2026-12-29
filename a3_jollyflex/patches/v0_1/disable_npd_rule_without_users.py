"""Disable the NPD Review assignment rule while it has no users.

Frappe's Round Robin picks users[0] without checking the list, so a user-less enabled rule raised IndexError
and blocked saving every NPD Opportunity. A rule that already has users is left alone."""

import frappe

from a3_jollyflex.setup.npd import NPD_ASSIGNMENT_RULE


def execute():
	if not frappe.db.exists("Assignment Rule", NPD_ASSIGNMENT_RULE):
		return
	rule = frappe.get_doc("Assignment Rule", NPD_ASSIGNMENT_RULE)
	if not rule.users and not rule.disabled:
		frappe.db.set_value("Assignment Rule", NPD_ASSIGNMENT_RULE, "disabled", 1)
		frappe.clear_cache()
