"""R&D routing for Sales Order.

A line in Item Group "NPD Trial" is a product not yet developed. The Sales Order Approval workflow
already forces such orders through "Send for TC"; when an order reaches "Awaiting TC", R&D gets a
Project for the sample: the one already opened from the order's Opportunity, or a new one.
A Sales Manager's "Approve" records the Technical Confirmation (or the bypass).
"""

import frappe
from frappe import _

from a3_jollyflex.crm.opportunity import create_rnd_project, get_npd_project

NPD_TRIAL_GROUP = "NPD Trial"
TC_STATE = "Awaiting TC"


def on_update(doc, method=None):
	if frappe.flags.in_import or frappe.flags.in_patch or frappe.flags.in_install:
		return
	if doc.get("workflow_state") != TC_STATE:
		return
	trial_items = get_trial_items(doc)
	if not trial_items or frappe.db.exists("Project", {"sales_order": doc.name}):
		return
	project = get_opportunity_project(doc)
	if project:
		frappe.db.set_value("Project", project, "sales_order", doc.name)
		doc.add_comment(
			"Info",
			_("R&D Project {0} from the Opportunity continues for this order.").format(
				frappe.utils.get_link_to_form("Project", project)
			),
		)
	else:
		create_rnd_project(
			doc,
			f"{doc.name} - {doc.customer_name or doc.customer}",
			doc.customer,
			{"sales_order": doc.name},
			doc.delivery_date,
			trial_items,
		)


def get_trial_items(doc) -> list[str]:
	return [
		f"{row.item_code}: {row.item_name or ''}".strip(": ")
		for row in doc.get("items") or []
		if row.item_group == NPD_TRIAL_GROUP
	]


def get_opportunity_project(doc) -> str | None:
	"""The R&D Project of the Opportunity behind this order's Quotation, if not yet tied to an order."""
	quotations = {row.prevdoc_docname for row in doc.get("items") or [] if row.prevdoc_docname}
	for quotation in quotations:
		opportunity = frappe.db.get_value("Quotation", quotation, "opportunity")
		project = opportunity and get_npd_project(opportunity)
		if project and not frappe.db.get_value("Project", project, "sales_order"):
			return project
	return None
