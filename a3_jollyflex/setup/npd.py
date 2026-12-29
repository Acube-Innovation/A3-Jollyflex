"""NPD setup that cannot be a fixture: the trial Item Group, the Project Template and its Assignment Rule.

Created only when missing, so edits made on the site (task plan, assigned users) survive migrate.
Not fixtures because fixtures load alphabetically and the Project Template validates that its
template Tasks already exist, and because the rule's users are site data.
"""

import frappe

from a3_jollyflex.crm.opportunity import NPD_PROJECT_TEMPLATE
from a3_jollyflex.crm.sales_order import NPD_TRIAL_GROUP

# (subject, start day, duration in days)
NPD_TASKS = [
	("Requirement review with Sales (RFQ, drawing)", 0, 2),
	("Customer sample received (FIM)", 1, 2),
	("Trial BOM and hose trial", 2, 7),
	("Sample costing - NPD Estimate rate", 9, 2),
	("Sample despatch with the quotation", 11, 2),
	("Technical Confirmation from customer", 13, 14),
]
NPD_ASSIGNMENT_RULE = "NPD Review"
RND_ROLE = "R&D User"


def setup_npd():
	create_trial_item_group()
	create_project_template()
	create_assignment_rule()
	grant_rnd_bom_rights()
	grant_sales_bom_read()


def create_trial_item_group():
	"""Products not yet developed; the Sales Order Approval workflow sends them through TC."""
	if frappe.db.exists("Item Group", NPD_TRIAL_GROUP):
		return
	frappe.get_doc(
		{"doctype": "Item Group", "item_group_name": NPD_TRIAL_GROUP, "parent_item_group": trial_group_parent()}
	).insert(ignore_permissions=True)


def trial_group_parent():
	"""Products, as the item master import lays out the groups. The setup wizard makes Products a leaf; it becomes a group
	here as it does in the import, unless items already sit in it, in which case the trial group goes under the root."""
	root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ["in", ["", None]]}, "name")
	products = frappe.db.get_value("Item Group", "Products", "is_group")
	if products is None:
		return root
	if not int(products):
		if frappe.db.exists("Item", {"item_group": "Products"}):
			return root
		frappe.db.set_value("Item Group", "Products", "is_group", 1)
	return "Products"


def create_project_template():
	if frappe.db.exists("Project Template", NPD_PROJECT_TEMPLATE):
		return
	rows = []
	for subject, start, duration in NPD_TASKS:
		task = frappe.db.get_value("Task", {"subject": subject, "is_template": 1}, "name")
		if not task:
			task = (
				frappe.get_doc(
					{
						"doctype": "Task",
						"subject": subject,
						"is_template": 1,
						"status": "Template",
						"priority": "Low",
						"start": start,
						"duration": duration,
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
		rows.append({"task": task, "subject": subject})
	frappe.get_doc(
		{"doctype": "Project Template", "name": NPD_PROJECT_TEMPLATE, "tasks": rows}
	).insert(ignore_permissions=True)


def create_assignment_rule():
	if frappe.db.exists("Assignment Rule", NPD_ASSIGNMENT_RULE):
		return
	# Created disabled: it has no users yet, and Round Robin with no users raises IndexError on every NPD
	# Opportunity save. The site admin adds the Plant Head under Users, then unticks Disabled.
	frappe.get_doc(
		{
			"doctype": "Assignment Rule",
			"name": NPD_ASSIGNMENT_RULE,
			"disabled": 1,
			"document_type": "Opportunity",
			"description": "New NPD enquiries go to the Plant Head for review.",
			"priority": 1,
			"rule": "Round Robin",
			"assign_condition": 'opportunity_type == "NPD"',
			"close_condition": 'status in ("Converted", "Lost", "Closed")',
			"due_date_based_on": "expected_closing",
			"assignment_days": [
				{"day": d}
				for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
			],
		}
	).insert(ignore_permissions=True)


def grant_rnd_bom_rights():
	"""R&D makes the trial BOMs of an NPD. Only when the site has the role and it has no BOM rule yet."""
	from frappe.permissions import add_permission, update_permission_property

	if not frappe.db.exists("Role", RND_ROLE) or frappe.db.exists("Custom DocPerm", {"parent": "BOM", "role": RND_ROLE}):
		return
	add_permission("BOM", RND_ROLE)
	for right in ("write", "create", "submit", "cancel", "amend", "report", "export", "print"):
		update_permission_property("BOM", RND_ROLE, 0, right, 1)


def grant_sales_bom_read():
	"""Sales compares an item's BOMs with the customer's STAMPED needs (Opportunity › Compare BOMs): read only.
	Standard ERPNext gives the sales roles a BOM rule without read, so switch read on in that rule."""
	from frappe.permissions import add_permission, update_permission_property

	for role in ("Sales User", "Sales Manager"):
		rule = {"parent": "BOM", "role": role, "permlevel": 0, "if_owner": 0}
		if not frappe.db.exists("Custom DocPerm", rule):
			add_permission("BOM", role)  # read only
		elif not frappe.db.get_value("Custom DocPerm", rule, "read"):
			update_permission_property("BOM", role, 0, "read", 1)
