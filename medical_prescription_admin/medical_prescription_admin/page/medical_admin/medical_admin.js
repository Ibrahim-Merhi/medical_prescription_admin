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
        if (route === "transaction-deletion-record") {
            element("p", "ERPNext records for bulk transaction deletion jobs. Use this list to check job status when investigating blocked writes.", panel);
        }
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
        const exportButton = element("button", "Export this page", paging, "btn btn-default btn-sm");
        let reportRows = [];
        exportButton.disabled = true;
        exportButton.addEventListener("click", () => {
            function csvCell(value) {
                let text = String(value ?? "");
                if (/^\s*[=+@-]|^[\t\r\n]/.test(text)) text = "'" + text;
                return '"' + text.replaceAll('"', '""') + '"';
            }
            const rows = [["Record", "Timestamp", "Category or status"],
                ...reportRows.map((row) => [row.name, row.time, row.state])];
            const csv = rows.map((row) => row.map(csvCell).join(",")).join("\r\n");
            const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
            const download = document.createElement("a");
            download.href = url;
            download.download = "medical-admin-events.csv";
            download.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
        });
        let offset = 0;
        let pageSize = 10;
        let activeFilters;
        const routes = {
            errors: "error-log", integration: "integration-request", deletion: "transaction-deletion-record",
        };

        async function fetchEvents(target) {
            search.disabled = previous.disabled = next.disabled = exportButton.disabled = true;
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
                reportRows = data.rows;
                exportButton.disabled = false;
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

    function paginate(parent, renderPage) {
        const pageSize = 10;
        let rows = [];
        let pageIndex = 0;
        const paging = element("div", "", parent, "mpa-report-paging");
        const previous = element("button", "Previous", paging, "btn btn-default btn-sm");
        const summary = element("span", "", paging);
        const next = element("button", "Next", paging, "btn btn-default btn-sm");
        previous.type = next.type = "button";
        summary.setAttribute("role", "status");

        function update() {
            const start = pageIndex * pageSize;
            const visible = rows.slice(start, start + pageSize);
            paging.hidden = rows.length <= pageSize;
            previous.disabled = pageIndex === 0;
            next.disabled = start + pageSize >= rows.length;
            summary.textContent = visible.length ? (start + 1) + "–" + (start + visible.length) + " of " + rows.length : "";
            renderPage(visible);
        }

        previous.addEventListener("click", () => {
            if (pageIndex > 0) {
                pageIndex -= 1;
                update();
            }
        });
        next.addEventListener("click", () => {
            if ((pageIndex + 1) * pageSize < rows.length) {
                pageIndex += 1;
                update();
            }
        });

        return (filteredRows) => {
            rows = filteredRows;
            pageIndex = 0;
            update();
        };
    }

    function serverRuns(parent, report) {
        const panel = element("section", "", parent, "mpa-panel mpa-log-panel mpa-server-runs");
        element("h2", "OmniSync server and cron activity", panel);
        if (!report.available) {
            element("p", report.reason, panel);
            return;
        }
        element("p", "Snapshot " + report.collected_at + (report.stale ? " · Stale" : ""), panel);
        if (report.missing.length) element("p", "Unavailable logs: " + report.missing.join(", "), panel);
        if (!report.events.length) {
            element("p", "No recognized events in the recent logs.", panel);
            return;
        }

        const controls = element("div", "", panel, "mpa-run-controls");
        const label = element("label", "Log source", controls);
        const source = element("select", "", label, "form-control");
        element("option", "All sources", source).value = "";
        const sources = [...new Set(report.events.map((event) => event.source))];
        for (const name of sources) element("option", name, source).value = name;
        const read = element("button", "Read log", controls, "btn btn-default btn-sm");
        read.type = "button";
        const reader = element("pre", "", panel, "mpa-log-reader");
        reader.hidden = true;
        reader.tabIndex = 0;
        reader.setAttribute("aria-label", "OmniSync log entries");
        const tablePanel = element("div", "", panel);

        function entryText(event) {
            const parts = [event.time, "[" + event.source + "]"];
            if (event.engine) parts.push(event.engine);
            parts.push(event.result);
            if (event.exit_code !== null) parts.push("exit " + event.exit_code);
            if (event.duration !== null) parts.push("duration " + event.duration + "s");
            for (const [label, value] of [
                ["checks", event.checks], ["sent", event.sent],
                ["errors", event.errors], ["retry", event.retry],
            ]) {
                if (value !== null) parts.push(label + " " + value);
            }
            return parts.join(" · ");
        }

        function showMode() {
            const logMode = !reader.hidden;
            tablePanel.hidden = logMode;
            read.textContent = logMode ? "Show run table" : "Read log";
            read.setAttribute("aria-pressed", String(logMode));
        }

        read.addEventListener("click", () => {
            reader.hidden = !reader.hidden;
            showMode();
            if (!reader.hidden) reader.focus();
        });

        const table = element("table", "", tablePanel);
        const header = element("tr", "", element("thead", "", table));
        for (const label of ["Server time", "Log", "Engine", "Result", "Exit", "Duration", "Checks / sent / errors / retry"]) {
            element("th", label, header);
        }
        const body = element("tbody", "", table);
        const updatePage = paginate(panel, (visible) => {
            reader.textContent = visible.map(entryText).join("\n");
            body.replaceChildren();
            for (const event of visible) {
                const row = element("tr", "", body);
                const counts = [event.checks, event.sent, event.errors, event.retry];
                for (const value of [
                    event.time, event.source, event.engine, event.result, event.exit_code,
                    event.duration === null ? null : event.duration + " s",
                    counts.every((value) => value === null) ? null : counts.map((value) => value ?? "—").join(" / "),
                ]) element("td", String(value ?? "—"), row);
            }
        });
        function updateSource() {
            updatePage(report.events.filter((event) => !source.value || event.source === source.value));
        }
        source.addEventListener("change", updateSource);
        showMode();
        updateSource();
    }

    function fileLookup(parent) {
        const panel = element("details", "", parent, "mpa-panel mpa-log-panel mpa-file-lookup");
        const summary = element("summary", "", panel);
        element("h2", "Find a HIS file", summary);
        const form = element("form", "", panel, "mpa-run-controls");
        const label = element("label", "Exact TXT filename or medical file number", form);
        const query = element("input", "", label, "form-control");
        query.required = true;
        query.maxLength = 72;
        const submit = element("button", "Search files", form, "btn btn-primary btn-sm");
        submit.type = "submit";
        const results = element("div", "", panel);
        const status = element("p", "", panel);
        status.setAttribute("role", "status");

        function details(title, rows, empty) {
            const group = element("details", "", results, "mpa-file-result");
            group.open = rows.length > 0;
            element("summary", title + " (" + rows.length + ")", group);
            if (!rows.length) {
                element("p", empty, group);
                return;
            }
            const list = element("ul", "", group);
            for (const [label, route] of rows) {
                const item = element("li", "", list);
                if (route) link(item, label, route);
                else item.textContent = label;
            }
        }

        let requestId = 0;
        query.addEventListener("input", () => {
            requestId += 1;
            submit.disabled = false;
            results.replaceChildren();
            status.textContent = "";
        });

        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            const currentRequest = ++requestId;
            submit.disabled = true;
            results.replaceChildren();
            status.textContent = "Searching…";
            try {
                const result = await frappe.xcall("medical_prescription_admin.his_search.search", { query: query.value });
                if (currentRequest !== requestId) return;
                status.textContent = "";
                element("p", "Medical file " + result.medical_file +
                    (result.case_number ? " · Case " + result.case_number : ""), results);
                details("Indexed file locations", result.files.map((file) => [
                    file.name + " · " + file.location + " · " + file.size + " bytes · " +
                    new Date(file.modified * 1000).toLocaleString(),
                ]), result.available ? "No files matched in the index." : "The server file index is unavailable.");
                if (result.available) {
                    const unscanned = result.folders.filter((folder) => folder.status !== "Scanned");
                    const coverage = element("details", "", results, "mpa-file-result");
                    const title = unscanned.length ? "Index coverage · " + unscanned.length + " folders incomplete" : "Index coverage";
                    element("summary", title, coverage);
                    if (unscanned.length) element("p", unscanned.map(
                        (folder) => folder.label + " (" + folder.status + ")").join(", "), coverage);
                    element("p", "File index captured " + result.collected_at, coverage);
                    if (result.limited) element("p", "Showing up to 50 matches. Use an exact filename to narrow the results.", results);
                }
                details("Patient records", result.patients.map((row) => [
                    row.patient_name || row.name, "/desk/patient/" + encodeURIComponent(row.name),
                ]), "No matching patient records returned.");
                details("Inpatient records", result.admissions.map((row) => [
                    row.name + " · " + row.custom_case_number + " · " + (row.status || "Status unavailable"),
                    "/desk/inpatient-record/" + encodeURIComponent(row.name),
                ]), "No matching inpatient records returned.");
                details("Recent processing attempts", result.attempts.map((row) => [
                    row.filename + " · " + row.result,
                ]), "No matching attempts in the recent import snapshot.");
            } catch {
                if (currentRequest === requestId) status.textContent = "File lookup failed. Check the filename or medical file number.";
            } finally {
                if (currentRequest === requestId) submit.disabled = false;
            }
        });

        return (filename) => {
            panel.open = true;
            query.value = filename;
            panel.scrollIntoView({ block: "nearest" });
            form.requestSubmit();
        };
    }

    function importReport(parent, report, openFile) {
        const panel = element("section", "", parent, "mpa-panel mpa-log-panel");
        element("h2", "HIS file processing report", panel);
        if (!report.available) {
            element("p", report.reason, panel);
            return;
        }
        element("p", "Latest entries in each OmniSync import log. The outcome describes ERPNext processing. Check the NAS separately for archival.", panel);
        if (report.stale) element("p", "Snapshot is stale. Recent imports may be missing.", panel);
        const controls = element("div", "", panel, "mpa-run-controls");
        const label = element("label", "File type", controls);
        const source = element("select", "", label, "form-control");
        element("option", "Admission files (A)", source).value = "upload_log.csv";
        element("option", "Patient edit files (E)", source).value = "upload_edit_log.csv";
        const results = element("div", "", panel);
        const updatePage = paginate(panel, (rows) => {
            results.replaceChildren();
            if (!Array.isArray(report.imports?.[source.value])) {
                element("p", "Import log unavailable. Check that the updated collector has refreshed the snapshot.", results);
                return;
            }
            if (!rows.length) {
                element("p", "No HIS files found in the recent log entries.", results);
                return;
            }
            const table = element("table", "", results);
            const heading = element("tr", "", element("thead", "", table));
            for (const column of ["HIS file", "ERPNext outcome", "Processed at", "File last modified"]) element("th", column, heading);
            const body = element("tbody", "", table);
            for (const row of rows) {
                const tr = element("tr", "", body);
                const file = element("button", row.filename, element("td", "", tr), "btn btn-link btn-sm");
                file.type = "button";
                file.addEventListener("click", () => openFile(row.filename));
                element("td", row.result, tr);
                element("td", row.processed_at ? new Date(row.processed_at).toLocaleString() : "Not recorded", tr);
                element("td", row.file_modified == null ? "Unavailable" : new Date(row.file_modified * 1000).toLocaleString(), tr);
            }
        });
        function selectSource() {
            updatePage(report.imports?.[source.value] || []);
        }
        source.addEventListener("change", selectSource);
        selectSource();
    }

    function reconciliation(parent, openFile) {
        const panel = element("details", "", parent, "mpa-panel mpa-log-panel mpa-file-lookup mpa-reconcile");
        element("h2", "NAS reconciliation", element("summary", "", panel));
        element("p", "Compare an indexed folder with current ERPNext patient and admission identifiers.", panel);
        const form = element("form", "", panel, "mpa-run-controls");
        const label = element("label", "Indexed folder", form);
        const folder = element("select", "", label, "form-control");
        for (const value of [
            "Done", "Edit done", "Quarantine", "Active admission", "Active patient edit",
            "Deleted folder", "Skipped folder", "Local deleted folder", "Local skipped folder",
        ]) element("option", value, folder).value = value;
        const scan = element("button", "Compare records", form, "btn btn-primary btn-sm");
        scan.type = "submit";
        const status = element("p", "", panel, "mpa-status");
        status.setAttribute("role", "status");
        const results = element("div", "", panel);
        const paging = element("div", "", panel, "mpa-log-paging");
        const previous = element("button", "Previous", paging, "btn btn-default btn-sm");
        const next = element("button", "Next", paging, "btn btn-default btn-sm");
        previous.type = next.type = "button";
        previous.disabled = next.disabled = true;
        let offset = 0;
        let selected = folder.value;

        async function compare(target) {
            scan.disabled = folder.disabled = previous.disabled = next.disabled = true;
            results.replaceChildren();
            status.textContent = "Comparing records…";
            try {
                const report = await frappe.xcall("medical_prescription_admin.reconciliation.reconcile_page",
                    { folder: selected, offset: target }, "GET");
                offset = target;
                if (!report.available) {
                    status.textContent = report.reason;
                    return;
                }
                const coverage = report.folder_status + " · Index captured " + report.collected_at;
                if (!report.rows.length) {
                    status.textContent = "No indexed files returned. " + coverage;
                    return;
                }
                const table = element("table", "", results);
                const heading = element("tr", "", element("thead", "", table));
                for (const column of ["HIS file", "Indexed folder", "ERPNext comparison"]) element("th", column, heading);
                const body = element("tbody", "", table);
                for (const row of report.rows) {
                    const tr = element("tr", "", body);
                    const file = element("button", row.name, element("td", "", tr), "btn btn-link btn-sm");
                    file.type = "button";
                    file.addEventListener("click", () => openFile(row.name));
                    element("td", row.location, tr);
                    element("td", row.reconciliation, tr);
                }
                status.textContent = "Showing " + (offset + 1) + "–" + (offset + report.rows.length) + " · " + coverage;
                next.disabled = !report.has_more;
            } catch {
                status.textContent = "The reconciliation report could not be loaded.";
            } finally {
                scan.disabled = folder.disabled = false;
                previous.disabled = offset === 0;
            }
        }

        form.addEventListener("submit", (event) => {
            event.preventDefault();
            selected = folder.value;
            compare(0);
        });
        previous.addEventListener("click", () => compare(Math.max(0, offset - 10)));
        next.addEventListener("click", () => compare(offset + 10));
        folder.addEventListener("change", () => {
            previous.disabled = next.disabled = true;
            results.replaceChildren();
            status.textContent = "";
        });
    }

    function securityCenter(parent, checks) {
        const panel = element("section", "", parent, "mpa-panel mpa-log-panel mpa-security");
        element("h2", "Security Center", panel);
        const table = element("table", "", panel);
        const heading = element("tr", "", element("thead", "", table));
        for (const column of ["Check", "Status", "Finding"]) element("th", column, heading);
        const body = element("tbody", "", table);
        for (const check of checks) {
            const row = element("tr", "", body);
            element("td", check.check, row);
            element("td", check.status, row);
            element("td", check.detail, row);
        }
    }

    function intakeAudit(parent, rows) {
        const panel = element("details", "", parent, "mpa-panel mpa-log-panel mpa-file-lookup");
        element("h2", "Manual intake audit", element("summary", "", panel));
        if (!rows?.length) {
            element("p", rows === null ? "The audit schema is unavailable." : "No manual handoff attempts recorded.", panel);
            return;
        }
        const table = element("table", "", panel);
        const heading = element("tr", "", element("thead", "", table));
        for (const column of ["HIS file", "Handoff state", "Requested at"]) element("th", column, heading);
        const body = element("tbody", "", table);
        for (const event of rows) {
            const row = element("tr", "", body);
            link(element("td", "", row), event.filename, "/desk/his-intake-audit/" + encodeURIComponent(event.name));
            element("td", event.state, row);
            element("td", event.creation, row);
        }
    }

    function dashboardSummary(parent, data) {
        const area = element("div", "", parent, "mpa-overview-grid");
        const health = element("section", "", area, "mpa-panel mpa-overview-card");
        element("h2", "Web host health", health);
        for (const [label, value, percent] of [
            ["Memory used", data.host_health.memory_percent, true],
            ["Site disk used", data.host_health.disk_percent, true],
            ["1-minute system load", data.host_health.load_1m, false],
        ]) {
            const row = element("div", "", health, "mpa-metric-row");
            element("span", label, row);
            element("strong", value == null ? "Unavailable" : value + (percent ? "%" : ""), row);
            if (percent && value != null) {
                const bar = element("progress", "", row);
                bar.max = 100;
                bar.value = value;
                bar.setAttribute("aria-label", label);
            }
        }

        const recent = element("section", "", area, "mpa-panel mpa-overview-card");
        element("h2", "Recent OmniSync events", recent);
        const events = data.omnisync.events?.slice(0, 4) || [];
        if (events.length) {
            for (const event of events) {
                const row = element("div", "", recent, "mpa-recent-row");
                element("strong", event.result, row);
                element("span", event.time, row);
            }
        } else element("p", data.omnisync.reason || "No recognized events in the snapshot.", recent);

        const shortcuts = element("section", "", area, "mpa-panel mpa-overview-card");
        element("h2", "Quick actions", shortcuts);
        const grid = element("div", "", shortcuts, "mpa-shortcuts");
        for (const [label, selector] of [
            ["Validate HIS TXT", ".mpa-upload"], ["Find a file", ".mpa-file-lookup"],
            ["Reconcile NAS", ".mpa-reconcile"], ["Server logs", ".mpa-server-runs"],
            ["Recovery", ".mpa-recovery"], ["Security checks", ".mpa-security"],
        ]) {
            const button = element("button", label, grid, "btn btn-default");
            button.type = "button";
            button.addEventListener("click", () => {
                const target = parent.querySelector(selector);
                if (target?.tagName === "DETAILS") target.open = true;
                target?.scrollIntoView({ block: "start" });
            });
        }
    }

    function serverHistory(parent) {
        const panel = element("details", "", parent, "mpa-panel mpa-log-panel mpa-file-lookup mpa-history");
        element("h2", "Retained server log history", element("summary", "", panel));
        const controls = element("div", "", panel, "mpa-run-controls");
        const label = element("label", "Log source", controls);
        const source = element("select", "", label, "form-control");
        element("option", "All sources", source).value = "";
        for (const name of ["cron.log", "run.log", "runs.log", "last_run.txt"]) {
            element("option", name, source).value = name;
        }
        const status = element("p", "", panel, "mpa-status");
        status.setAttribute("role", "status");
        const content = element("div", "", panel);
        const paging = element("div", "", panel, "mpa-log-paging");
        const previous = element("button", "Previous", paging, "btn btn-default btn-sm");
        const next = element("button", "Next", paging, "btn btn-default btn-sm");
        previous.type = next.type = "button";
        previous.disabled = next.disabled = true;
        let offset = 0;
        async function loadHistory(target) {
            previous.disabled = next.disabled = source.disabled = true;
            status.textContent = "Loading history…";
            content.replaceChildren();
            try {
                const report = await frappe.xcall("medical_prescription_admin.server_history.events",
                    { source: source.value, offset: target }, "GET");
                offset = target;
                if (!report.available || !report.rows.length) {
                    status.textContent = report.reason || "No matching retained events.";
                    return;
                }
                const log = element("pre", "", content, "mpa-log-reader");
                log.tabIndex = 0;
                log.textContent = report.rows.map((row) => row.time + " · " + row.source + " · " + row.result).join("\n");
                status.textContent = "Showing " + (offset + 1) + "–" + (offset + report.rows.length);
                next.disabled = !report.has_more;
            } catch {
                status.textContent = "The retained history could not be loaded.";
            } finally {
                source.disabled = false;
                previous.disabled = offset === 0;
            }
        }
        panel.addEventListener("toggle", () => { if (panel.open) loadHistory(0); });
        source.addEventListener("change", () => loadHistory(0));
        previous.addEventListener("click", () => loadHistory(Math.max(0, offset - 10)));
        next.addEventListener("click", () => loadHistory(offset + 10));
    }

    async function monitorRecovery(audit, status) {
        for (let attempt = 0; attempt < 30; attempt += 1) {
            const result = await frappe.xcall("medical_prescription_admin.recovery.recovery_status",
                { audit_name: audit }, "GET");
            if (result.state === "Archived") {
                status.textContent = "Archive copy created. No HIS import was sent.";
                return;
            }
            if (result.state === "Queued") {
                status.textContent = "Queued for OmniSync. Check the processing report for the ERPNext outcome.";
                return;
            }
            status.textContent = "Recovery " + audit + " · " + result.state;
            if (!["Waiting for worker", "Checking evidence"].includes(result.state)) return;
            await new Promise((resolve) => setTimeout(resolve, 2000));
        }
        status.textContent = "Recovery " + audit + " is still pending. Check Manual intake audit.";
    }

    function archiveRecovery(parent, enabled, intake) {
        const panel = element("details", "", parent, "mpa-panel mpa-log-panel mpa-file-lookup mpa-recovery");
        element("h2", "Archive-only recovery", element("summary", "", panel));
        if (!enabled) {
            element("p", intake.ready ? "Archive recovery is disabled in this site's settings." : intake.reason, panel);
            return;
        }
        element("p", "Recover an archive copy for a patient edit whose exact checksum is already marked successful.", panel);
        const form = element("form", "", panel, "mpa-run-controls");
        const label = element("label", "Exact patient-edit TXT filename", form);
        const filename = element("input", "", label, "form-control");
        filename.required = true;
        const preview = element("button", "Verify archive recovery", form, "btn btn-default");
        preview.type = "submit";
        const apply = element("button", "Archive verified copy", form, "btn btn-primary");
        apply.type = "button";
        apply.disabled = true;
        const status = element("p", "", panel, "mpa-status");
        status.setAttribute("role", "status");
        let verified;
        filename.addEventListener("input", () => {
            verified = null;
            apply.disabled = true;
            status.textContent = "";
        });
        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            verified = null;
            preview.disabled = filename.disabled = apply.disabled = true;
            status.textContent = "Checking ERPNext and OmniSync evidence…";
            try {
                const name = filename.value.trim();
                const data = await frappe.xcall("medical_prescription_admin.recovery.preview_archive", { filename: name });
                verified = { filename: name, expected_sha256: data.sha256 };
                apply.disabled = false;
                status.textContent = "The incoming file matches the recorded successful revision. The source copy will be retained.";
            } catch {
                status.textContent = "The host could not verify this archive recovery. Review the error details.";
            } finally {
                preview.disabled = filename.disabled = false;
            }
        });
        apply.addEventListener("click", () => {
            if (!verified) return;
            frappe.confirm("Create the missing archive copy for this verified revision?", async () => {
                if (!verified || apply.disabled) return;
                preview.disabled = filename.disabled = apply.disabled = true;
                try {
                    const job = await frappe.xcall("medical_prescription_admin.recovery.retry_archive", verified);
                    await monitorRecovery(job.audit, status);
                } catch {
                    status.textContent = "The archive copy was not confirmed. Check the NAS before retrying.";
                } finally {
                    verified = null;
                    preview.disabled = filename.disabled = false;
                }
            });
        });
    }

    function quarantineRecovery(parent, enabled, intake) {
        const panel = element("details", "", parent, "mpa-panel mpa-log-panel mpa-file-lookup");
        element("h2", "Quarantine recovery and edit resync", element("summary", "", panel));
        if (!enabled) {
            element("p", intake.ready ? "Quarantine recovery is disabled in this site's settings." : intake.reason, panel);
            return;
        }
        const form = element("form", "", panel, "mpa-run-controls");
        const label = element("label", "Exact quarantined TXT filename", form);
        const filename = element("input", "", label, "form-control");
        filename.required = true;
        const preview = element("button", "Review retry", form, "btn btn-default");
        preview.type = "submit";
        const apply = element("button", "Queue verified retry", form, "btn btn-primary");
        apply.type = "button";
        apply.disabled = true;
        const status = element("p", "", panel, "mpa-status");
        status.setAttribute("role", "status");
        let verified;
        filename.addEventListener("input", () => {
            verified = null;
            apply.disabled = true;
            status.textContent = "";
        });
        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            verified = null;
            preview.disabled = filename.disabled = apply.disabled = true;
            status.textContent = "Checking the quarantined revision and ERPNext records…";
            try {
                const name = filename.value.trim();
                const data = await frappe.xcall("medical_prescription_admin.recovery.preview_quarantine", { filename: name });
                verified = data.reconciliation_only
                    ? { filename: name }
                    : { filename: name, expected_sha256: data.sha256 };
                apply.textContent = data.reconciliation_only ? "Record reconciliation" : "Queue verified retry";
                apply.disabled = false;
                status.textContent = data.reconciliation_only
                    ? "ERPNext has a matching patient and admission. Record the match without reimporting."
                    : "Verified revision · " + data.reconciliation + ". A backup will be kept before queuing.";
            } catch {
                status.textContent = "This revision could not be verified for retry. Review the error details.";
            } finally {
                preview.disabled = filename.disabled = false;
            }
        });
        apply.addEventListener("click", () => {
            if (!verified) return;
            const reconciliationOnly = !verified.expected_sha256;
            const prompt = reconciliationOnly
                ? "Record the matching ERPNext patient and admission without reimporting?"
                : "Queue this verified quarantine file for the next OmniSync run?";
            frappe.confirm(prompt, async () => {
                if (!verified || apply.disabled) return;
                preview.disabled = filename.disabled = apply.disabled = true;
                try {
                    const action = reconciliationOnly ? "reconcile_quarantine" : "retry_quarantine";
                    const result = await frappe.xcall("medical_prescription_admin.recovery." + action, verified);
                    if (reconciliationOnly) status.textContent = "Match recorded in Manual intake audit. No HIS file was moved or imported.";
                    else await monitorRecovery(result.audit, status);
                } catch {
                    status.textContent = "The handoff was not confirmed. Check intake, quarantine, and the audit before retrying.";
                } finally {
                    verified = null;
                    preview.disabled = filename.disabled = false;
                }
            });
        });
    }

    function operationalAlerts(parent, data) {
        const notices = [];
        if (data.omnisync.available && data.omnisync.stale) notices.push("The OmniSync log snapshot is stale.");
        if (data.host_health.disk_percent >= 90) notices.push("Site disk usage is at least 90%.");
        if (data.host_health.memory_percent >= 90) notices.push("Web host memory usage is at least 90%.");
        for (const check of data.security_checks) {
            if (check.status === "Attention") notices.push(check.detail);
        }
        if (!notices.length) return;
        const panel = element("section", "", parent, "mpa-panel mpa-log-panel");
        element("h2", "Operational alerts", panel);
        const list = element("ul", "", panel);
        for (const notice of notices) element("li", notice, list);
    }

    function uploadPreview(parent) {
        const panel = element("section", "", parent, "mpa-panel mpa-log-panel mpa-upload");
        element("h2", "HIS TXT validation", panel);
        element("p", "Check admission and patient edit files against ERPNext before importing.", panel);
        const form = element("form", "", panel, "mpa-upload-form");
        const picker = element("label", "", form, "mpa-file-picker");
        const upload = element("input", "", picker, "mpa-file-input");
        upload.type = "file";
        upload.accept = ".txt,text/plain";
        upload.setAttribute("aria-label", "Choose HIS TXT file");
        const format = element("span", "TXT", picker, "mpa-file-format");
        format.setAttribute("aria-hidden", "true");
        const fileInfo = element("span", "", picker, "mpa-file-info");
        const filename = element("strong", "Choose a HIS file", fileInfo);
        const hint = element("span", "Admission (A_) or patient edit (E_) · Max 256 KB", fileInfo);
        const browse = element("span", "Browse", picker, "mpa-file-browse");
        browse.setAttribute("aria-hidden", "true");
        const submit = element("button", "Validate file", form, "btn btn-primary");
        submit.type = "submit";
        submit.disabled = true;
        const sync = element("button", "Sync to server and ERPNext", form, "btn btn-default");
        sync.type = "button";
        sync.disabled = true;
        let validated = null;
        const status = element("p", "", panel, "mpa-upload-status");
        status.setAttribute("role", "status");
        status.hidden = true;
        const output = element("dl", "", panel, "mpa-upload-results");
        output.hidden = true;

        function message(text, state) {
            status.textContent = text;
            status.dataset.state = state;
            status.hidden = !text;
        }

        function resetSync() {
            validated = null;
            sync.disabled = true;
        }

        sync.addEventListener("click", () => {
            if (!validated) return;
            frappe.confirm(
                "Queue this validated admission file for the next OmniSync run?",
                async () => {
                    if (!validated || sync.disabled) return;
                    sync.disabled = submit.disabled = upload.disabled = true;
                    message("Queuing file for OmniSync…", "working");
                    try {
                        await frappe.xcall("medical_prescription_admin.manual_sync.queue_admission", validated);
                        resetSync();
                        message("Queued on the server. Check HIS File Processing Report after OmniSync runs.", "success");
                    } catch {
                        resetSync();
                        message("The handoff was not confirmed. Check the intake folder and processing report before retrying.", "error");
                    } finally {
                        upload.disabled = false;
                        submit.disabled = !upload.files.length;
                    }
                }
            );
        });

        upload.addEventListener("change", () => {
            resetSync();
            const file = upload.files[0];
            filename.textContent = file ? file.name : "Choose a HIS file";
            hint.textContent = file
                ? (file.size / 1024).toLocaleString(undefined, { maximumFractionDigits: 1 }) + " KB"
                : "Admission (A_) or patient edit (E_) · Max 256 KB";
            browse.textContent = file ? "Change file" : "Browse";
            picker.classList.toggle("mpa-file-selected", Boolean(file));
            submit.disabled = !file;
            output.replaceChildren();
            output.hidden = true;
            message("", "");
        });

        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            resetSync();
            output.replaceChildren();
            output.hidden = true;
            const file = upload.files[0];
            if (!file || file.size > 256 * 1024) {
                message("Choose a TXT file of up to 256 KB.", "error");
                return;
            }
            submit.disabled = true;
            upload.disabled = true;
            message("Validating file…", "working");
            try {
                const bytes = new Uint8Array(await file.arrayBuffer());
                const chunks = [];
                for (let offset = 0; offset < bytes.length; offset += 8192) {
                    chunks.push(String.fromCharCode(...bytes.slice(offset, offset + 8192)));
                }
                const request = { filename: file.name, content: btoa(chunks.join("")) };
                const data = await frappe.xcall("medical_prescription_admin.his_preview.preview_txt", request);
                if (data.can_queue) {
                    validated = { ...request, expected_sha256: data.sha256 };
                    sync.disabled = false;
                }
                message(data.errors.length ? data.errors.join(" ") :
                    data.can_queue ? "File passed validation. Review the details before syncing." :
                    "File passed validation. Sync is unavailable for this file or site.",
                    data.errors.length ? "error" : "success");
                output.hidden = false;
                for (const [label, value] of [
                    ["File type", data.type], ["Medical file", data.medical_file],
                    ["Case number", data.case_number], ["Records", data.rows],
                    ["Blank rows ignored", data.blank_lines], ["ERPNext match", data.reconciliation || "Review required"],
                    ["Service and floor", data.services.map(([service, floor]) => service + " / " + floor).join(", ") || "—"],
                ]) {
                    const item = element("div", "", output, "mpa-upload-result");
                    element("dt", label, item);
                    element("dd", String(value), item);
                }
            } catch {
                message("The file could not be validated. Check the error details and try again.", "error");
            } finally {
                upload.disabled = false;
                submit.disabled = !upload.files.length;
            }
        });
    }

    async function load() {
        refresh.disabled = true;
        status.textContent = "Refreshing site checks…";
        try {
            const data = await frappe.xcall("medical_prescription_admin.overview.load_overview", {}, "GET");
            context.textContent = data.site + " · " + data.checked_at + " (" + data.timezone + ")";
            content.replaceChildren();
            operationalAlerts(content, data);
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
            dashboardSummary(content, data);
            const operations = element("div", "", content, "mpa-operations");
            records("Recent errors", data.errors, "creation", "error-log", operations);
            records("Transaction Deletion Records", data.deletion_records, "modified", "transaction-deletion-record", operations);

            serverRuns(content, data.omnisync);
            serverHistory(content);
            const openFile = fileLookup(content);
            importReport(content, data.omnisync, openFile);
            reconciliation(content, openFile);
            logExplorer(content);
            uploadPreview(content);
            archiveRecovery(content, data.archive_retry_enabled, data.intake_status);
            quarantineRecovery(content, data.quarantine_retry_enabled, data.intake_status);
            securityCenter(content, data.security_checks);
            intakeAudit(content, data.intake_audit);

            const integration = element("section", "", content, "mpa-panel");
            element("h2", "HIS integration", integration);
            link(integration, "Manage API credentials", "/desk/his-integration-credentials");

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
