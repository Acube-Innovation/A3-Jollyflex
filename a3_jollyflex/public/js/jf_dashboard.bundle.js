// Jollyflex Insights: light red & white dashboards, one per workspace of the "Jollyflex Insights"
// module. Mounted by the "Jollyflex ... Dashboard" Custom HTML Blocks (setup/dashboard_blocks.py).
// Blocks render in a shadow root, so the stylesheet is linked into the root and no global
// <use href="#icon"> icons are used. All numbers and click targets come from a3_jollyflex.dashboard.

// red accent paired with slate greys so neighbouring series stay distinguishable
const JF_TONES = ["#e05252", "#9aa4b2", "#f29b9b", "#5f6b7a", "#c43c3c", "#d3d8de", "#fbd3d3", "#7d8794"];
const JF_METHOD = "a3_jollyflex.dashboard.get_module_data";

// Shortcuts tab: doctypes get a live count, "+ New" and "List"; reports open directly.
const JF_MODULES = {
	overview: {
		label: "Business Overview",
		doctypes: ["Opportunity", "Quotation", "Sales Order", "Material Request", "Purchase Order", "Purchase Receipt",
			"Quality Inspection", "Work Order", "Stock Entry", "Sales Invoice", "Payment Entry"],
		reports: ["Sales Analytics", "Purchase Analytics", "Stock Balance", "Accounts Receivable", "Buying Traceability", "Cash Flow Forecast"],
	},
	sales: {
		label: "Sales",
		doctypes: ["Quotation", "Sales Order", "Delivery Note", "Sales Invoice", "Customer", "Item Price", "Issue"],
		reports: ["Sales Analytics", "Sales Order Analysis", "Item-wise Sales History", "Sales Person-wise Transaction Summary"],
	},
	crm: {
		label: "CRM & NPD",
		doctypes: ["Lead", "Opportunity", "Quotation", "Project", "Customer", "Contact", "Prospect"],
		reports: ["Lead Details", "Sales Pipeline Analytics", "Opportunity Summary by Sales Stage", "Lost Opportunity"],
		pages: [["Sales Funnel", "sales-funnel"]],
	},
	procurement: {
		label: "Procurement",
		doctypes: ["Material Request", "Request for Quotation", "Supplier Quotation", "Purchase Order",
			"Subcontracting Order", "Mixing Instruction", "Purchase Invoice", "Supplier"],
		reports: ["Buying Traceability", "Purchase Analytics", "Purchase Order Analysis", "Item-wise Purchase History"],
	},
	production: {
		label: "Production",
		doctypes: ["BOM", "Work Order", "Job Card", "Production Plan", "Mixing Instruction", "Workstation", "Routing"],
		reports: ["Production Planning Report", "Work Order Summary", "BOM Explorer", "Job Card Summary"],
	},
	stores: {
		label: "Stores & Quality",
		doctypes: ["Purchase Receipt", "Quality Inspection", "Stock Entry", "Item", "Batch", "Warehouse", "Stock Reconciliation", "Delivery Note"],
		reports: ["Stock Balance", "Stock Ledger", "Stock Projected Qty", "Stock Ageing", "Batch-Wise Balance History"],
	},
	accounts: {
		label: "Accounts",
		doctypes: ["Sales Invoice", "Purchase Invoice", "Payment Entry", "Journal Entry", "Account", "Cost Center"],
		reports: ["Accounts Receivable", "Accounts Payable", "General Ledger", "Profit and Loss Statement", "Balance Sheet", "Cash Flow Forecast"],
	},
};

