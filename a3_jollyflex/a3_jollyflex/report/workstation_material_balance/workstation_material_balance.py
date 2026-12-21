import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	cond = "jc.docstatus < 2"
	if filters.workstation:
		cond += " and jc.workstation = %(workstation)s"
	if filters.item_code:
		cond += " and m.item_code = %(item_code)s"
	if filters.only_open:
		cond += " and m.at_workstation > 0"
	data = frappe.db.sql(
		f"""select jc.workstation, jc.name job_card, jc.work_order, jc.status, m.item_code, m.item_name, m.uom,
			m.opening_qty, m.consumed_qty, m.closing_counted, m.closing_qty, m.at_workstation, m.return_entry
		from `tabJob Card Material Count` m join `tabJob Card` jc on jc.name = m.parent
		where {cond} order by jc.workstation, jc.name, m.idx""",
		filters, as_dict=True)
	col = lambda f, l, t="Data", o=None, w=110: {"fieldname": f, "label": _(l), "fieldtype": t, "options": o, "width": w}
	return [
		col("workstation", "Workstation", "Link", "Workstation", 140), col("job_card", "Job Card", "Link", "Job Card", 120),
		col("work_order", "Work Order", "Link", "Work Order", 120), col("status", "Status"),
		col("item_code", "Material", "Link", "Item", 110), col("item_name", "Item Name", w=180), col("uom", "UOM", w=60),
		col("opening_qty", "Opening", "Float", w=90), col("consumed_qty", "Consumed", "Float", w=90),
		col("closing_counted", "Counted", "Check", w=70), col("closing_qty", "Closing", "Float", w=90),
		col("at_workstation", "At Workstation", "Float", w=110), col("return_entry", "Return Entry", "Link", "Stock Entry", 130),
	], data
