"""NPD routing for Opportunity.

An Opportunity line is a *new development item* when it has no Item code, or its Item has no
active, submitted BOM (the product has never been made). Such an Opportunity becomes type NPD,
the standard Assignment Rule hands it to management for review, and once management commits to
the development (Sales Stage "R&D sample in progress") an R&D Project is opened from the Project
Template so R&D can build the sample.
"""

import frappe
from frappe import _
from frappe.utils import cstr, getdate, nowdate

NPD_TYPE = "NPD"
RPD_TYPE = "RPD"
NPD_PROJECT_TEMPLATE = "NPD Development"
CLOSED_STATUSES = ("Lost", "Closed", "Converted")
DEVELOPMENT_STAGE = "R&D sample in progress"


def validate(doc, method=None):
	new_items = get_new_development_items(doc)
	doc.flags.new_development_items = new_items
	if new_items:
		doc.opportunity_type = NPD_TYPE
	elif doc.opportunity_type in (None, "", "Sales") and frappe.db.exists("Opportunity Type", RPD_TYPE):
		doc.opportunity_type = RPD_TYPE


def on_update(doc, method=None):
	if frappe.flags.in_import or frappe.flags.in_patch or frappe.flags.in_install:
		return
	if doc.opportunity_type != NPD_TYPE or doc.status in CLOSED_STATUSES:
		return
	if doc.sales_stage != DEVELOPMENT_STAGE:  # only NPDs management has committed to go to R&D
		return
	new_items = doc.flags.new_development_items
	if new_items is None:
		new_items = get_new_development_items(doc)
	if not new_items or get_npd_project(doc.name):
		return
	create_npd_project(doc, new_items)


def get_new_development_items(doc) -> list[str]:
	"""Labels of the Opportunity lines that are new development items."""
	new_items = []
	for row in doc.get("items") or []:
		if not row.item_code:
			new_items.append(cstr(row.item_name or row.description or _("Row {0}").format(row.idx)))
		elif not frappe.db.exists("BOM", {"item": row.item_code, "is_active": 1, "docstatus": 1}):
			new_items.append(f"{row.item_code}: {row.item_name or ''}".strip(": "))
	return new_items


def get_npd_project(opportunity: str) -> str | None:
	return frappe.db.get_value("Project", {"opportunity": opportunity}, "name") or frappe.db.get_value(
		"Project", {"project_name": ["like", f"{opportunity} - %"]}, "name"
	)


def get_customer(doc) -> str | None:
	if doc.opportunity_from == "Customer":
		return doc.party_name
	if doc.opportunity_from == "Lead":
		return frappe.db.get_value("Customer", {"lead_name": doc.party_name}, "name")
	return None


def create_npd_project(doc, new_items: list[str]) -> str:
	title = cstr(doc.title or doc.customer_name or doc.party_name)
	return create_rnd_project(
		doc, f"{doc.name} - {title}", get_customer(doc), {"opportunity": doc.name}, doc.expected_closing, new_items
	)


def create_rnd_project(doc, project_name: str, customer, links: dict, end_date, new_items: list[str]) -> str:
	"""Open an R&D Project from the NPD template for the sample, linked to the document by `links`."""
	lines = "".join(f"<li>{frappe.utils.escape_html(i)}</li>" for i in new_items)
	project = frappe.get_doc(
		{
			"doctype": "Project",
			"project_name": project_name[:140],
			"project_template": NPD_PROJECT_TEMPLATE
			if frappe.db.exists("Project Template", NPD_PROJECT_TEMPLATE)
			else None,
			"customer": customer,
			"company": doc.company,
			"expected_start_date": nowdate(),
			"status": "Open",
			"notes": _("Sample development for {0} {1} ({2}). New development items:").format(
				_(doc.doctype), doc.name, doc.customer_name or customer or ""
			)
			+ f"<ul>{lines}</ul>",
			**links,
		}
	)
	project.flags.ignore_permissions = True
	project.insert()
	set_project_end_date(project, end_date)
	doc.add_comment(
		"Info",
		_("R&D Project {0} opened for the sample.").format(
			frappe.utils.get_link_to_form("Project", project.name)
		),
	)
	return project.name


def set_project_end_date(project, expected_closing) -> None:
	"""End the Project on the later of the document's closing / delivery date and the last template task.

	The end date is set after the template tasks exist: ERPNext refuses a task that ends after its
	Project, and a close-dated enquiry must not block the sample plan.
	"""
	last_task_end = frappe.db.get_value(
		"Task", {"project": project.name}, "exp_end_date", order_by="exp_end_date desc"
	)
	dates = [getdate(d) for d in (expected_closing, last_task_end) if d]
	if dates:
		project.db_set("expected_end_date", max(dates))
