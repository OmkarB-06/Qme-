/* Progress page: profile, KPIs, level completion, charts, history and the notifications panel. */
(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc;
    let history = [], hFilter = "all", hPage = 1;
    const PER = 8;
    /* ------------------------- notifications panel ------------------------- */
    const drawer = $("#drawer"), bg = $("#drawer-bg");
    const setCount = (n) => { const b = $("#notif-count"); b.textContent = n; b.classList.toggle("zero", !n); $("#open-notifs").setAttribute("aria-label", "Notifications, " + n + " unread"); };
    async function loadNotifs() {
        const d = await Q.api("/api/notifications");
        setCount(d.unread);
        $("#drawer-sub").textContent = d.unread ? d.unread + " unread" : "You're all caught up";
        $("#notif-list").innerHTML = d.notifications.length ? d.notifications.map((n) => '<article class="notif ' + (n.read ? "read" : "unread") + '" data-id="' + n.id + '"><div class="nt"><span>' + esc(n.title) + "</span>" + (n.read ? '<span class="badge gray">Read</span>' : '<span class="ndot" title="Unread"></span>') + "</div><time datetime=\"" + esc(n.created_at) + '">' + Q.fmtDate(n.created_at, true) + "</time><p>" + esc(n.body) + '</p><div class="row">' + (n.link ? '<a class="btn sm primary" href="' + esc(n.link) + '" data-open="' + n.id + '">Open</a>' : "") + (n.read ? "" : '<button class="btn sm ghost" data-read="' + n.id + '">Mark as read</button>') + "</div></article>").join("")
            : '<div class="empty-state"><div class="big">🔔</div>No notifications yet. New mock tests and updates will appear here.</div>';
    }
    const openDrawer = () => { drawer.classList.add("open"); bg.classList.add("open"); drawer.setAttribute("aria-hidden", "false"); loadNotifs().catch((e) => Q.toast(e.message, "error")); $("#close-drawer").focus(); };
    const closeDrawer = () => { drawer.classList.remove("open"); bg.classList.remove("open"); drawer.setAttribute("aria-hidden", "true"); $("#open-notifs").focus(); };
    $("#open-notifs").addEventListener("click", openDrawer);
    bg.addEventListener("click", closeDrawer);
    $("#close-drawer").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && drawer.classList.contains("open"))
        closeDrawer(); });
    $("#mark-all").addEventListener("click", async () => { await Q.api("/api/notifications/read-all", { method: "POST" }); loadNotifs(); });
    $("#notif-list").addEventListener("click", async (e) => {
        const r = e.target.closest("[data-read]"), o = e.target.closest("[data-open]");
        if (r) {
            await Q.api("/api/notifications/" + r.dataset.read + "/read", { method: "POST" });
            loadNotifs();
        }
        if (o) {
            e.preventDefault();
            const href = o.getAttribute("href");
            try {
                await Q.api("/api/notifications/" + o.dataset.open + "/read", { method: "POST" });
            }
            catch (x) { /* navigate anyway */ }
            location.href = href;
        }
    });
    /* ------------------------------- profile ------------------------------- */
    async function loadProfile() {
        const p = (await Q.api("/api/profile")).profile;
        $("#p-name").textContent = p.name;
        $("#p-avatar").textContent = Q.initials(p.name);
        $("#p-bio").textContent = p.bio || "Add a short bio to personalise your profile.";
        $("#p-sub").textContent = [("@" + p.username), p.course, p.institute].filter(Boolean).join(" · ") + (p.joined ? " · Joined " + Q.fmtDate(p.joined) : "");
        $("#edit-profile").onclick = () => {
            const m = Q.modal('<h3>Edit profile</h3><div id="pe" class="alert hidden"></div><div class="field"><label for="pn">Display name</label><input id="pn" maxlength="80" value="' + esc(p.name) + '"></div><div class="field"><label for="pb">Bio</label><textarea id="pb" maxlength="300">' + esc(p.bio || "") + '</textarea><span class="hint">Up to 300 characters.</span></div><div class="modal-actions"><button class="btn ghost" id="pc">Cancel</button><button class="btn primary" id="ps">Save</button></div>');
            $("#pc", m).onclick = () => m.close();
            $("#ps", m).onclick = async () => { try {
                await Q.api("/api/profile", { method: "POST", body: { name: $("#pn", m).value, bio: $("#pb", m).value } });
                m.close();
                Q.toast("Profile updated.");
                loadProfile();
                Q.bootStudent();
            }
            catch (e) {
                Q.alertBox($("#pe", m), e.message);
            } };
        };
    }
    /* ------------------------------ history ------------------------------ */
    function drawHistory() {
        const rows = history.filter((r) => hFilter === "all" || r.kind === hFilter), pages = Math.max(1, Math.ceil(rows.length / PER));
        hPage = Math.min(hPage, pages);
        const slice = rows.slice((hPage - 1) * PER, hPage * PER);
        $("#history").innerHTML = rows.length ? '<div class="table-wrap"><table><thead><tr><th>Test</th><th>Date</th><th class="num">Correct</th><th class="num">Incorrect</th><th class="num">Skipped</th><th class="num">Score</th><th>Grade</th><th>Result</th><th></th></tr></thead><tbody>' + slice.map((r) => "<tr><td>" + esc(r.title) + (r.kind === "mock" ? ' <span class="badge warm">Mock</span>' : "") + "</td><td>" + Q.fmtDate(r.date) + '</td><td class="num">' + r.correct + '</td><td class="num">' + r.incorrect + '</td><td class="num">' + r.unattempted + '</td><td class="num">' + Q.pct(r.percent) + "</td><td>" + esc(r.grade) + "</td><td>" + (r.passed ? '<span class="badge ok">Passed</span>' : '<span class="badge gray">Not yet</span>') + "</td><td>" + (r.attempt_id ? '<a href="/result?attempt=' + r.attempt_id + '">Review</a>' : '<span class="muted small">—</span>') + "</td></tr>").join("") + "</tbody></table></div>" : '<div class="empty-state"><div class="big">📘</div>No tests in this view yet.</div>';
        $("#hpager").innerHTML = rows.length > PER ? '<span>' + rows.length + ' tests · page ' + hPage + " of " + pages + '</span><span class="row"><button class="btn sm ghost" id="hp" ' + (hPage <= 1 ? "disabled" : "") + '>Previous</button><button class="btn sm ghost" id="hn" ' + (hPage >= pages ? "disabled" : "") + ">Next</button></span>" : "";
        const p = $("#hp"), n = $("#hn");
        if (p)
            p.onclick = () => { hPage--; drawHistory(); };
        if (n)
            n.onclick = () => { hPage++; drawHistory(); };
    }
    $("#hf").addEventListener("click", (e) => { const b = e.target.closest("[data-f]"); if (!b)
        return; hFilter = b.dataset.f; hPage = 1; Q.$$("#hf .chip").forEach((c) => c.classList.toggle("active", c === b)); drawHistory(); });
    function miniCalendar() {
        const now = new Date(), y = now.getFullYear(), m = now.getMonth(), first = new Date(y, m, 1).getDay(), days = new Date(y, m + 1, 0).getDate();
        const count = {};
        history.forEach((r) => { if (r.date)
            count[r.date] = (count[r.date] || 0) + 1; });
        let h = '<p class="small muted" style="margin-top:0">' + now.toLocaleString(undefined, { month: "long", year: "numeric" }) + '</p><div class="heat">' + "SMTWTFS".split("").map((d) => '<div class="head">' + d + "</div>").join("") + '<div style="background:none"></div>'.repeat(first);
        for (let d = 1; d <= days; d++) {
            const key = y + "-" + String(m + 1).padStart(2, "0") + "-" + String(d).padStart(2, "0"), c = count[key] || 0;
            h += '<div class="' + (c ? "l" + Math.min(3, c) : "") + (d === now.getDate() ? " today" : "") + '" title="' + c + ' test(s)">' + d + "</div>";
        }
        $("#mini-cal").innerHTML = h + "</div>";
    }
    async function init() {
        Q.bootStudent();
        loadProfile().catch((e) => Q.toast(e.message, "error"));
        const [trail, hist, prog] = await Promise.all([Q.api("/api/trail"), Q.api("/api/history"), Q.api("/api/progress")]);
        history = hist.history;
        Q.api("/api/notifications").then((d) => setCount(d.unread)).catch(() => { });
        const rows = history, avg = rows.length ? rows.reduce((a, r) => a + (r.percent || 0), 0) / rows.length : null;
        const passes = rows.filter((r) => r.passed).length;
        $("#stats").innerHTML = [["Levels cleared", trail.passed + " / " + trail.total, "accent"], ["Tests taken", rows.length, ""], ["Average score", Q.pct(avg), "accent2"], ["Pass rate", rows.length ? Math.round((passes / rows.length) * 100) + "%" : "—", ""]].map(([l, v, c]) => '<div class="stat ' + c + '"><div class="label">' + l + '</div><div class="value">' + v + "</div></div>").join("");
        $("#running").innerHTML = prog.in_progress.map((a) => '<div class="alert warn row between"><span>⏳ Unfinished test: <strong>' + esc(a.title) + "</strong></span><a class=\"btn sm primary\" href=\"/test?" + (a.kind === "level" ? "level=" : "mock=") + a.ref + '">Resume</a></div>').join("");
        $("#lv-sum").textContent = trail.passed + " of " + trail.total + " cleared";
        $("#lv-bar").style.width = (trail.total ? (trail.passed / trail.total) * 100 : 0) + "%";
        $("#lv-dots").innerHTML = trail.levels.map((l) => '<span class="' + (l.state === "passed" ? "p" : l.state === "available" ? "a" : "") + '" title="Level ' + l.number + (l.best_percent != null ? " · best " + l.best_percent + "%" : "") + '">' + l.number + "</span>").join("") || '<span class="muted small">No levels published.</span>';
        const recent = rows.slice(0, 20).reverse();
        QCharts.line($("#perf"), { labels: recent.map((r, i) => Q.fmtDate(r.date) + " #" + (i + 1)), series: [{ name: "Score %", values: recent.map((r) => r.percent || 0), color: QCharts.C.strong }], allowZero: true, emptyMessage: "Complete a test to see your score trend." });
        const g = {};
        rows.forEach((r) => (g[r.grade || "–"] = (g[r.grade || "–"] || 0) + 1));
        QCharts.donut($("#mix"), { labels: Object.keys(g), values: Object.values(g), centerLabel: "tests", colors: ["#5A45D6", "#9381FF", "#B8B8FF", "#FFD8BE", "#F0A874", "#C9C6E6"] });
        miniCalendar();
        drawHistory();
        if (location.hash === "#notifications")
            openDrawer();
    }
    init().catch((e) => Q.toast(e.message, "error"));
})();
