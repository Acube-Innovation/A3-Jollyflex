frappe.listview_settings["Mixing Instruction"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		const colour = { Draft: "red", Issued: "green", Superseded: "gray", Cancelled: "red" }[doc.status];
		return [__(doc.status), colour, "status,=," + doc.status];
	},
};
