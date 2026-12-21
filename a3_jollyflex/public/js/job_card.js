// Job Card: take the counted leftover at the workstation back to the store.
frappe.ui.form.on("Job Card", {
	refresh(frm) {
		if (frm.doc.docstatus === 2 || !frm.doc.jf_material_counts?.some((r) => r.closing_counted && r.closing_qty > 0 && !r.return_entry)) return;
		frm.add_custom_button(__("Return Remaining Material"), () =>
			frappe.call({
				method: "a3_jollyflex.stock.job_card_stock.return_remaining",
				args: { job_card: frm.doc.name },
				freeze: true,
				callback: (r) => r.message && frappe.set_route("Form", "Stock Entry", r.message),
			}), __("Create"));
	},
});
