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

    function logExplorer(parent) {
        const panel = element("section", "", parent, "mpa-panel mpa-log-panel");
        element("h2", "Log Explorer", panel);
        const form = element("form", "", panel, "mpa-log-filters");
        function field(label, type) {
            const wrapper = element("label", "", form);
            element("span", label, wrapper);
            const input = element(type === "select" ? "select" : "input", "", wrapper, "form-control");
            if (type !== "select") input.type = type;
            return input;
        }
        const source = field("Source", "select");
        for (const [value, label] of [
            ["errors", "ERPNext errors"], ["integration", "Integration requests"],
            ["deletion", "Transaction deletion"],
        ]) {
            element("option", label, source).value = value;
        }
        const start = field("From", "date");
        const end = field("Through", "date");
        const record = field("Exact record ID", "text");
        record.maxLength = 140;
        const search = element("button", "Search", form, "btn btn-primary btn-sm");
        search.type = "submit";
        const results = element("div", "", panel);
        const notice = element("p", "", panel, "mpa-status");
        notice.setAttribute("role", "status");
        const paging = element("div", "", panel, "mpa-log-paging");
        const previous = element("button", "Previous", paging, "btn btn-default btn-sm");
        const next = element("button", "Next", paging, "btn btn-default btn-sm");
        let offset = 0;
        let pageSize = 25;
        let activeFilters;
        const routes = {
            errors: "error-log", integration: "integration-request", deletion: "transaction-deletion-record",
        };

        async function fetchEvents(target) {
            search.disabled = previous.disabled = next.disabled = true;
            results.replaceChildren();
            notice.textContent = "Loading events…";
            try {
                const data = await frappe.xcall("medical_prescription_admin.operations.list_events",
                    { ...activeFilters, offset: target }, "GET");
                offset = target;
                if (!data.available || !data.rows.length) {
                    notice.textContent = data.available ? "No matching records." : "This source is unavailable.";
                    return;
                }
                pageSize = data.page_size;
                const table = element("table", "", results);
                const header = element("tr", "", element("thead", "", table));
                for (const label of ["Record", "Timestamp", "Category or status"]) element("th", label, header);
                const body = element("tbody", "", table);
                for (const row of data.rows) {
                    const tr = element("tr", "", body);
                    link(element("td", "", tr), row.name,
                        "/desk/" + routes[activeFilters.source] + "/" + encodeURIComponent(row.name));
                    element("td", row.time, tr);
                    element("td", row.state || "—", tr);
                }
                notice.textContent = "Showing " + (offset + 1) + "–" + (offset + data.rows.length);
                next.disabled = !data.has_more;
            } catch {
                notice.textContent = "Could not load events. Check the filters and try again.";
            } finally {
                search.disabled = false;
                previous.disabled = offset === 0;
            }
        }

        form.addEventListener("submit", (event) => {
            event.preventDefault();
            activeFilters = { source: source.value, start: start.value, end: end.value, record: record.value };
            fetchEvents(0);
        });
        previous.addEventListener("click", () => fetchEvents(Math.max(0, offset - pageSize)));
        next.addEventListener("click", () => fetchEvents(offset + pageSize));
        form.requestSubmit();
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
            const host = element("section", "", content);
            element("h2", "Web host", host);
            const hostGrid = element("dl", "", host, "mpa-health");
            for (const [label, value, suffix] of [
                ["Memory used", data.host_health.memory_percent, "%"],
                ["Site disk used", data.host_health.disk_percent, "%"],
                ["1-minute system load", data.host_health.load_1m, ""],
            ]) {
                const card = element("div", "", hostGrid, "mpa-panel");
                element("dt", label, card);
                element("dd", value === null ? "Unavailable" : String(value) + suffix, card);
            }
            const operations = element("div", "", content, "mpa-operations");
            records("Recent errors", data.errors, "creation", "error-log", operations);
            records("Transaction deletion", data.deletion_records, "modified", "transaction-deletion-record", operations);

            logExplorer(content);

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
