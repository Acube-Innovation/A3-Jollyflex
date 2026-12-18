# Copyright (c) 2026, Acube Innovations and contributors
# For license information, please see license.txt

"""New Product Development: one per NPD line of an Opportunity (or made by hand).

R&D makes trial BOMs for the item; the one ticked as actual (submitted) is the product's BOM.
The item and the actual BOM are written back to the Opportunity line so the quotation can follow.
"""

import frappe
from frappe import _
from frappe.model.document import Document

RND_DEPARTMENT = "Research & Development"


def get_rnd_department(company: str | None) -> str | None:
	return frappe.db.get_value("Department", {"department_name": RND_DEPARTMENT, "company": company}, "name")


class NPD(Document):
	def validate(self):
		if not self.assigned_to:
			self.assigned_to = get_rnd_department(self.company)
		self.validate_trial_boms()
		self.status = "Completed" if self.actual_bom else ("Trial" if self.trial_boms else "Open")

	def validate_trial_boms(self):
		seen, actual = set(), []
		for row in self.trial_boms:
			if row.bom in seen:
				frappe.throw(_("Row {0}: BOM {1} is listed twice.").format(row.idx, row.bom))
			seen.add(row.bom)
			bom_item, docstatus = frappe.db.get_value("BOM", row.bom, ["item", "docstatus"])
			if bom_item != self.item_code:
				frappe.throw(_("Row {0}: BOM {1} is for {2}, not {3}.").format(row.idx, row.bom, bom_item, self.item_code))
			if row.is_actual:
				if docstatus != 1:
					frappe.throw(_("Row {0}: submit BOM {1} before marking it as the actual BOM.").format(row.idx, row.bom))
				actual.append(row.bom)
		if len(actual) > 1:
			frappe.throw(_("Only one trial BOM can be the actual BOM."))
		self.actual_bom = actual[0] if actual else None

	def on_update(self):
		"""Give the Opportunity line the item R&D created and the actual BOM."""
		if not self.opportunity_item or not frappe.db.exists("Opportunity Item", self.opportunity_item):
			return
		line = frappe.db.get_value("Opportunity Item", self.opportunity_item, ["item_code", "jf_bom"], as_dict=True)
		values = {}
		if self.item_code and not line.item_code:
			values.update(item_code=self.item_code, item_name=self.item_name, uom=self.uom)
		if self.actual_bom and line.jf_bom != self.actual_bom:
			values["jf_bom"] = self.actual_bom
		if values:
			frappe.db.set_value("Opportunity Item", self.opportunity_item, values)


def add_trial_bom(bom, method=None):
	"""BOM after_insert: a BOM made from an NPD (Make Trial BOM) is listed on it."""
	if not bom.get("jf_npd"):
		return
	npd = frappe.get_doc("NPD", bom.jf_npd)
	if bom.name not in {row.bom for row in npd.trial_boms}:
		npd.append("trial_boms", {"bom": bom.name})
		npd.flags.ignore_permissions = True
		npd.save()


@frappe.whitelist()
def make_project(source_name: str):
	"""Unsaved R&D Project filled from the NPD (Create > Project); the template adds the task plan on save."""
	from frappe.utils import escape_html, flt, nowdate

	from a3_jollyflex.crm.opportunity import NPD_PROJECT_TEMPLATE
	from a3_jollyflex.setup.custom_fields import STAMPED

	npd = frappe.get_doc("NPD", source_name)
	npd.check_permission("read")
	existing = frappe.db.get_value("Project", {"jf_npd": npd.name})
	if existing:
		frappe.throw(
			_("Project {0} is already open for this NPD.").format(frappe.utils.get_link_to_form("Project", existing))
		)
	criteria = "".join(
		f"<li>{escape_html(label)}: {escape_html(str(npd.get(f)))}</li>"
		for f, label, ftype in STAMPED
		if "Break" not in ftype and npd.get(f)
	)
	project = frappe.new_doc("Project")
	project.update(
		{
			"project_name": f"{npd.name} - {npd.item_name}"[:140],
			"project_template": NPD_PROJECT_TEMPLATE
			if frappe.db.exists("Project Template", NPD_PROJECT_TEMPLATE)
			else None,
			"status": "Open",
			"company": npd.company,
			"customer": npd.customer,
			"department": npd.assigned_to,
			"opportunity": npd.opportunity,
			"jf_npd": npd.name,
			"expected_start_date": nowdate(),
			"notes": _("Sample development of {0} ({1}) for {2}.").format(
				escape_html(npd.item_name),
				f"{flt(npd.qty):g} {npd.uom or ''}".strip(),
				escape_html(npd.customer_name or ""),
			)
			+ (f"<p>{_('Customer criteria (STAMPED):')}</p><ul>{criteria}</ul>" if criteria else ""),
		}
	)
	return project


def clear_stale_project_cache(project, method=None):
	"""Project validate: a failed insert leaves its Project cached (Task.update_project caches it) and the
	naming series hands the same name to the next Project; ERPNext's task creation would then write the
	stale copy's dates back and refuse the template tasks."""
	if project.is_new():
		frappe.clear_document_cache("Project", project.name)


def set_project_end_date(project, method=None):
	"""Project after_insert: an NPD Project ends on the later of the enquiry's closing date and its last task."""
	if not project.get("jf_npd") or project.expected_end_date:
		return
	from a3_jollyflex.crm.opportunity import set_project_end_date as set_end

	closing = project.opportunity and frappe.db.get_value("Opportunity", project.opportunity, "expected_closing")
	set_end(project, closing)
