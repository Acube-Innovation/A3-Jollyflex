"""Job card priority and rescheduling from the Gantt / Kanban view (meeting 2 Dec, item 3).

A sales order marked Urgent makes its work orders and job cards Urgent (Job Card Priority can also be set per card). When an
Urgent job card is dragged in the Gantt view, or moved to the Urgent column in the Kanban view, the other planned cards on the
same workstation that now overlap it are pushed later, keeping their order and length, so the urgent card is done first.

Two things in ERPNext shape this:
  * the Gantt saves only whole dates (no time of day), so a drag is read as "move by that many days" and keeps the card's time;
  * ERPNext recalculates expected start / end from the scheduled time rows on save, so those rows are moved with the card.
shortcut: pushed cards move by clock time, workstation holidays and shifts are not re-checked; other Urgent cards are not moved.
        Upgrade to a calendar-aware scheduler if cards land on non-working hours.
"""

import frappe
from frappe.utils import get_datetime

URGENT = "Urgent"
NOT_STARTED = ("Open", "Material Transferred", "Partially Transferred")


def before_validate(doc, method=None):
	doc.subject = " · ".join(x for x in (("URGENT" if doc.get("jf_priority") == URGENT else ""), doc.operation, doc.production_item, doc.workstation) if x)
	if doc.is_new() or doc.docstatus != 0 or not doc.expected_start_date:
		return
	old = frappe.db.get_value("Job Card", doc.name, ["expected_start_date", "expected_end_date"], as_dict=True)
	if not old or not old.expected_start_date:
		return
	start, old_start = get_datetime(doc.expected_start_date), get_datetime(old.expected_start_date)
	if start == old_start:
		return
	if start.time().isoformat() == "00:00:00" and old_start.time().isoformat() != "00:00:00":
		start = start.replace(hour=old_start.hour, minute=old_start.minute, second=old_start.second)  # Gantt sends the date only
	delta = start - old_start
	doc.expected_start_date = start
	if old.expected_end_date:
		doc.expected_end_date = get_datetime(old.expected_end_date) + delta
	for row in doc.get("scheduled_time_logs") or []:
		for field in ("from_time", "to_time"):
			if row.get(field):
				row.set(field, get_datetime(row.get(field)) + delta)
	doc.flags.jf_rescheduled = True


def on_update(doc, method=None):
	"""Push the planned cards that the Urgent card now overlaps."""
	if doc.get("jf_priority") != URGENT or doc.docstatus != 0 or not (doc.workstation and doc.expected_start_date and doc.expected_end_date):
		return
	before = doc.get_doc_before_save()
	if before and before.get("jf_priority") == URGENT and not doc.flags.get("jf_rescheduled"):
		return
	cursor = get_datetime(doc.expected_end_date)
	others = frappe.get_all(
		"Job Card",
		filters={"workstation": doc.workstation, "docstatus": 0, "status": ["in", NOT_STARTED], "name": ["!=", doc.name],
			"jf_priority": ["!=", URGENT], "expected_end_date": [">", doc.expected_start_date]},
		fields=["name", "expected_start_date", "expected_end_date"],
		order_by="expected_start_date asc",
	)
	for card in others:
		start, end = get_datetime(card.expected_start_date), get_datetime(card.expected_end_date)
		if start < cursor:
			delta = cursor - start
			frappe.db.set_value("Job Card", card.name, {"expected_start_date": start + delta, "expected_end_date": end + delta}, update_modified=False)
			frappe.db.sql(
				"""update `tabJob Card Scheduled Time` set from_time = from_time + interval %(s)s second,
				to_time = to_time + interval %(s)s second where parent = %(parent)s""",
				{"s": int(delta.total_seconds()), "parent": card.name},
			)
			end += delta
		cursor = max(cursor, end)


def setup_kanban():
	"""Kanban board of job cards by priority: moving a card to Urgent reschedules the planned cards behind it."""
	if frappe.db.exists("Kanban Board", "Job Card Priority"):
		return
	frappe.get_doc(
		{
			"doctype": "Kanban Board",
			"kanban_board_name": "Job Card Priority",
			"reference_doctype": "Job Card",
			"field_name": "jf_priority",
			"private": 0,
			"show_labels": 0,
			"columns": [
				{"column_name": "Urgent", "status": "Active", "indicator": "Red"},
				{"column_name": "Normal", "status": "Active", "indicator": "Blue"},
			],
		}
	).insert(ignore_permissions=True)
