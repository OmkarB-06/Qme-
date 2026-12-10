/* Admin: Admin Members (roles & permissions), My Profile, Activity log. Also boots the admin app. */
(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc, A = window.Admin;
    const permBoxes = (sel, role) => (role === "super_admin" ? '<p class="small muted">Super Admins always have every permission.</p>' : '<div class="perm-grid">' + Object.entries(A.meta.permissions).filter(([k]) => k !== "admins.manage").map(([k, l]) => '<label class="check"><input type="checkbox" name="perm" value="' + k + '"' + (sel.includes(k) ? " checked" : "") + "><span>" + esc(l) + "</span></label>").join("") + "</div>");
    A.sections.team = async (c) => {
        $("#top-actions").innerHTML = '<button class="btn primary" id="new-admin">+ New administrator</button>';
        c.innerHTML = '<div class="alert info">Roles: <strong>Super Admin</strong> — everything, including this page. <strong>Manager</strong> — only the features ticked for them. <strong>Limited Access Admin</strong> — only the features explicitly assigned. Admin accounts can only be created here; there is no public admin registration.</div><div class="table-wrap"><table><thead><tr><th>Administrator</th><th>Role</th><th>Permissions</th><th>Last sign-in</th><th>Status</th><th></th></tr></thead><tbody id="rows"></tbody></table></div>';
        let cache = {};
        const load = async () => {
            const d = await Q.api("/api/admin/members");
            cache = Object.fromEntries(d.members.map((m) => [m.id, m]));
            $("#rows").innerHTML = d.members.map((m) => "<tr><td><strong>" + esc(m.name || "—") + '</strong><div class="small muted">' + esc(m.email) + '</div></td><td><span class="badge ' + (m.role === "super_admin" ? "warm" : "") + '">' + esc(m.role_label) + '</span></td><td class="small" style="max-width:340px">' + (m.role === "super_admin" ? "All" : m.permissions.length ? m.permissions.map((p) => esc(A.meta.permissions[p] || p)).join("; ") : '<span class="muted">None assigned</span>') + "</td><td>" + Q.fmtDate(m.last_login_at, true) + "</td><td>" + A.statusBadge(m.active ? "active" : "suspended") + "</td><td>" + (m.id === "env" ? '<span class="small muted">managed by environment</span>' : '<button class="btn sm ghost" data-e="' + m.id + '">Edit</button> <button class="btn sm danger" data-d="' + m.id + '">Remove</button>') + "</td></tr>").join("") || '<tr><td colspan="6"><div class="empty-state">No administrators yet.</div></td></tr>';
            Q.$$("[data-e]", c).forEach((b) => (b.onclick = () => form(cache[b.dataset.e])));
            Q.$$("[data-d]", c).forEach((b) => (b.onclick = async () => { if (!(await Q.confirm("Remove " + cache[b.dataset.d].email + "? They lose access immediately.", { ok: "Remove", danger: true })))
                return; try {
                await Q.api("/api/admin/members/" + b.dataset.d, { method: "DELETE" });
                Q.toast("Administrator removed.");
                load();
            }
            catch (e) {
                Q.toast(e.message, "error");
            } }));
        };
        function form(m) {
            const isNew = !m;
            m = m || { name: "", email: "", role: "manager", permissions: A.meta.role_defaults.manager, active: true };
            const modal = Q.modal("<h3>" + (isNew ? "New administrator" : "Edit " + esc(m.email)) + '</h3><div class="alert hidden"></div><div class="form-grid">' + A.field("am-name", "Name", "text", m.name, 'maxlength="80"') + A.field("am-email", "E-mail", "email", m.email, isNew ? "" : "disabled") +
                '<div class="field"><label for="am-role">Role</label><select id="am-role">' + A.options(Object.entries(A.meta.roles).map(([value, label]) => ({ value, label })), m.role) + '</select></div><div class="field"><label for="am-pw">' + (isNew ? "Password *" : "New password (leave empty to keep)") + '</label><input id="am-pw" type="password" autocomplete="new-password" maxlength="128"><span class="hint">At least 10 characters.</span></div></div><label class="check" style="margin-bottom:10px"><input type="checkbox" id="am-active"' + (m.active ? " checked" : "") + "><span>Account active</span></label><fieldset><legend>Permissions</legend><div id=\"perms\">" + permBoxes(m.permissions, m.role) + '</div></fieldset><div class="modal-actions"><button class="btn ghost" id="am-x">Cancel</button><button class="btn primary" id="am-s">Save</button></div>', { wide: true });
            $("#am-x", modal).onclick = () => modal.close();
            let prev = m.role;
            $("#am-role", modal).onchange = () => { const r = $("#am-role", modal).value; $("#perms", modal).innerHTML = permBoxes(A.meta.role_defaults[r] || [], r); prev = r; };
            $("#am-s", modal).onclick = async () => {
                const role = $("#am-role", modal).value, body = { name: $("#am-name", modal).value, role, permissions: A.checked(modal, "perm"), active: $("#am-active", modal).checked };
                if ($("#am-pw", modal).value)
                    body.password = $("#am-pw", modal).value;
                if (isNew) {
                    body.email = $("#am-email", modal).value;
                    if (!body.password)
                        return Q.alertBox(A.errBox(modal), "Enter a password.");
                }
                try {
                    if (isNew)
                        await Q.api("/api/admin/members", { method: "POST", body });
                    else
                        await Q.api("/api/admin/members/" + m.id, { method: "PUT", body });
                    modal.close();
                    Q.toast("Saved.");
                    load();
                }
                catch (e) {
                    Q.alertBox(A.errBox(modal), e.message);
                }
            };
        }
        $("#new-admin").onclick = () => form(null);
        await load();
    };
    A.sections.profile = async (c) => {
        const p = await Q.api("/api/admin/profile");
        c.innerHTML = '<div class="grid g2"><section class="card"><h3>My profile</h3><div id="pm" class="alert hidden"></div>' + A.field("ap-name", "Display name", "text", p.name, 'maxlength="80"' + (p.can_change_password ? "" : " disabled")) + A.field("ap-email", "E-mail", "text", p.email, "disabled") + '<p><span class="label">Role</span><br><span class="badge warm">' + esc(p.role_label) + '</span></p><p class="small muted">Account created: ' + Q.fmtDate(p.created_at) + " · Last sign-in: " + Q.fmtDate(p.last_login_at, true) + "</p>" + (p.can_change_password ? '<button class="btn primary" id="save-name">Save name</button>' : '<div class="alert info">This is the bootstrap account defined by environment variables; change it there.</div>') + "</section>" +
            '<section class="card"><h3>Change password</h3>' + (p.can_change_password ? '<div id="pw-msg" class="alert hidden"></div>' + A.field("cp-cur", "Current password", "password", "", 'autocomplete="current-password"') + A.field("cp-new", "New password", "password", "", 'autocomplete="new-password" maxlength="128"', "At least 10 characters.") + '<button class="btn primary" id="change-pw">Update password</button>' : '<p class="muted">Not available for the bootstrap account.</p>') + '</section></div><section class="card" style="margin-top:16px"><h3>My permissions</h3><div class="chips">' + (p.role === "super_admin" ? '<span class="badge ok">Everything</span>' : p.permissions.map((x) => '<span class="badge">' + esc(A.meta.permissions[x] || x) + "</span>").join("") || '<span class="muted">None assigned yet.</span>') + "</div></section>";
        const sn = $("#save-name");
        if (sn)
            sn.onclick = async () => { try {
                await Q.api("/api/admin/profile", { method: "PUT", body: { name: $("#ap-name").value } });
                Q.toast("Profile saved.");
            }
            catch (e) {
                Q.alertBox($("#pm"), e.message);
            } };
        const cp = $("#change-pw");
        if (cp)
            cp.onclick = async () => { try {
                await Q.api("/api/admin/profile", { method: "PUT", body: { current_password: $("#cp-cur").value, new_password: $("#cp-new").value } });
                Q.alertBox($("#pw-msg"), "Password updated.", "success");
                $("#cp-cur").value = $("#cp-new").value = "";
            }
            catch (e) {
                Q.alertBox($("#pw-msg"), e.message);
            } };
    };
    A.sections.logs = async (c) => {
        let page = 1;
        c.innerHTML = '<div class="table-wrap"><table><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Detail</th></tr></thead><tbody id="rows"></tbody></table></div><div class="pager" id="pager"></div>';
        const load = async () => { const d = await Q.api("/api/admin/logs?page=" + page); $("#rows").innerHTML = d.logs.map((l) => "<tr><td>" + Q.fmtDate(l.at, true) + "</td><td>" + esc(l.actor) + "</td><td>" + esc(l.action) + "</td><td>" + esc(l.detail) + "</td></tr>").join("") || '<tr><td colspan="4"><div class="empty-state">No activity yet.</div></td></tr>'; A.pager($("#pager"), d, (p) => { page = p; load(); }); };
        await load();
    };
    A.boot().catch((e) => { document.body.innerHTML = '<div class="page"><div class="card"><h2>Could not load the admin area</h2><p class="muted">' + esc(e.message) + '</p><a class="btn primary" href="/admin/login">Sign in</a></div></div>'; });
})();
