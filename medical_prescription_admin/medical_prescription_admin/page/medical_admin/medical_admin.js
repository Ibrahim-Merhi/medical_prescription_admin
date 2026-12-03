frappe.pages["medical-admin"].on_page_load = (wrapper) => {
    const page = frappe.ui.make_app_page({ parent: wrapper, title: "Medical Admin", single_column: true });
    const main = page.main.get(0);
    main.classList.add("mpa-desk");

    function element(tag, label, parent, className) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (label) node.textContent = label;
        parent.append(node);
        return node;
    }

    const toolbar = element("div", "", main, "mpa-toolbar");
    const context = element("p", "", toolbar, "mpa-context");
    const refresh = element("button", "Refresh", toolbar, "btn btn-default btn-sm");
    refresh.type = "button";
    const content = element("div", "", main);
    const status = element("p", "", main, "mpa-status");
    status.setAttribute("role", "status");

    function link(parent, text, route) {
        const anchor = element("a", text, parent);
        anchor.href = route;
    }

    function records(title, rows, timestamp, route, parent) {
        const panel = element("section", "", parent, "mpa-panel");
        element("h2", title, panel);
        if (!rows?.length) {
            element("p", rows === null ? "Unavailable on this site." : "No records found.", panel);
            return;
        }

        const table = element("table", "", panel);
        const header = element("tr", "", element("thead", "", table));
        element("th", "Record", header);
        if (route === "transaction-deletion-record") element("th", "Status", header);
        element("th", timestamp === "creation" ? "Logged" : "Updated", header);
        const body = element("tbody", "", table);
        rows.forEach((row) => {
            const tr = element("tr", "", body);
            link(element("td", "", tr), row.name, "/desk/" + route + "/" + encodeURIComponent(row.name));
            if (route === "transaction-deletion-record") element("td", row.status || "—", tr);
            element("td", row[timestamp], tr);
        });
    }

    async function load() {
        refresh.disabled = true;
        status.textContent = "Refreshing site checks…";
        try {
            const data = await frappe.xcall("medical_prescription_admin.overview.load_overview", {}, "GET");
            context.textContent = data.site + " · " + data.checked_at + " (" + data.timezone + ")";
            content.replaceChildren();
            const health = element("section", "", content);
            element("h2", "Site health", health);
            const grid = element("dl", "", health, "mpa-health");
            const checks = [
                { name: "Site database", state: data.database ? "Responded" : "Unexpected response", ok: data.database },
                ...data.components.map((app) => ({
                    name: app.name, state: app.installed ? "Installed" : "Unavailable", ok: app.installed,
                })),
            ];
            checks.forEach((check) => {
                const card = element("div", "", grid, "mpa-panel");
                element("dt", check.name, card);
                element("dd", check.state, card, check.ok ? "mpa-ok" : "mpa-attention");
            });
            const operations = element("div", "", content, "mpa-operations");
            records("Recent errors", data.errors, "creation", "error-log", operations);
            records("Transaction deletion", data.deletion_records, "modified", "transaction-deletion-record", operations);

            const integration = element("section", "", content, "mpa-panel");
            element("h2", "HIS integration", integration);
            link(integration, "Manage API credentials", "/desk/his-integration-credentials");
            element("p", "OmniSync and NAS telemetry require the hospital integration rollout.", integration);
            status.textContent = "";
        } catch {
            status.textContent = "Site checks could not be refreshed. Try again.";
        } finally {
            refresh.disabled = false;
        }
    }

    refresh.addEventListener("click", load);
    load();
};
