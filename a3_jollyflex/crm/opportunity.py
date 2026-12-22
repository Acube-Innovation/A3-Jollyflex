"""NPD / RPD routing for Opportunity.

Each line is routed by its Item's active, submitted BOMs:
- one BOM: RPD, that BOM is set on the line and the normal CRM flow continues;
- several: the salesman compares them with the customer's STAMPED criteria and picks one (RPD),
  or sends the line to R&D, who decide RPD or NPD;
- none, or no Item code: NPD (a new development item).
Any NPD line makes the Opportunity type NPD; all RPD lines make it RPD. Each NPD line gets an NPD
document, where R&D builds trial BOMs and opens the R&D Project (NPD > Create > Project).
"""

import frappe
from frappe import _
from frappe.utils import cstr, getdate, nowdate

NPD_TYPE = "NPD"
RPD_TYPE = "RPD"
NPD_PROJECT_TEMPLATE = "NPD Development"
PENDING_ROUTE = "BOM Selection Pending"
RND_ROUTE = "R&D Review"
CLOSED_STATUSES = ("Lost", "Closed", "Converted")


def get_dashboard_data(data):
	"""Show NPD in the Opportunity Connections tab (NPD.opportunity links back here)."""
	data.setdefault("transactions", []).append({"label": _("R&D"), "items": ["NPD"]})
	return data


def validate(doc, method=None):
	routes = {set_route(row) for row in doc.get("items") or []}
	if NPD_TYPE in routes:
		doc.opportunity_type = NPD_TYPE
	elif routes == {RPD_TYPE} and frappe.db.exists("Opportunity Type", RPD_TYPE):
		doc.opportunity_type = RPD_TYPE


def set_route(row) -> str:
	"""Route one Opportunity line from its Item's BOMs; returns the route."""
	if row.jf_npd:  # in development: stays NPD even once R&D has made its BOMs
		row.jf_route = NPD_TYPE
		return row.jf_route
	boms = get_item_boms(row.item_code) if row.item_code else []
	if row.jf_bom and row.jf_bom not in boms:
		frappe.throw(
			_("Row {0}: BOM {1} is not an active, submitted BOM of {2}.").format(row.idx, row.jf_bom, row.item_code)
		)
	if row.jf_rnd_decision:  # R&D has decided: their call stands
		row.jf_route = row.jf_rnd_decision
	elif not boms:
		row.jf_route, row.jf_bom = NPD_TYPE, None
	elif len(boms) == 1:
		row.jf_route, row.jf_bom = RPD_TYPE, boms[0]
	elif row.jf_bom:
		row.jf_route = RPD_TYPE
	elif row.jf_route != RND_ROUTE:
		row.jf_route = PENDING_ROUTE
	return row.jf_route


def get_item_boms(item_code: str) -> list[str]:
	return frappe.get_all(
		"BOM", {"item": item_code, "is_active": 1, "docstatus": 1}, pluck="name", order_by="is_default desc, name"
	)


def on_update(doc, method=None):
	if frappe.flags.in_import or frappe.flags.in_patch or frappe.flags.in_install:
		return
	if doc.status in CLOSED_STATUSES:
		return
	create_npds(doc)


def create_npds(doc) -> None:
	"""One NPD per NPD line not yet in development, carrying the line and its STAMPED criteria."""
	from a3_jollyflex.a3_jollyflex.doctype.npd.npd import get_rnd_department
	from a3_jollyflex.setup.custom_fields import STAMPED

	criteria = [f for f, _label, ftype in STAMPED if "Break" not in ftype]
	customer = get_customer(doc)
	for row in doc.get("items") or []:
		if row.jf_route != NPD_TYPE or row.jf_npd:
			continue
		npd = frappe.get_doc(
			{
				"doctype": "NPD",
				"company": doc.company,
				"assigned_to": get_rnd_department(doc.company),
				"opportunity": doc.name,
				"opportunity_item": row.name,
				"customer": customer,
				"customer_name": doc.customer_name or doc.party_name,
				"item_code": row.item_code,
				"item_name": row.item_name or cstr(row.description)[:140] or _("Row {0}").format(row.idx),
				"qty": row.qty,
				"uom": row.uom,
				"description": row.description,
				**{f: row.get(f) for f in criteria},
			}
		)
		npd.flags.ignore_permissions = True
		npd.insert()
		row.db_set("jf_npd", npd.name)
		doc.add_comment(
			"Info",
			_("NPD {0} opened for line {1}.").format(frappe.utils.get_link_to_form("NPD", npd.name), row.idx),
		)


@frappe.whitelist()
def get_bom_comparison(item_code: str) -> list[dict]:
	"""The item's active BOMs with their STAMPED criteria, for the Compare BOMs dialog."""
	from a3_jollyflex.setup.custom_fields import STAMPED

	frappe.has_permission("BOM", "read", throw=True)
	fields = [f for f, _label, ftype in STAMPED if "Break" not in ftype]
	return frappe.get_all(
		"BOM",
		{"item": item_code, "is_active": 1, "docstatus": 1},
		["name", "is_default", *fields],
		order_by="is_default desc, name",
	)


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
