// Copyright (c) 2026, Acube Innovations and contributors
// For license information, please see license.txt

frappe.ui.form.on("Hose Trial", {
	setup(frm) {
		frm.set_query("bom", () => ({ filters: frm.doc.item_code ? { item: frm.doc.item_code } : {} }));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Trial Material Issue"), () =>
			frappe.new_doc("Stock Entry", { stock_entry_type: "Material Issue", purpose: "Material Issue", jf_hose_trial: frm.doc.name }),
			__("Create"));
	},
});
