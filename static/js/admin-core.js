/* Admin shell, shared helpers, Overview, Member Management and Add New User. */
(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc;
    const A = (window.Admin = { me: null, meta: null, sections: {}, current: null });
    const statusBadge = (s) => '<span class="badge ' + (s === "active" || s === "published" ? "ok" : /suspended|declined|withdrawn|unpublished/.test(s) ? "bad" : s === "draft" ? "gray" : "warm") + '">' + esc(String(s).replace(/_/g, " ")) + "</span>";
    A.statusBadge = statusBadge;
    A.qs = (o) => Object.entries(o).filter(([, v]) => v !== "" && v != null).map(([k, v]) => encodeURIComponent(k) + "=" + encodeURIComponent(v)).join("&");
    A.can = (p) => A.me.permissions.includes(p);
    A.pager = (el, meta, go) => {
        el.innerHTML = meta.total ? '<span>' + meta.total + " result" + (meta.total === 1 ? "" : "s") + " · page " + meta.page + " of " + meta.pages + '</span><span class="row"><button class="btn sm ghost" data-p="-1" ' + (meta.page <= 1 ? "disabled" : "") + '>Previous</button><button class="btn sm ghost" data-p="1" ' + (meta.page >= meta.pages ? "disabled" : "") + ">Next</button></span>" : "";
        Q.$$("[data-p]", el).forEach((b) => (b.onclick = () => go(meta.page + +b.dataset.p)));
    };
    A.options = (list, sel, blank) => (blank != null ? '<option value="">' + esc(blank) + "</option>" : "") + list.map((o) => { const v = typeof o === "object" ? o.value : o, l = typeof o === "object" ? o.label : o; return '<option value="' + esc(v) + '"' + (String(v) === String(sel) ? " selected" : "") + ">" + esc(l) + "</option>"; }).join("");
    A.checks = (name, list, sel = []) => list.map((o) => '<label class="check" style="font-weight:500"><input type="checkbox" name="' + name + '" value="' + esc(o) + '"' + (sel.includes(o) ? " checked" : "") + "><span>" + esc(o) + "</span></label>").join("");
    A.checked = (root, name) => Q.$$('input[name="' + name + '"]:checked', root).map((i) => i.value);
    A.download = (url) => { const a = document.createElement("a"); a.href = url; a.download = ""; document.body.appendChild(a); a.click(); a.remove(); };
    A.errBox = (m) => Q.$(".alert", m);
    A.field = (id, label, type, value, extra = "", hint = "") => '<div class="field"><label for="' + id + '">' + label + "</label>" + (type === "textarea" ? '<textarea id="' + id + '" ' + extra + ">" + esc(value || "") + "</textarea>" : '<input id="' + id + '" type="' + type + '" value="' + esc(value == null ? "" : value) + '" ' + extra + ">") + (hint ? '<span class="hint">' + hint + "</span>" : "") + "</div>";
    /* ------------------------------ shell ------------------------------ */
    const NAV = [
        ["Overview", [["overview", "🏠 Overview", "dashboard.view"]]],
        ["Members", [["users", "👥 Member Management", "users.view"], ["adduser", "➕ Add New User", "users.create"]]],
        ["Learning", [["levels", "🧩 Levels", "levels.manage"], ["questions", "❓ Question Bank", "questions.manage"], ["mocks", "📝 Mock Tests", "tests.manage"], ["notifications", "🔔 Notifications", "notifications.manage"]]],
        ["Insights", [["analytics", "📊 Analytics", "analytics.view"], ["reports", "📤 Reports & Export", "reports.view"], ["feedback", "💬 Feedback", "feedback.view"]]],
        ["Administration", [["team", "🛡️ Admin Members", "admins.manage"], ["profile", "👤 My Profile", null], ["logs", "🗒️ Activity log", "logs.view"]]],
    ];
    A.go = (name) => { if (location.hash !== "#" + name)
        location.hash = name;
    else
        A.render(); };
    A.render = async () => {
        const name = location.hash.slice(1) || "overview";
        const item = NAV.flatMap(([, i]) => i).find((i) => i[0] === name && (!i[2] || A.can(i[2])));
        const target = item || NAV.flatMap(([, i]) => i).find((i) => !i[2] || A.can(i[2]));
        if (!target) {
            $("#content").innerHTML = '<div class="card"><h2>No access</h2><p class="muted">Your account has no permissions yet. Ask a Super Admin to assign some.</p></div>';
            return;
        }
        A.current = target[0];
        $("#page-title").textContent = target[1].replace(/^\S+\s/, "");
        Q.$$("#side-nav button").forEach((b) => b.classList.toggle("active", b.dataset.s === target[0]));
        $("#sidebar").classList.remove("open");
        $("#top-actions").innerHTML = "";
        const c = $("#content");
        c.innerHTML = '<p class="muted"><span class="spinner"></span> Loading…</p>';
        try {
            await A.sections[target[0]](c);
        }
        catch (e) {
            c.innerHTML = '<div class="alert error">' + esc(e.message) + "</div>";
        }
    };
    A.boot = async () => {
        A.me = await Q.api("/api/admin/me");
        A.meta = await Q.api("/api/admin/meta");
        $("#who").innerHTML = "<strong>" + esc(A.me.name || A.me.email) + '</strong><br><span class="badge warm">' + esc(A.me.role_label) + "</span>";
        $("#side-nav").innerHTML = NAV.map(([sec, items]) => { const vis = items.filter((i) => !i[2] || A.can(i[2])); return vis.length ? '<div class="sec">' + sec + "</div>" + vis.map((i) => '<button data-s="' + i[0] + '">' + i[1] + "</button>").join("") : ""; }).join("");
        $("#side-nav").addEventListener("click", (e) => { const b = e.target.closest("[data-s]"); if (b)
            A.go(b.dataset.s); });
        $("#menu").onclick = () => $("#sidebar").classList.toggle("open");
        const out = async () => { try {
            await Q.api("/api/admin/logout", { method: "POST", noRedirect: true });
        }
        catch (e) { /* ignore */ } location.href = "/admin/login"; };
        $("#logout").onclick = out;
        $("#logout-top").onclick = out;
        window.addEventListener("hashchange", A.render);
        A.render();
    };
    /* ----------------------------- overview ----------------------------- */
    A.sections.overview = async (c) => {
        const d = await Q.api("/api/admin/overview"), s = d.stats;
        c.innerHTML = '<div class="kpis">' + [["Students", s.students, "all accounts"], ["Active students", s.active_students, "can sign in"], ["Awaiting consent", s.pending_consent, "under-18 accounts"], ["Completed tests", s.completed_tests, "levels + mocks"],
            ["Published levels", s.levels_published + " / " + s.levels_total, "visible to students"], ["Active questions", s.questions, "in the bank"], ["Published mock tests", s.mock_tests, ""], ["Feedback received", s.feedback, ""]].map(([l, v, n]) => '<div class="kpi"><div class="label">' + l + '</div><div class="value">' + v + '</div><div class="note">' + n + "</div></div>").join("") + "</div>" +
            '<div class="grid g2"><section class="card"><div class="card-head"><h3>Newest members</h3>' + (A.can("users.view") ? '<button class="link-btn" data-go="users">View all</button>' : "") + "</div>" + (d.recent_users.length ? '<table><tbody>' + d.recent_users.map((u) => '<tr><td><a href="/admin/users/' + u.id + '">' + esc(u.username) + "</a><div class=\"small muted\">" + esc(u.name) + "</div></td><td>" + Q.fmtDate(u.created_at) + "</td><td>" + statusBadge(u.status) + "</td></tr>").join("") + "</tbody></table>" : '<div class="empty-state">No members yet.</div>') + "</section>" +
            '<section class="card"><div class="card-head"><h3>Recent admin activity</h3></div>' + (d.recent_logs.length ? '<ul class="small" style="padding-left:18px;margin:0">' + d.recent_logs.map((l) => "<li><strong>" + esc(l.action) + "</strong> — " + esc(l.detail) + '<br><span class="muted">' + esc(l.actor) + " · " + Q.fmtDate(l.at, true) + "</span></li>").join("") + "</ul>" : '<div class="empty-state">Nothing logged yet.</div>') + "</section></div>";
        Q.$$("[data-go]", c).forEach((b) => (b.onclick = () => A.go(b.dataset.go)));
    };
    /* ---------------------------- member management ---------------------------- */
    A.sections.users = async (c) => {
        const st = { q: "", status: "", course: "", institute: "", age: "", sort: "created_at", dir: "desc", page: 1 };
        c.innerHTML = '<div class="toolbar"><input class="grow" id="q" type="search" placeholder="Search name, username, e-mail, course, institute…" aria-label="Search members"><select id="status" aria-label="Status">' + A.options([["active", "Active"], ["suspended", "Suspended"], ["pending_parental_consent", "Awaiting parental consent"], ["pending_admin_review", "Awaiting admin review"], ["consent_declined", "Consent declined"], ["consent_expired", "Consent expired"], ["consent_withdrawn", "Consent withdrawn"]].map(([value, label]) => ({ value, label })), "", "All statuses") +
            '</select><select id="course" aria-label="Course">' + A.options(A.meta.courses, "", "All courses") + '</select><select id="age" aria-label="Age group"><option value="">All ages</option><option value="minor">Under 18 only</option></select><button class="btn secondary" id="export">⬇ Export Excel</button></div>' +
            '<div class="table-wrap"><table><thead><tr>' + [["username", "Username"], ["name", "Full name"], ["email", "Email"], ["created_at", "Registered"], ["course", "Course"], ["institute", "Institute"], ["tests", "Tests"], ["levels_cleared", "Levels"], ["avg_percent", "Avg %"], ["rating", "Rating"], [null, "Feedback"], ["status", "Status"], [null, ""]].map(([k, l]) => "<th" + (k ? ' class="sortable" data-k="' + k + '"' : "") + ">" + l + "</th>").join("") + '</tr></thead><tbody id="rows"></tbody></table></div><div class="pager" id="pager"></div>';
        const load = async () => {
            const d = await Q.api("/api/admin/users?" + A.qs(st));
            $("#rows").innerHTML = d.users.length ? d.users.map((u) => '<tr><td><a href="/admin/users/' + u.id + '" title="Open profile"><strong>' + esc(u.username) + "</strong></a>" + (u.is_minor ? ' <span class="badge warm">U18</span>' : "") + "</td><td>" + esc(u.name) + "</td><td>" + esc(u.email) + "</td><td>" + Q.fmtDate(u.created_at) + "</td><td>" + esc(u.course) + "</td><td>" + esc(u.institute) + '</td><td class="num">' + u.tests + '</td><td class="num">' + u.levels_cleared + '</td><td class="num">' + Q.pct(u.avg_percent) + "</td><td>" + (u.rating ? '<span class="stars">' + "★".repeat(u.rating) + "</span>" : "—") + '</td><td class="small" style="max-width:200px">' + esc(u.feedback) + "</td><td>" + statusBadge(u.status) + "</td><td>" + (A.can("users.manage") && (u.status === "active" || u.status === "suspended") ? '<button class="btn sm ghost" data-t="' + u.id + '" data-s="' + u.status + '">' + (u.status === "active" ? "Suspend" : "Reactivate") + "</button>" : "") + "</td></tr>").join("") : '<tr><td colspan="13"><div class="empty-state"><div class="big">👥</div>No members match these filters.</div></td></tr>';
            A.pager($("#pager"), d, (p) => { st.page = p; load(); });
            Q.$$("[data-t]", c).forEach((b) => (b.onclick = async () => { const to = b.dataset.s === "active" ? "suspended" : "active"; if (!(await Q.confirm((to === "suspended" ? "Suspend" : "Reactivate") + " this member?", { ok: to === "suspended" ? "Suspend" : "Reactivate", danger: to === "suspended" })))
                return; try {
                await Q.api("/api/admin/users/" + b.dataset.t + "/status", { method: "PUT", body: { status: to } });
                Q.toast("Member updated.");
                load();
            }
            catch (e) {
                Q.toast(e.message, "error");
            } }));
        };
        $("#q").oninput = Q.debounce(() => { st.q = $("#q").value; st.page = 1; load(); });
        ["status", "course", "age"].forEach((k) => ($("#" + k).onchange = () => { st[k] = $("#" + k).value; st.page = 1; load(); }));
        Q.$$("th.sortable", c).forEach((th) => (th.onclick = () => { st.dir = st.sort === th.dataset.k && st.dir === "asc" ? "desc" : "asc"; st.sort = th.dataset.k; load(); }));
        $("#export").onclick = () => A.download("/api/admin/export/members.xlsx?" + A.qs({ q: st.q, status: st.status, course: st.course, age: st.age }));
        await load();
    };
    /* ------------------------------ add new user ------------------------------ */
    A.sections.adduser = async (c) => {
        const m = A.meta;
        c.innerHTML = '<div class="card" style="max-width:860px"><h2 style="margin-top:0">Add New User</h2><p class="muted">Creates a student account. Adults are active immediately; under-18 students stay inactive until their parent or guardian verifies and consents.</p><div id="msg" class="alert hidden"></div><form id="nu" novalidate><div class="form-grid">' +
            A.field("nu-name", "Full name *", "text", "", 'maxlength="80"') + A.field("nu-username", "Username *", "text", "", 'maxlength="30" autocomplete="off"', "3–30 letters, numbers, dots or underscores") + A.field("nu-email", "E-mail *", "email", "", 'maxlength="254" autocomplete="off"') +
            '<div class="field"><label for="nu-password">Temporary password *</label><div class="pw-wrap"><input id="nu-password" type="password" autocomplete="new-password" maxlength="128"><button type="button" class="pw-toggle">Show</button></div><span class="hint">At least 10 characters. Share it securely; the user can change it in their profile. It is stored only as a hash and never shown again.</span></div>' +
            A.field("nu-dob", "Date of birth *", "date", "") + A.field("nu-phone", "Phone", "tel", "", 'maxlength="20"') +
            '<div class="field"><label for="nu-course">Course *</label><select id="nu-course">' + A.options(m.courses, "", "Select course") + '</select></div><div class="field"><label for="nu-category">Category *</label><select id="nu-category">' + A.options(m.student_categories, "", "Select category") + '</select></div><div class="field"><label for="nu-type">Institute type *</label><select id="nu-type" disabled><option value="">Choose a category first</option></select></div>' + A.field("nu-institute", "Institute name *", "text", "", 'maxlength="160"') +
            '</div><fieldset id="nu-guard" class="hidden"><legend>Parent or guardian (student is under 18)</legend><div class="form-grid">' + A.field("nu-gname", "Guardian full name *", "text", "", 'maxlength="80"') + '<div class="field"><label for="nu-grel">Relationship *</label><select id="nu-grel">' + A.options(m.relationships, "", "Select") + "</select></div>" + '<div class="field wide"><label for="nu-gemail">Guardian e-mail *</label><input id="nu-gemail" type="email" maxlength="254"></div></div>' + (m.mail_ready ? "" : '<div class="alert warn">E-mail delivery is not configured, so under-18 accounts cannot be created.</div>') + '</fieldset><button class="btn primary" id="nu-submit" type="submit">Create user</button></form></div>';
        const age = (v) => { if (!v)
            return null; const d = new Date(v + "T00:00:00"), n = new Date(); let a = n.getFullYear() - d.getFullYear(); if (n.getMonth() < d.getMonth() || (n.getMonth() === d.getMonth() && n.getDate() < d.getDate()))
            a--; return a; };
        $("#nu-dob").max = new Date().toISOString().slice(0, 10);
        $("#nu-dob").onchange = () => $("#nu-guard").classList.toggle("hidden", !(age($("#nu-dob").value) < 18 && age($("#nu-dob").value) !== null));
        $("#nu-category").onchange = () => { const t = $("#nu-type"); t.innerHTML = '<option value="">Select institute type</option>' + A.options(m.institute_types[$("#nu-category").value] || []); t.disabled = !$("#nu-category").value; };
        $("#nu").onsubmit = async (e) => {
            e.preventDefault();
            const a = age($("#nu-dob").value), minor = a !== null && a < 18;
            Q.alertBox($("#msg"), "");
            const body = { name: $("#nu-name").value, username: $("#nu-username").value.trim().toLowerCase(), email: $("#nu-email").value.trim(), password: $("#nu-password").value, dob: $("#nu-dob").value, phone: $("#nu-phone").value.trim(), course: $("#nu-course").value, category: $("#nu-category").value, institute_type: $("#nu-type").value, institute: $("#nu-institute").value };
            if (minor)
                Object.assign(body, { guardian_name: $("#nu-gname").value, guardian_relationship: $("#nu-grel").value, guardian_email: $("#nu-gemail").value.trim() });
            Q.busy($("#nu-submit"), true, "Creating…");
            try {
                const r = await Q.api("/api/admin/users", { method: "POST", body });
                Q.alertBox($("#msg"), r.message, "success");
                Q.toast(r.message);
                $("#nu").reset();
                $("#nu-guard").classList.add("hidden");
            }
            catch (err) {
                Q.alertBox($("#msg"), err.message);
                window.scrollTo({ top: 0, behavior: "smooth" });
            }
            Q.busy($("#nu-submit"), false);
        };
    };
})();
