// Copyright (c) 2026, Acube Innovations and contributors
// For license information, please see license.txt

const NPD_STAMPED_FIELDS = [
	"jf_inner_diameter", "jf_outer_diameter", "jf_length", "jf_assembled_dimensions",
	"jf_media_temp_min", "jf_media_temp_max", "jf_ambient_exposure", "jf_application", "jf_resistance",
	"jf_media", "jf_compound", "jf_working_pressure", "jf_spike_pressure", "jf_safety_factor",
	"jf_end_connections", "jf_attachment_method", "jf_lead_time_days", "jf_packaging", "jf_testing_certification",
];

frappe.ui.form.on("NPD", {
	setup(frm) {
		frm.set_query("bom", "trial_boms", () => ({ filters: { item: frm.doc.item_code || "" } }));
		frm.set_query("assigned_to", () => ({ filters: { company: frm.doc.company } }));
	},
	company(frm) {
		if (!frm.doc.company) return;
		frappe.db
			.get_value("Department", { department_name: "Research & Development", company: frm.doc.company }, "name")
			.then(({ message }) => message && frm.set_value("assigned_to", message.name));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Project"), () =>
			frappe.model.open_mapped_doc({ method: "a3_jollyflex.a3_jollyflex.doctype.npd.npd.make_project", frm }), __("Create"));
		frm.add_custom_button(__("Hose Trial"), () =>
			frappe.new_doc("Hose Trial", {
				npd: frm.doc.name, item_code: frm.doc.item_code, hose_name: frm.doc.item_name,
				customer: frm.doc.customer, hose_length: frm.doc.jf_length,
			}), __("Create"));
		if (!frm.doc.item_code) {
			frm.set_intro(__("Set the Item (create it from the Item field if it is new) before making a trial BOM."), "orange");
			return;
		}
		frm.add_custom_button(__("Make Trial BOM"), () => {
			// the new BOM is listed on this NPD when saved (BOM after_insert)
			const values = { item: frm.doc.item_code, company: frm.doc.company, quantity: 1, jf_npd: frm.doc.name, is_default: 0 };
			NPD_STAMPED_FIELDS.forEach((f) => frm.doc[f] && (values[f] = frm.doc[f]));
			frappe.new_doc("BOM", values);
		});
	},
});
