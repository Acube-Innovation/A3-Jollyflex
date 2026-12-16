"""Every purchase traces back to its requirement: R&D (Opportunity), Production (Sales Order) or
Maintenance (Maintenance Schedule). Proposal rule 13.1."""

import frappe
from frappe import _

CHECKED_TYPES = ("Purchase", "Material Transfer", "Subcontracting")


def validate(doc, method=None):
	if frappe.flags.in_import or frappe.flags.in_patch or frappe.flags.in_install:
		return
	set_source(doc)
	if doc.material_request_type not in CHECKED_TYPES or doc.auto_created_via_reorder:
		return  # stock reorder has no requirement behind it

	department = doc.jf_requesting_department
	if not department:
		frappe.throw(_("Set the Requesting Department."), title=_("Requirement source missing"))
	if department == "R&D" and not doc.jf_opportunity:
		frappe.throw(_("An R&D requirement needs its Opportunity."), title=_("Requirement source missing"))
	if department == "Maintenance" and not doc.jf_maintenance_schedule:
		frappe.throw(_("A Maintenance requirement needs its Maintenance Schedule."), title=_("Requirement source missing"))
	if department == "Production" and not is_planned(doc):
		missing = [str(row.idx) for row in doc.items if not row.sales_order]
		if missing:
			frappe.throw(
				_("A Production requirement needs a Sales Order on every line. Missing on row(s) {0}.").format(", ".join(missing)),
				title=_("Requirement source missing"),
			)


def set_source(doc):
	"""Fill what the document already tells us, so users rarely type it."""
	if not doc.jf_opportunity:
		projects = {row.project for row in doc.items if row.project}
		for project in projects:
			if opportunity := frappe.db.get_value("Project", project, "opportunity"):
				doc.jf_opportunity = opportunity
				break
	if not doc.jf_requesting_department:
		if doc.jf_opportunity:
			doc.jf_requesting_department = "R&D"
		elif doc.jf_maintenance_schedule:
			doc.jf_requesting_department = "Maintenance"
		elif is_planned(doc) or any(row.sales_order for row in doc.items):
			doc.jf_requesting_department = "Production"


def is_planned(doc) -> bool:
	"""Raised by a Work Order, Job Card or Production Plan: the plan is the production source."""
	return bool(doc.get("work_order") or doc.get("job_card") or any(row.get("production_plan") for row in doc.items))
