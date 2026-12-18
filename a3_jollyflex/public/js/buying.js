// Buying buttons: release an accepted inspection to store; open a Mixing Instruction from a Job Work Order.
// Loaded by both forms; register once.
frappe.provide("a3_jollyflex");

if (!a3_jollyflex.buying) {
	a3_jollyflex.buying = true;

	frappe.ui.form.on("Quality Inspection", {
		refresh(frm) {
			const receipt = ["Purchase Receipt", "Subcontracting Receipt", "Stock Entry"].includes(frm.doc.reference_type);
			if (frm.doc.docstatus !== 1 || frm.doc.status !== "Accepted" || !receipt) return;
			frm.add_custom_button(__("Release to Unrestricted Store"), () =>
				frappe.call({
					method: "a3_jollyflex.buying.stores.release_to_store",
					args: { quality_inspection: frm.doc.name },
					freeze: true,
					callback: (r) => r.message && frappe.set_route("Form", "Stock Entry", r.message),
				}));
		},
	});

	frappe.ui.form.on("Subcontracting Order", {
		refresh(frm) {
			if (frm.doc.docstatus !== 1) return;
			frm.add_custom_button(__("Mixing Instruction"), () =>
				frappe.new_doc("Mixing Instruction", {
					subcontracting_order: frm.doc.name,
					item_code: frm.doc.items.length === 1 ? frm.doc.items[0].item_code : undefined,
				}),
				__("Create"));
		},
	});
}
