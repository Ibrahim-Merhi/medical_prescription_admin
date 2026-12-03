document.addEventListener("click", (event) => {
    if (frappe.session?.user !== "Administrator" || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;

    const link = event.target.closest("a[href]");
    if (!link || link.origin !== window.location.origin) return;
    if (!["/desk/medical-admin", "/medical-administration"].includes(link.pathname)) return;

    event.preventDefault();
    frappe.set_route("medical-admin");
}, true);