window.JollyflexDashboard = class JollyflexDashboard {
	constructor(root, module) {
		this.module = module;
		this.m = JF_MODULES[module];
		this.charts = [];
		// lets jf_desk.bundle.css widen the workspace page while this block is on it
		root.getRootNode().host?.classList.add("jf-host");
		this.$root = $(root).addClass("jf-dash").html(`
			<link rel="stylesheet" href="${frappe.assets.bundled_asset("jf_dashboard.bundle.css")}">
			<div class="jf-hero">
				<div>
					<div class="jf-kicker">${__("Jollyflex Insights")}</div>
					<h3 class="jf-title">${__(this.m.label)}</h3>
				</div>
				<div class="jf-filters">
					<label>${__("Company")}<select class="jf-company"></select></label>
					<label>${__("From")}<input type="date" class="jf-from"
						value="${frappe.datetime.add_months(frappe.datetime.month_start(), -11)}"></label>
					<label>${__("To")}<input type="date" class="jf-to" value="${frappe.datetime.get_today()}"></label>
					<button class="jf-refresh">⟳ ${__("Refresh")}</button>
				</div>
			</div>
			<div class="jf-tabs" role="tablist">
				<button class="jf-tab active" role="tab" data-tab="analysis">${__("Analysis")}</button>
				<button class="jf-tab" role="tab" data-tab="shortcuts">${__("Shortcuts")}</button>
			</div>
			<div class="jf-pane" data-pane="analysis"><div class="jf-empty">${__("Loading…")}</div></div>
			<div class="jf-pane" data-pane="shortcuts" hidden></div>`);

		this.bind();
		this.load_companies().then(() => this.refresh());
	}

	async load_companies() {
		const companies = await frappe.db.get_list("Company", { pluck: "name", limit: 100 });
		const def = frappe.defaults.get_user_default("company");
		this.$root.find(".jf-company").html(companies.map((c) =>
			`<option ${c === def ? "selected" : ""}>${frappe.utils.escape_html(c)}</option>`).join(""));
	}

	bind() {
		const $r = this.$root;
		$r.on("click", ".jf-tab", (e) => {
			const tab = $(e.currentTarget).data("tab");
			$r.find(".jf-tab").removeClass("active").filter(`[data-tab="${tab}"]`).addClass("active");
			$r.find(".jf-pane").attr("hidden", true).filter(`[data-pane="${tab}"]`).attr("hidden", false);
			if (tab === "shortcuts" && !this.shortcuts_done) this.render_shortcuts();
		});
		$r.on("change", ".jf-company, .jf-from, .jf-to", () => this.refresh());
		$r.on("click", ".jf-refresh", () => this.refresh());
		// every clickable element carries its drill-down target in data-go
		$r.on("click", "[data-go]", (e) => {
			e.preventDefault();
			this.go(JSON.parse(decodeURIComponent(e.currentTarget.dataset.go)));
		});
		$r.on("keydown", "[data-go][tabindex]", (e) => {
			if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.currentTarget.click(); }
		});
		$r.on("click", ".jf-toggle button", (e) => {
			$(e.currentTarget).addClass("active").siblings().removeClass("active");
			this.draw_trend($(e.currentTarget).data("type"));
		});
		$r.on("input", ".jf-search", (e) => {
			const q = e.target.value.toLowerCase();
			$r.find(".jf-sc").each((_, el) => $(el).toggle(el.textContent.toLowerCase().includes(q)));
		});
	}

	go(t) {
		if (t.report) return frappe.set_route("query-report", t.report);
		if (t.page) return frappe.set_route(t.page);
		if (t.new) return frappe.new_doc(t.doctype);
		if (t.name) return frappe.set_route("Form", t.doctype, t.name);
		frappe.route_options = t.filters || {};
		frappe.set_route("List", t.doctype);
	}

	go_attr(target, focusable = true) {
		if (!target) return "";
		return `data-go="${encodeURIComponent(JSON.stringify(target))}" ${focusable ? 'tabindex="0" role="link"' : ""}`;
	}

	fmt(v, fmt) {
		if (fmt === "currency") return format_currency(v, this.data.currency, 0);
		if (fmt === "percent") return `${format_number(v, null, 1)}%`;
		return format_number(v, null, 0);
	}

	// ---------------- Analysis tab ----------------

	async refresh() {
		const $pane = this.$root.find('[data-pane="analysis"]').addClass("jf-loading");
		try {
			const { message } = await frappe.call({
				method: JF_METHOD,
				args: {
					module: this.module,
					company: this.$root.find(".jf-company").val(),
					from_date: this.$root.find(".jf-from").val(),
					to_date: this.$root.find(".jf-to").val(),
				},
			});
			this.data = message;
			this.render_analysis();
		} finally {
			$pane.removeClass("jf-loading");
		}
	}

	render_analysis() {
		const d = this.data;
		this.charts.forEach((c) => c?.destroy?.());
		this.charts = [];
		const $pane = this.$root.find('[data-pane="analysis"]').html(`
			<div class="jf-kpis">${d.kpis.map((k) => this.kpi_html(k)).join("")}</div>
			<div class="jf-grid">
				<div class="jf-card jf-wide">
					<div class="jf-card-head">
						<span class="jf-card-title">${d.trend.title}</span>
						<span class="jf-hint">${__("Click a month to open its documents")}</span>
						<div class="jf-toggle">
							<button class="active" data-type="bar">${__("Bar")}</button>
							<button data-type="line">${__("Line")}</button>
							<button data-type="area">${__("Area")}</button>
						</div>
					</div>
					<div class="jf-trend"></div>
				</div>
				${d.breakdowns.map((b, i) => this.breakdown_html(b, i)).join("")}
				${d.ranks.map((r) => this.rank_html(r)).join("")}
				${d.tables.map((t) => this.table_html(t)).join("")}
			</div>`);

		// charts need a laid-out container with a width
		requestAnimationFrame(() => {
			this.draw_trend("bar");
			d.breakdowns.forEach((b, i) => this.draw_breakdown(b, $pane.find(`[data-bd="${i}"]`)[0]));
			$pane.find(".jf-bar-fill").each((_, el) => (el.style.width = el.dataset.w));
		});
		this.count_up($pane);
	}

	kpi_html(k) {
		return `<div class="jf-kpi ${k.go ? "jf-click" : ""}" ${this.go_attr(k.go)}>
			<div class="jf-kpi-label">${k.label}</div>
			<div class="jf-kpi-value" data-v="${k.value}" data-fmt="${k.fmt}">${this.fmt(0, k.fmt)}</div>
			${k.hint ? `<div class="jf-kpi-hint">${k.hint}</div>` : ""}
		</div>`;
	}

	count_up($pane) {
		const els = $pane.find(".jf-kpi-value").toArray();
		const t0 = performance.now();
		const step = (t) => {
			const p = Math.min((t - t0) / 700, 1);
			const ease = 1 - Math.pow(1 - p, 3);
			els.forEach((el) => (el.textContent = this.fmt(el.dataset.v * ease, el.dataset.fmt)));
			if (p < 1) requestAnimationFrame(step);
		};
		requestAnimationFrame(step);
		// animation frames pause in background tabs; make sure the exact value always lands
		setTimeout(() => els.forEach((el) => (el.textContent = this.fmt(+el.dataset.v, el.dataset.fmt))), 900);
	}

	draw_trend(type) {
		const t = this.data.trend;
		const el = this.$root.find(".jf-trend")[0];
		if (!el) return;
		this.trend_chart?.destroy?.();
		if (!t.datasets.some((s) => s.values.some((v) => v))) {
			el.innerHTML = `<div class="jf-empty">${__("No data for this period")}</div>`;
			return;
		}
		el.innerHTML = "";
		this.trend_chart = new frappe.Chart(el, {
			type: type === "area" ? "line" : type,
			data: { labels: t.labels, datasets: t.datasets },
			height: 280,
			colors: JF_TONES,
			lineOptions: { regionFill: type === "area" ? 1 : 0, dotSize: 5, spline: 1 },
			barOptions: { spaceRatio: 0.45 },
			axisOptions: { xIsSeries: 1, shortenYAxisNumbers: 1 },
			tooltipOptions: { formatTooltipY: (v) => this.fmt(v, t.fmt) },
		});
		// isNavigable crashes this frappe-charts build when a month is 0 (zero bars are not drawn),
		// so drill down from the clicked bar/dot, which carries its month index
		el.onclick = (e) => {
			const point = e.target.closest(".dataset-units [data-point-index]");
			if (!point) return;
			const start = moment(t.labels[+point.dataset.pointIndex], "MMM YYYY");
			this.go({
				doctype: t.doctype,
				filters: { ...t.filters, [t.date_field]: ["between", [
					start.format("YYYY-MM-DD"), start.clone().endOf("month").format("YYYY-MM-DD")]] },
			});
		};
	}

	breakdown_html(b, i) {
		const total = b.rows.reduce((s, r) => s + r.value, 0);
		const legend = b.rows.map((r, j) => `
			<div class="jf-legend-row ${r.go ? "jf-click" : ""}" ${this.go_attr(r.go)}>
				<span class="jf-dot" style="background:${JF_TONES[j % JF_TONES.length]}"></span>
				<span class="jf-legend-label">${frappe.utils.escape_html(r.label)}</span>
				<span class="jf-legend-val">${this.fmt(r.value, b.fmt)}</span>
				<span class="jf-legend-pct">${total ? Math.round((r.value * 100) / total) : 0}%</span>
			</div>`).join("");
		return `<div class="jf-card">
			<div class="jf-card-head"><span class="jf-card-title">${b.title}</span><span class="jf-badge">${this.fmt(total, b.fmt)}</span></div>
			${b.rows.length ? `<div class="jf-bd"><div data-bd="${i}"></div><div class="jf-legend">${legend}</div></div>`
				: `<div class="jf-empty">${__("No data for this period")}</div>`}
		</div>`;
	}

	draw_breakdown(b, el) {
		if (!el) return;
		this.charts.push(new frappe.Chart(el, {
			type: "donut",
			data: { labels: b.rows.map((r) => r.label), datasets: [{ values: b.rows.map((r) => r.value) }] },
			height: 220,
			colors: JF_TONES,
			maxSlices: 8,
			showLegend: 0, // own legend beside it; the built-in one shrinks the ring
			center: { value: frappe.utils.shorten_number(b.rows.reduce((t, r) => t + r.value, 0), frappe.sys_defaults.country) },
		}));
	}

	rank_html(r) {
		const max = Math.max(...r.rows.map((x) => x.value), 0);
		const rows = r.rows.map((x, i) => `
			<div class="jf-bar ${x.go ? "jf-click" : ""}" ${this.go_attr(x.go)}>
				<span class="jf-bar-rank">${i + 1}</span>
				<div class="jf-bar-body">
					<div class="jf-bar-top"><span>${frappe.utils.escape_html(x.label)}</span><b>${this.fmt(x.value, r.fmt)}</b></div>
					<div class="jf-bar-track"><div class="jf-bar-fill" data-w="${max ? (x.value * 100) / max : 0}%"></div></div>
				</div>
			</div>`).join("");
		return `<div class="jf-card">
			<div class="jf-card-head"><span class="jf-card-title">${r.title}</span></div>
			${rows || `<div class="jf-empty">${__("No data for this period")}</div>`}
		</div>`;
	}

	table_html(t) {
		const label = (f) => frappe.unscrub(f.replace(/^base_/, "").replace(/^jf_/, ""));
		const cell = (f, v) => {
			if (["status", "workflow_state", "payment_type"].includes(f)) return v ? `<span class="jf-pill ${this.pill(v)}">${__(v)}</span>` : "";
			if (f.includes("date")) return v ? frappe.datetime.str_to_user(v) : "";
			if (/amount|total|value/.test(f)) return this.fmt(v, "currency");
			if (f === "percent_complete") return `<div class="jf-mini"><div style="width:${Math.min(v || 0, 100)}%"></div></div> ${format_number(v || 0, null, 0)}%`;
			if (f === "qty") return format_number(v, null, 2);
			return frappe.utils.escape_html(v ?? "");
		};
		const body = t.rows.map((r) => `
			<tr class="jf-click" ${this.go_attr({ doctype: t.doctype, name: r.name }, false)}>
				<td><b>${r.name}</b></td>${t.fields.map((f) => `<td>${cell(f, r[f])}</td>`).join("")}
			</tr>`).join("");
		return `<div class="jf-card jf-wide">
			<div class="jf-card-head">
				<span class="jf-card-title">${t.title}</span>
				<a class="jf-more" href="#" ${this.go_attr(t.go_all, false)}>${__("View all")} →</a>
			</div>
			${t.rows.length ? `<div class="jf-table-wrap"><table class="jf-table">
				<thead><tr><th>${__("ID")}</th>${t.fields.map((f) => `<th>${__(label(f))}</th>`).join("")}</tr></thead>
				<tbody>${body}</tbody></table></div>` : `<div class="jf-empty">${__("Nothing here right now")}</div>`}
		</div>`;
	}

	pill(status = "") {
		const s = status.toLowerCase();
		if (/(cancel|overdue|lost|stopped|reject)/.test(s)) return "alert";
		if (/(complet|paid|deliver|received|convert|transferred|ordered|approved|accepted|issued|closed|receive)/.test(s)) return "done";
		return "open";
	}

	// ---------------- Shortcuts tab ----------------

	render_shortcuts() {
		this.shortcuts_done = true;
		const m = this.m;
		const card = (dt) => `
			<div class="jf-sc">
				<a class="jf-sc-main" href="#" ${this.go_attr({ doctype: dt }, false)}>
					<span class="jf-sc-name">${__(dt)}</span>
					<span class="jf-sc-count" data-count="${dt}">…</span>
				</a>
				<div class="jf-sc-actions">
					<button class="jf-btn" ${this.go_attr({ doctype: dt, new: 1 }, false)}>+ ${__("New")}</button>
					<button class="jf-btn-ghost" ${this.go_attr({ doctype: dt }, false)}>${__("List")}</button>
				</div>
			</div>`;
		const link = (label, target) => `<a class="jf-sc jf-sc-report" href="#" ${this.go_attr(target, false)}>▤ <span>${__(label)}</span></a>`;

		this.$root.find('[data-pane="shortcuts"]').html(`
			<input class="jf-search" placeholder="${__("Search shortcuts…")}">
			<div class="jf-sc-section">${__("Documents")}</div>
			<div class="jf-sc-grid">${m.doctypes.map(card).join("")}</div>
			<div class="jf-sc-section">${__("Reports")}</div>
			<div class="jf-sc-grid jf-sc-grid-sm">
				${m.reports.map((r) => link(r, { report: r })).join("")}
				${(m.pages || []).map(([l, p]) => link(l, { page: p })).join("")}
			</div>`);

		// live counts; skip doctypes the user can't read so no permission popups appear
		m.doctypes.forEach((dt) => {
			const $c = this.$root.find(`[data-count="${dt}"]`);
			if (!frappe.model.can_read(dt)) return $c.text("–");
			frappe.xcall("frappe.client.get_count", { doctype: dt })
				.then((n) => $c.text(format_number(n, null, 0)))
				.catch(() => $c.text("–"));
		});
	}
};
