// NPD / RPD routing on Opportunity: pick the BOM that meets the customer's STAMPED criteria, or send the line to R&D.
// Criteria rows shown in Compare BOMs, in STAMPED order (fieldnames as in setup/custom_fields.py).
const JF_STAMPED = [
	["S - Size", [["jf_inner_diameter", "Inner Diameter (mm)"], ["jf_outer_diameter", "Outer Diameter (mm)"], ["jf_length", "Length (m)"], ["jf_assembled_dimensions", "Overall Assembled Dimensions"]]],
	["T - Temperature", [["jf_media_temp_min", "Media Temp Min (°C)"], ["jf_media_temp_max", "Media Temp Max (°C)"], ["jf_ambient_exposure", "Ambient / Sunlight"]]],
	["A - Application", [["jf_application", "Operating Environment"], ["jf_resistance", "Resistance Needs"]]],
	["M - Material / Media", [["jf_media", "Media Conveyed"], ["jf_compound", "Compound / Alloy"]]],
	["P - Pressure", [["jf_working_pressure", "Working Pressure (bar)"], ["jf_spike_pressure", "Spike / Peak (bar)"], ["jf_safety_factor", "Safety Factor"]]],
	["E - Ends", [["jf_end_connections", "Connections, Threads, Flanges"], ["jf_attachment_method", "Attachment Method"]]],
	["D - Delivery", [["jf_lead_time_days", "Lead Time (days)"], ["jf_packaging", "Packaging"], ["jf_testing_certification", "Testing / Certification"]]],
];
const JF_WAITING = ["BOM Selection Pending", "R&D Review"];

frappe.ui.form.on("Opportunity", {
	setup(frm) {
		frm.set_query("jf_bom", "items", (doc, cdt, cdn) => ({
			filters: { item: locals[cdt][cdn].item_code || "", is_active: 1, docstatus: 1 },
		}));
	},
	refresh(frm) {
		const pending = (frm.doc.items || []).filter((r) => r.jf_route === "BOM Selection Pending");
		const review = (frm.doc.items || []).filter((r) => r.jf_route === "R&D Review");
		if (pending.length) {
			frm.set_intro(__("{0} line(s) have several BOMs: use Compare BOMs to pick the one that meets the customer's criteria, or send the line to R&D.", [pending.length]), "orange");
		} else if (review.length) {
			frm.set_intro(__("{0} line(s) are with R&D: R&D sets the R&D Decision (RPD or NPD) on the line.", [review.length]), "blue");
		}
		if (!frm.is_new() && pending.concat(review).length) {
			frm.add_custom_button(__("Compare BOMs"), () => jf_compare_boms(frm));
		}
	},
});

function jf_compare_boms(frm) {
	const rows = (frm.doc.items || []).filter((r) => JF_WAITING.includes(r.jf_route));
	const dialog = new frappe.ui.Dialog({
		title: __("Compare BOMs with the customer's criteria"),
		size: "extra-large",
		fields: [
			{
				fieldname: "row",
				fieldtype: "Select",
				label: __("Line"),
				options: rows.map((r) => ({ value: r.name, label: `${r.idx}: ${r.item_code} ${r.item_name || ""}` })),
				default: rows[0] && rows[0].name,
				change: () => show(),
			},
			{ fieldname: "table", fieldtype: "HTML" },
		],
		secondary_action_label: __("None matches: send to R&D"),
		secondary_action() {
			const row = current_row();
			frappe.model.set_value(row.doctype, row.name, "jf_route", "R&D Review");
			save(__("Line {0} sent to R&D for review.", [row.idx]));
		},
	});

	// the Select has no value until it renders: fall back to the first line
	const current_row = () => locals["Opportunity Item"][dialog.get_value("row") || rows[0].name];

	function save(message) {
		dialog.hide();
		frm.save().then(() => frappe.show_alert({ message, indicator: "green" }));
	}

	function show() {
		const row = current_row();
		const $wrap = dialog.get_field("table").$wrapper.html(`<p class="text-muted">${__("Loading…")}</p>`);
		frappe.call("a3_jollyflex.crm.opportunity.get_bom_comparison", { item_code: row.item_code }).then(({ message: boms }) => {
			const cell = (v) => frappe.utils.escape_html(v == null || v === 0 ? "" : String(v));
			let html = `<div style="overflow-x:auto"><table class="table table-bordered table-sm"><thead><tr><th>${__("Criteria")}</th><th class="bg-light">${__("Customer needs")}</th>`;
			html += boms.map((b) => `<th>${frappe.utils.get_form_link("BOM", b.name, true)}${b.is_default ? ` <span class="text-muted">(${__("Default")})</span>` : ""}</th>`).join("");
			html += "</tr></thead><tbody>";
			for (const [section, fields] of JF_STAMPED) {
				html += `<tr><td colspan="${boms.length + 2}" class="font-weight-bold">${__(section)}</td></tr>`;
				for (const [fieldname, label] of fields) {
					html += `<tr><td>${__(label)}</td><td class="bg-light">${cell(row[fieldname])}</td>${boms.map((b) => `<td>${cell(b[fieldname])}</td>`).join("")}</tr>`;
				}
			}
			html += `<tr><td></td><td class="bg-light"></td>${boms.map((b) => `<td><button class="btn btn-xs btn-primary" data-bom="${frappe.utils.escape_html(b.name)}">${__("Select")}</button></td>`).join("")}</tr>`;
			$wrap.html(html + "</tbody></table></div>");
			$wrap.find("button[data-bom]").on("click", (e) => {
				const bom = $(e.currentTarget).attr("data-bom");
				frappe.model.set_value(row.doctype, row.name, "jf_bom", bom);
				save(__("Line {0}: BOM {1} selected, the line is RPD.", [row.idx, bom]));
			});
		});
	}

	dialog.show();
	show();
}
