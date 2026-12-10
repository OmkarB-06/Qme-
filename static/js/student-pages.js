/* Student pages that share one small script: reasons, dashboard, level trail, mock-test list. */
(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc, page = location.pathname;
    /* ---------------------------- reasons ---------------------------- */
    if (page === "/reasons") {
        Q.bootStudent();
        const REASONS = ["To improve my logical thinking", "To improve my programming skills", "To prepare for placement interviews", "To prepare for aptitude exams", "To improve problem-solving skills", "To learn new programming languages", "To prepare for competitive exams", "Other"];
        $("#list").innerHTML = REASONS.map((r, i) => '<label class="check card flat" style="padding:12px 14px"><input type="checkbox" value="' + esc(r) + '" id="r' + i + '"><span>' + esc(r) + "</span></label>").join("");
        const other = () => Q.$$('#list input').find((i) => i.value === "Other");
        $("#list").addEventListener("change", () => $("#other-box").classList.toggle("hidden", !other().checked));
        $("#reasons-form").addEventListener("submit", async (e) => {
            e.preventDefault();
            const picked = Q.$$("#list input:checked").map((i) => i.value);
            if (!picked.length)
                return Q.alertBox($("#msg"), "Select at least one reason, or choose Skip for now.");
            if (picked.includes("Other") && !$("#other").value.trim())
                return Q.alertBox($("#msg"), "Please tell us your other reason.");
            Q.busy($("#submit"), true, "Saving…");
            try {
                const r = await Q.api("/api/save-reasons", { method: "POST", body: { reasons: picked, other_reason: $("#other").value } });
                location.href = r.redirect;
            }
            catch (err) {
                Q.busy($("#submit"), false);
                Q.alertBox($("#msg"), err.message);
            }
        });
        return;
    }
    /* --------------------------- dashboard --------------------------- */
    if (page === "/dashboard") {
        (async () => {
            const me = await Q.bootStudent({ welcome: true });
            Q.showWelcome(me.welcome, $("#welcome-slot"));
            const [trail, hist, mocks, prog] = await Promise.all([Q.api("/api/trail"), Q.api("/api/history"), Q.api("/api/mock-tests"), Q.api("/api/progress")]);
            const rows = hist.history, avg = rows.length ? rows.reduce((a, r) => a + (r.percent || 0), 0) / rows.length : null, best = rows.length ? Math.max(...rows.map((r) => r.percent || 0)) : null;
            $("#stats").innerHTML = [["Levels cleared", trail.passed + " / " + trail.total, "accent"], ["Tests taken", rows.length, ""], ["Average score", Q.pct(avg), "accent2"], ["Best score", Q.pct(best), ""]]
                .map(([l, v, c]) => '<div class="stat ' + c + '"><div class="label">' + l + '</div><div class="value">' + v + "</div></div>").join("");
            $("#running").innerHTML = prog.in_progress.map((a) => '<div class="alert warn row between"><span>⏳ Unfinished test: <strong>' + esc(a.title) + '</strong> — the timer is still running.</span><a class="btn sm primary" href="/test?' + (a.kind === "level" ? "level=" : "mock=") + a.ref + '">Resume</a></div>').join("");
            const nxt = trail.levels.find((l) => l.state === "available");
            $("#next-level").innerHTML = nxt ? '<div class="row between"><div><span class="badge warm">Level ' + nxt.number + " · " + esc(nxt.difficulty) + "</span><h3 style=\"margin:8px 0 2px\">" + esc(nxt.name) + '</h3><p class="muted small" style="margin:0">' + nxt.question_count + " questions · " + nxt.time_limit_minutes + ' minutes · pass at ' + nxt.passing_percent + '%</p></div><a class="btn primary" href="/test?level=' + nxt.number + '">' + (nxt.in_progress_attempt ? "Resume" : "Start") + " level " + nxt.number + "</a></div>"
                : '<div class="empty-state"><div class="big">🏆</div>' + (trail.total ? "You have cleared every available level. New levels will appear when published." : "No levels are published yet.") + "</div>";
            $("#mock-peek").innerHTML = mocks.tests.length ? mocks.tests.slice(0, 3).map((t) => '<div class="row between" style="padding:8px 0;border-bottom:1px solid var(--q-line)"><div><strong>' + esc(t.name) + '</strong><div class="small muted">' + t.question_count + " Qs · " + t.duration_minutes + ' min</div></div><a class="btn sm secondary" href="/test?mock=' + t.id + '">' + (t.in_progress_attempt ? "Resume" : "Start") + "</a></div>").join("") : '<div class="empty-state">No mock tests are published for your course yet.</div>';
            $("#recent").innerHTML = rows.length ? '<div class="table-wrap"><table><thead><tr><th>Test</th><th>Date</th><th class="num">Score</th><th>Grade</th><th>Result</th></tr></thead><tbody>' + rows.slice(0, 6).map((r) => "<tr><td>" + esc(r.title) + "</td><td>" + Q.fmtDate(r.date) + '</td><td class="num">' + Q.pct(r.percent) + "</td><td>" + esc(r.grade) + "</td><td>" + (r.passed ? '<span class="badge ok">Passed</span>' : '<span class="badge gray">Not yet</span>') + "</td></tr>").join("") + "</tbody></table></div>" : '<div class="empty-state"><div class="big">🚀</div>Take your first level to see results here.</div>';
        })().catch((e) => Q.toast(e.message, "error"));
        return;
    }
    /* ---------------------------- level trail ---------------------------- */
    if (page === "/trail") {
        let levels = [], filter = "all";
        Q.bootStudent();
        const TIERS = ["Foundations", "Building Speed", "Advanced Reasoning", "Expert Practice", "Placement-Ready"];
        const draw = () => {
            const shown = levels.filter((l) => filter === "all" || l.state === filter);
            if (!shown.length) {
                $("#trail").innerHTML = '<div class="empty-state"><div class="big">🧭</div>' + (levels.length ? "No levels match this filter." : "No levels are published yet. Please check back soon.") + "</div>";
                return;
            }
            let html = "", tier = 0;
            shown.forEach((l) => {
                if (l.tier !== tier) {
                    if (tier)
                        html += "</div>";
                    tier = l.tier;
                    html += '<div class="tier-head"><h3>' + TIERS[tier - 1] + '</h3><span class="muted small">' + esc(l.tier_blurb) + '</span></div><div class="levels">';
                }
                html += '<button class="level-card ' + l.state + '" data-n="' + l.number + '" ' + (l.state === "locked" || l.state === "unavailable" ? 'aria-disabled="true"' : "") + '><span class="num">' + l.number + "</span><strong>" + esc(l.name) + '</strong><span class="meta">' + l.question_count + " Qs · " + l.time_limit_minutes + ' min</span><span class="row" style="gap:6px">' + Q.stateBadge(l.state) + (l.in_progress_attempt ? '<span class="badge">In progress</span>' : "") + "</span>" + (l.best_percent != null ? '<span class="meta">Best ' + Q.pct(l.best_percent) + "</span>" : "") + "</button>";
            });
            $("#trail").innerHTML = html + "</div>";
        };
        Q.api("/api/trail").then((d) => { levels = d.levels; $("#summary").textContent = d.passed + " of " + d.total + " levels cleared"; draw(); }).catch((e) => ($("#summary").textContent = e.message));
        $("#filters").addEventListener("click", (e) => { const b = e.target.closest("[data-f]"); if (!b)
            return; filter = b.dataset.f; Q.$$("#filters .chip").forEach((c) => c.classList.toggle("active", c === b)); draw(); });
        $("#trail").addEventListener("click", (e) => {
            const c = e.target.closest(".level-card");
            if (!c)
                return;
            const l = levels.find((x) => x.number === +c.dataset.n);
            if (l.state === "locked")
                return Q.toast("Clear the previous level to unlock Level " + l.number + ".");
            if (l.state === "unavailable")
                return Q.toast("This level is temporarily unavailable.");
            const m = Q.modal('<span class="badge warm">Level ' + l.number + " · " + esc(l.difficulty) + "</span><h2 style=\"margin-top:10px\">" + esc(l.name) + '</h2><p class="muted">' + esc(l.description) + '</p><div class="grid g3" style="margin:14px 0"><div class="stat"><div class="label">Questions</div><div class="value">' + l.question_count + '</div></div><div class="stat"><div class="label">Time</div><div class="value">' + l.time_limit_minutes + 'm</div></div><div class="stat"><div class="label">Pass mark</div><div class="value">' + l.passing_percent + '%</div></div></div><p class="small muted">Questions are shuffled for every new attempt. ' + (l.in_progress_attempt ? "You have an unfinished attempt — resuming keeps your answers and order." : "The timer starts when you press Start.") + '</p><div class="modal-actions"><button class="btn ghost" id="x">Close</button><a class="btn primary" href="/test?level=' + l.number + '">' + (l.in_progress_attempt ? "Resume attempt" : "Start level") + "</a></div>");
            $("#x", m).onclick = () => m.close();
        });
        return;
    }
    /* ----------------------------- mock tests ----------------------------- */
    if (page === "/mock-tests") {
        Q.bootStudent();
        Q.api("/api/mock-tests").then((d) => {
            $("#mocks").innerHTML = d.tests.length ? d.tests.map((t) => '<article class="card mock-card" id="test-' + t.id + '"><div class="row between"><span class="badge warm">' + esc(t.difficulty) + "</span>" + (t.attempts ? '<span class="badge ok">Best ' + Q.pct(t.best_percent) + "</span>" : "") + "</div><h3>" + esc(t.name) + '</h3><p class="muted small" style="margin:0">' + esc(t.description || "") + '</p><div class="mock-meta"><span class="badge">' + t.question_count + ' questions</span><span class="badge">' + t.duration_minutes + ' min</span><span class="badge">' + t.total_marks + ' marks</span>' + (t.negative_marks ? '<span class="badge bad">−' + t.negative_marks + " per wrong</span>" : "") + "</div>" + (t.available_until ? '<p class="small muted" style="margin:0">Available until ' + Q.fmtDate(t.available_until) + "</p>" : "") + (t.ready ? '<a class="btn primary block" href="/test?mock=' + t.id + '">' + (t.in_progress_attempt ? "Resume test" : t.attempts ? "Retake test" : "Start test") + "</a>" : '<button class="btn block" disabled>Not ready yet</button>') + "</article>").join("")
                : '<div class="card empty-state" style="grid-column:1/-1"><div class="big">📝</div>No mock tests are published for your course yet. You will be notified when one is available.</div>';
            if (location.hash) {
                const el = document.querySelector(location.hash);
                if (el) {
                    el.scrollIntoView({ block: "center" });
                    el.style.outline = "3px solid var(--q-primary)";
                }
            }
        }).catch((e) => Q.toast(e.message, "error"));
    }
})();
