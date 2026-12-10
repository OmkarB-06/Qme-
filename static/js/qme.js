/* Question Me - shared helpers (API client with CSRF, toasts, dialogs, navigation). */
(function () {
    "use strict";
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const Q = (window.Q = {});
    Q.esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    Q.$ = (s, r) => (r || document).querySelector(s);
    Q.$$ = (s, r) => Array.from((r || document).querySelectorAll(s));
    Q.debounce = (fn, ms = 300) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
    Q.initials = (name) => (String(name || "?").trim().split(/\s+/).map((p) => p[0]).slice(0, 2).join("") || "?").toUpperCase();
    Q.fmtDate = (iso, withTime) => {
        if (!iso)
            return "—";
        const d = new Date(iso.length === 10 ? iso + "T00:00:00" : iso);
        if (isNaN(d))
            return iso;
        return withTime ? d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : d.toLocaleDateString(undefined, { dateStyle: "medium" });
    };
    Q.pct = (n) => (n == null || n === "" ? "—" : (Math.round(n * 10) / 10) + "%");
    /* ---- API client: JSON in/out, CSRF header on every unsafe request ---- */
    Q.api = async function (url, opts = {}) {
        const method = (opts.method || "GET").toUpperCase();
        const headers = { Accept: "application/json" };
        let body;
        if (opts.form) {
            body = opts.form;
        }
        else if (opts.body !== undefined) {
            headers["Content-Type"] = "application/json";
            body = JSON.stringify(opts.body);
        }
        if (method !== "GET")
            headers["X-CSRF-Token"] = csrfMeta ? csrfMeta.content : "";
        let res;
        try {
            res = await fetch(url, { method, headers, body, credentials: "same-origin" });
        }
        catch (e) {
            const err = new Error("Network problem. Check your connection and try again.");
            err.network = true;
            throw err;
        }
        const type = res.headers.get("content-type") || "";
        const data = type.includes("json") ? await res.json().catch(() => ({})) : {};
        if (!res.ok) {
            if (res.status === 401 && !opts.noRedirect && !url.startsWith("/api/admin")) {
                location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search);
                return new Promise(() => { });
            }
            if (res.status === 401 && url.startsWith("/api/admin") && !opts.noRedirect) {
                location.href = "/admin/login";
                return new Promise(() => { });
            }
            const err = new Error(data.error || "Something went wrong. Please try again.");
            err.status = res.status;
            err.data = data;
            throw err;
        }
        return data;
    };
    /* ---- feedback UI ---- */
    let toastTimer;
    Q.toast = (msg, kind) => {
        let t = Q.$(".toast");
        if (!t) {
            t = document.createElement("div");
            t.className = "toast";
            t.setAttribute("role", "status");
            document.body.appendChild(t);
        }
        t.textContent = msg;
        t.className = "toast show" + (kind === "error" ? " error" : "");
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => t.classList.remove("show"), 4200);
    };
    Q.alertBox = (el, msg, kind = "error") => {
        if (!el)
            return;
        if (!msg) {
            el.className = "alert hidden";
            el.textContent = "";
            return;
        }
        el.className = "alert " + kind;
        el.textContent = msg;
        el.setAttribute("role", kind === "error" ? "alert" : "status");
    };
    Q.busy = (btn, on, label) => {
        if (!btn)
            return;
        if (on) {
            btn.dataset.label = btn.innerHTML;
            btn.disabled = true;
            btn.innerHTML = '<span class="spinner"></span> ' + Q.esc(label || "Please wait…");
        }
        else {
            btn.disabled = false;
            if (btn.dataset.label)
                btn.innerHTML = btn.dataset.label;
        }
    };
    Q.modal = (html, { wide = false, onClose } = {}) => {
        const back = document.createElement("div");
        back.className = "modal-backdrop open";
        back.innerHTML = '<div class="modal' + (wide ? " wide" : "") + '" role="dialog" aria-modal="true">' + html + "</div>";
        const close = () => { back.remove(); document.removeEventListener("keydown", esc); if (onClose)
            onClose(); };
        const esc = (e) => { if (e.key === "Escape")
            close(); };
        back.addEventListener("mousedown", (e) => { if (e.target === back)
            close(); });
        document.addEventListener("keydown", esc);
        document.body.appendChild(back);
        const first = back.querySelector("input,select,textarea,button");
        if (first)
            first.focus();
        back.close = close;
        return back;
    };
    Q.confirm = (message, { title = "Please confirm", ok = "Confirm", cancel = "Cancel", danger = false } = {}) => new Promise((resolve) => {
        const m = Q.modal('<h3>' + Q.esc(title) + '</h3><p>' + Q.esc(message) + '</p><div class="modal-actions"><button class="btn ghost" data-r="0">' + Q.esc(cancel) + '</button><button class="btn ' + (danger ? "danger" : "primary") + '" data-r="1">' + Q.esc(ok) + "</button></div>", { onClose: () => resolve(false) });
        Q.$$("[data-r]", m).forEach((b) => b.addEventListener("click", () => { const v = b.dataset.r === "1"; m.close = m.close; resolve(v); m.remove(); }));
    });
    /* ---- navigation / account ---- */
    Q.logout = async () => {
        try {
            await Q.api("/api/logout", { method: "POST", noRedirect: true });
        }
        catch (e) { /* already signed out */ }
        location.href = "/login?logged_out=1";
    };
    document.addEventListener("click", async (e) => {
        const out = e.target.closest("[data-logout]");
        if (out) {
            e.preventDefault();
            if (await Q.confirm("You will be signed out of Question Me on this browser.", { title: "Sign out?", ok: "Sign out" }))
                Q.logout();
        }
        const tg = e.target.closest(".nav-toggle");
        if (tg) {
            const c = Q.$(".nav-collapse");
            if (c) {
                c.classList.toggle("open");
                tg.setAttribute("aria-expanded", c.classList.contains("open"));
            }
        }
        const pw = e.target.closest(".pw-toggle");
        if (pw) {
            const i = pw.parentElement.querySelector("input");
            const show = i.type === "password";
            i.type = show ? "text" : "password";
            pw.textContent = show ? "Hide" : "Show";
        }
    });
    document.addEventListener("DOMContentLoaded", () => {
        const path = location.pathname;
        Q.$$(".nav-links a[href]").forEach((a) => { if (a.getAttribute("href") === path)
            a.classList.add("active"); });
    });
    /* ---- one-time welcome banner (message comes from the server session) ---- */
    Q.showWelcome = (msg, mount) => {
        if (!msg || !mount)
            return;
        mount.insertAdjacentHTML("afterbegin", '<div class="banner-welcome" role="status"><span aria-hidden="true">👋</span><span>' + Q.esc(msg) + '</span><button class="x" aria-label="Dismiss">×</button></div>');
        mount.querySelector(".banner-welcome .x").addEventListener("click", (e) => e.target.closest(".banner-welcome").remove());
    };
    /* ---- shared student boot: loads /api/me, fills header, returns user ---- */
    Q.bootStudent = async (opts = {}) => {
        const me = await Q.api("/api/me" + (opts.welcome ? "?welcome=1" : ""));
        const u = me.user;
        Q.$$("[data-user-name]").forEach((n) => (n.textContent = u.name));
        Q.$$("[data-user-initials]").forEach((n) => (n.textContent = Q.initials(u.name)));
        Q.$$("[data-user-sub]").forEach((n) => (n.textContent = "@" + (u.username || "")));
        me.user_obj = u;
        return me;
    };
    Q.stateBadge = (s) => ({ passed: '<span class="badge ok">Cleared</span>', available: '<span class="badge warm">Available</span>', locked: '<span class="badge gray">Locked</span>', unavailable: '<span class="badge gray">Unavailable</span>' }[s] || "");
    Q.passwordScore = (pw) => { let s = 0; if (pw.length >= 10)
        s++; if (pw.length >= 14)
        s++; if (/[a-z]/.test(pw) && /[A-Z]/.test(pw))
        s++; if (/\d/.test(pw))
        s++; if (/[^A-Za-z0-9]/.test(pw))
        s++; return Math.min(4, s); };
})();
