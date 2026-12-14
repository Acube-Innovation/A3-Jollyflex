// Receive -> Customer sample (FIM) on Project and Opportunity. Loaded by both forms; register once.
frappe.provide("a3_jollyflex");

if (!a3_jollyflex.fim) {
	a3_jollyflex.fim = {
		open(defaults) {
			const dialog = new frappe.ui.Dialog({
				title: __("Receive customer sample"),
				size: "large",
				fields: [
					{ fieldname: "customer", fieldtype: "Link", label: __("Customer"), options: "Customer", default: defaults.customer },
					{ fieldname: "cb", fieldtype: "Column Break" },
					{ fieldname: "posting_date", fieldtype: "Date", label: __("Received on"), default: frappe.datetime.get_today(), reqd: 1 },
					{ fieldname: "sb", fieldtype: "Section Break" },
					{
						fieldname: "items",
						fieldtype: "Table",
						label: __("Samples"),
						cannot_add_rows: false,
						in_place_edit: true,
						data: [{ uom: "Nos", qty: 1, rate: 0 }],
						description: __("Leave Item empty and type a name to add a new customer sample to the item master. Leave the value at 0 for no stock value."),
						fields: [
							{ fieldname: "item_code", fieldtype: "Link", label: __("Item"), options: "Item", in_list_view: 1, columns: 3 },
							{ fieldname: "item_name", fieldtype: "Data", label: __("New sample name"), in_list_view: 1, columns: 3 },
							{ fieldname: "qty", fieldtype: "Float", label: __("Qty"), in_list_view: 1, reqd: 1, columns: 1 },
							{ fieldname: "uom", fieldtype: "Link", label: __("Unit"), options: "UOM", in_list_view: 1, columns: 1 },
							{ fieldname: "rate", fieldtype: "Currency", label: __("Value per unit"), in_list_view: 1, columns: 2 },
						],
					},
					{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
				],
				primary_action_label: __("Receive into Lab"),
				primary_action(values) {
					frappe.call({
						method: "a3_jollyflex.stock.fim.receive_fim",
						args: {
							company: defaults.company,
							project: defaults.project,
							opportunity: defaults.opportunity,
							customer: values.customer,
							posting_date: values.posting_date,
							remarks: values.remarks,
							items: values.items || [],
						},
						freeze: true,
						freeze_message: __("Receiving…"),
						callback(r) {
							if (!r.message) return;
							dialog.hide();
							frappe.show_alert({
								message: __("Received into the Lab warehouse: {0}", [frappe.utils.get_form_link("Stock Entry", r.message, true)]),
								indicator: "green",
							});
						},
					});
				},
			});
			dialog.show();
		},
	};

	frappe.ui.form.on("Project", {
		refresh(frm) {
			if (frm.is_new()) return;
			frm.add_custom_button(__("Customer sample (FIM)"), () =>
				a3_jollyflex.fim.open({ company: frm.doc.company, customer: frm.doc.customer, project: frm.doc.name, opportunity: frm.doc.opportunity }),
				__("Receive"));
		},
	});

	frappe.ui.form.on("Opportunity", {
		refresh(frm) {
			if (frm.is_new()) return;
			frm.add_custom_button(__("Customer sample (FIM)"), () =>
				frappe.db.get_value("Project", { opportunity: frm.doc.name }, "name").then(({ message }) =>
					a3_jollyflex.fim.open({
						company: frm.doc.company,
						customer: frm.doc.opportunity_from === "Customer" ? frm.doc.party_name : null,
						project: message && message.name,
						opportunity: frm.doc.name,
					})),
				__("Receive"));
		},
	});
}
