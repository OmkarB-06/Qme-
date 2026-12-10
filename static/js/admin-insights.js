/* Admin: Analytics dashboard, Reports & Export, Feedback. All figures come from the API (real records). */
(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc, A = window.Admin;
    const filterBar = (extra = "") => '<div class="dash-filters"><div class="filter-row">' +
        '<div class="field"><label for="f-from">From</label><input id="f-from" type="date"></div><div class="field"><label for="f-to">To</label><input id="f-to" type="date"></div>' +
        '<div class="field"><label for="f-course">Course</label><select id="f-course">' + A.options(A.meta.courses, "", "All courses") + '</select></div>' +
        '<div class="field"><label for="f-institute">Institute</label><input id="f-institute" list="inst-list" placeholder="All institutes"><datalist id="inst-list">' + A.meta.institutes.map((i) => '<option value="' + esc(i) + '">').join("") + "</datalist></div>" + extra +
        '<div class="field"><button class="btn secondary block" id="f-reset">Reset</button></div></div></div>';
    const read = () => ({ from: $("#f-from").value, to: $("#f-to").value, course: $("#f-course").value, institute: $("#f-institute").value.trim(), level: $("#f-level") ? $("#f-level").value : "", test_category: $("#f-tcat") ? $("#f-tcat").value : "", test: $("#f-test") ? $("#f-test").value : "" });
    const bindFilters = (cb) => { Q.$$(".dash-filters input,.dash-filters select").forEach((i) => (i.onchange = Q.debounce(cb, 200))); $("#f-institute").oninput = Q.debounce(cb, 450); $("#f-reset").onclick = () => { Q.$$(".dash-filters input,.dash-filters select").forEach((i) => (i.value = "")); cb(); }; };
    /* ================================ ANALYTICS ================================ */
    A.sections.analytics = async (c) => {
        c.innerHTML = filterBar('<div class="field"><label for="f-level">Level</label><input id="f-level" type="number" min="1" placeholder="Any"></div><div class="field"><label for="f-tcat">Test category</label><select id="f-tcat">' + A.options(["Level assessments", "Mock tests"].concat(A.meta.question_categories), "", "All tests") + "</select></div>") +
            '<p class="small muted" id="scope"></p><div class="kpis" id="kpis"></div><div class="grid g2" id="charts"></div>';
        const card = (id, t, sub) => '<section class="card"><div class="card-head"><h3>' + t + "</h3>" + (sub ? '<span class="small muted">' + sub + "</span>" : "") + '</div><div id="' + id + '"></div></section>';
        $("#charts").innerHTML = card("c-reg", "Student registration growth", "new students and running total") + card("c-act", "Test activity over time", "completed tests") + card("c-course", "Course-wise students") + card("c-inst", "Institute-wise students", "top 10") + card("c-lvl", "Level completion", "students who cleared each level") + card("c-perf", "Student performance", "students by their average score") + card("c-res", "Test results", "passed vs not passed") + card("c-grade", "Grade distribution") + card("c-rate", "Feedback star ratings");
        const load = async () => {
            const p = read();
            const d = await Q.api("/api/admin/analytics?" + A.qs(p)), k = d.kpis;
            $("#scope").textContent = d.filters_applied ? "Filters applied. “Active students” = signed in or took a test within the selected range (default: last 30 days)." : "All data. “Active students” = signed in or took a test in the last 30 days.";
            $("#kpis").innerHTML = [["Registered students", k.registered_students, "as of the end date"], ["Active students", k.active_students, ""], ["Total test attempts", k.total_attempts, "incl. unfinished"], ["Completed tests", k.completed_tests, ""], ["Levels cleared", k.levels_cleared, ""], ["Average performance", Q.pct(k.average_performance), "mean score"], ["Feedback received", k.feedback_received, ""], ["Average star rating", k.average_rating == null ? "—" : k.average_rating + " ★", ""]]
                .map(([l, v, n]) => '<div class="kpi"><div class="label">' + l + '</div><div class="value">' + v + '</div><div class="note">' + n + "</div></div>").join("");
            QCharts.line($("#c-reg"), { labels: d.registration.labels, series: [{ name: "New students", values: d.registration.new, color: QCharts.C.primary }, { name: "Total", values: d.registration.cumulative, color: QCharts.C.peachStrong }] });
            QCharts.bar($("#c-act"), { labels: d.activity.labels, series: [{ name: "Tests completed", values: d.activity.attempts, color: QCharts.C.primary }] });
            QCharts.donut($("#c-course"), { labels: d.courses.labels, values: d.courses.values, centerLabel: "students" });
            QCharts.bar($("#c-inst"), { labels: d.institutes.labels, series: [{ name: "Students", values: d.institutes.values, color: QCharts.C.strong }], horizontal: true });
            QCharts.bar($("#c-lvl"), { labels: d.level_completion.labels, series: [{ name: "Students cleared", values: d.level_completion.values, color: QCharts.C.primary }] });
            QCharts.bar($("#c-perf"), { labels: d.performance.labels, series: [{ name: "Students", values: d.performance.values, color: QCharts.C.lav }] });
            QCharts.donut($("#c-res"), { labels: ["Passed", "Not passed"], values: [d.results.passed, d.results.not_passed], colors: [QCharts.C.primary, QCharts.C.peachStrong], centerLabel: "tests" });
            QCharts.bar($("#c-grade"), { labels: Object.keys(d.results.grades), series: [{ name: "Tests", values: Object.values(d.results.grades), color: QCharts.C.strong }] });
            QCharts.bar($("#c-rate"), { labels: d.ratings.labels, series: [{ name: "Responses", values: d.ratings.values, color: QCharts.C.peachStrong }] });
        };
        bindFilters(() => load().catch((e) => Q.toast(e.message, "error")));
        await load();
    };
    /* ============================ REPORTS & EXPORT ============================ */
    const REPORTS = [["learners", "Learners", "status"], ["attempts", "Test attempts", "result"], ["level_completion", "Level completion", "cleared"], ["questions", "Question bank", "active"], ["progress", "Student progress", ""], ["test_performance", "Test performance", ""], ["courses_institutes", "Course & institute", ""], ["feedback", "Feedback & ratings", "rating"]];
    A.sections.reports = async (c) => {
        let kind = "learners", page = 1;
        const statusOpts = { status: A.options([["active", "Active"], ["suspended", "Suspended"], ["pending_parental_consent", "Awaiting consent"], ["consent_declined", "Consent declined"]].map(([value, label]) => ({ value, label })), "", "Any status"), result: A.options([{ value: "passed", label: "Passed" }, { value: "failed", label: "Not passed" }], "", "Any result"), cleared: A.options([{ value: "cleared", label: "Cleared" }, { value: "not cleared", label: "Not cleared" }], "", "Any"), active: A.options([{ value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }], "", "Any"), rating: A.options([5, 4, 3, 2, 1].map((n) => ({ value: n, label: n + " ★" })), "", "Any rating") };
        c.innerHTML = '<div class="tabs" id="rtabs" role="tablist">' + REPORTS.map(([k, l]) => '<button class="tab' + (k === kind ? " active" : "") + '" data-k="' + k + '" role="tab">' + l + "</button>").join("") + '</div><div id="rfilters"></div><div class="row between" style="margin-bottom:10px"><span class="muted small" id="rcount"></span><button class="btn primary" id="rexport">⬇ Export to Excel</button></div><div class="table-wrap" style="max-height:60vh"><table><thead id="rhead"></thead><tbody id="rbody"></tbody></table></div><div class="pager" id="rpager"></div>';
        const filters = () => {
            const r = REPORTS.find((x) => x[0] === kind), st = r[2];
            $("#rfilters").innerHTML = filterBar((["attempts", "level_completion", "questions", "test_performance"].includes(kind) ? '<div class="field"><label for="f-level">Level</label><input id="f-level" type="number" min="1" placeholder="Any"></div>' : "") + (["attempts", "test_performance"].includes(kind) ? '<div class="field"><label for="f-test">Mock test</label><select id="f-test">' + A.options(A.meta.mocks.map((m) => ({ value: m.id, label: m.name })), "", "Any test") + '</select></div><div class="field"><label for="f-tcat">Test category</label><select id="f-tcat">' + A.options(["Level assessments", "Mock tests"].concat(A.meta.question_categories), "", "All") + "</select></div>" : "") + (st ? '<div class="field"><label for="f-status">' + (kind === "feedback" ? "Rating" : "Status") + '</label><select id="f-status">' + statusOpts[st] + "</select></div>" : "") + '<div class="field"><label for="f-student">Student ID</label><input id="f-student" type="number" min="1" placeholder="Any"></div>' + (["questions", "feedback"].includes(kind) ? '<div class="field"><label for="f-q">Search</label><input id="f-q" type="search"></div>' : "") + (kind === "questions" ? '<div class="field"><label for="f-cat">Category</label><select id="f-cat">' + A.options(A.meta.question_categories, "", "All") + "</select></div>" : ""));
            bindFilters(() => { page = 1; run(); });
            ["f-status", "f-student", "f-q", "f-cat"].forEach((id) => { const e = $("#" + id); if (e)
                e.onchange = e.oninput = Q.debounce(() => { page = 1; run(); }, 350); });
        };
        const params = () => ({ ...read(), status: ($("#f-status") || {}).value, student: ($("#f-student") || {}).value, q: ($("#f-q") || {}).value, category: ($("#f-cat") || {}).value });
        const run = async () => {
            const d = await Q.api("/api/admin/reports/" + kind + "?" + A.qs({ ...params(), page, per_page: 25 }));
            $("#rhead").innerHTML = "<tr>" + d.headers.map((h) => "<th>" + esc(h) + "</th>").join("") + "</tr>";
            $("#rbody").innerHTML = d.rows.length ? d.rows.map((r) => "<tr>" + r.map((v) => "<td" + (typeof v === "number" ? ' class="num"' : "") + ">" + esc(v == null ? "" : v) + "</td>").join("") + "</tr>").join("") : '<tr><td colspan="' + d.headers.length + '"><div class="empty-state"><div class="big">📄</div>No records match these filters.</div></td></tr>';
            $("#rcount").textContent = d.total + " record" + (d.total === 1 ? "" : "s") + " — the Excel export contains exactly these filtered records.";
            A.pager($("#rpager"), d, (p) => { page = p; run(); });
        };
        $("#rtabs").onclick = (e) => { const b = e.target.closest("[data-k]"); if (!b)
            return; kind = b.dataset.k; page = 1; Q.$$("#rtabs .tab").forEach((t) => t.classList.toggle("active", t === b)); filters(); run().catch((x) => Q.toast(x.message, "error")); };
        $("#rexport").onclick = () => A.download("/api/admin/reports/" + kind + "/export.xlsx?" + A.qs(params()));
        filters();
        await run();
    };
    /* ================================= FEEDBACK ================================= */
    A.sections.feedback = async (c) => {
        const st = { q: "", status: "", course: "", page: 1 };
        c.innerHTML = '<div class="toolbar"><input class="grow" id="q" type="search" placeholder="Search comments or student names…"><select id="status">' + A.options([5, 4, 3, 2, 1].map((n) => ({ value: n, label: n + " ★" })), "", "Any rating") + '</select><select id="course">' + A.options(A.meta.courses, "", "All courses") + '</select><button class="btn secondary" id="export">⬇ Export Excel</button></div><div class="row" id="avg" style="margin-bottom:12px"></div><div id="list"></div><div class="pager" id="pager"></div>';
        const load = async () => {
            const d = await Q.api("/api/admin/feedback?" + A.qs(st));
            $("#avg").innerHTML = '<span class="badge warm">' + d.count + " responses</span>" + (d.average ? '<span class="badge ok">Average ' + d.average + " ★</span>" : "");
            $("#list").innerHTML = d.feedback.length ? d.feedback.map((f) => '<article class="card" style="margin-bottom:10px"><div class="row between"><div><a href="/admin/users/' + f.user_id + '"><strong>' + esc(f.name) + '</strong></a> <span class="muted small">' + esc(f.course) + " · " + esc(f.institute) + '</span></div><div><span class="stars">' + "★".repeat(f.rating || 0) + "☆".repeat(5 - (f.rating || 0)) + '</span> <span class="small muted">' + Q.fmtDate(f.submitted_at, true) + "</span></div></div>" + (f.ease || f.question_quality || f.recommend != null || f.time_limit || f.features ? '<p class="small" style="margin:8px 0 0">' + [["Ease", f.ease && f.ease + "/5"], ["Questions", f.question_quality && f.question_quality + "/5"], ["Time limit", f.time_limit], ["Recommend", f.recommend != null ? f.recommend + "/10" : ""], ["Used", f.features]].filter((x) => x[1]).map((x) => '<span class="badge">' + x[0] + ": " + esc(x[1]) + "</span>").join(" ") + "</p>" : "") + [["Liked", f.liked], ["Problems", f.problems], ["Suggestions", f.suggestions], ["Comments", f.comments]].filter((x) => x[1]).map((x) => '<p style="margin:8px 0 0"><strong>' + x[0] + ":</strong> " + esc(x[1]) + "</p>").join("") + "</article>").join("") : '<div class="card empty-state"><div class="big">💬</div>No feedback matches.</div>';
            A.pager($("#pager"), d, (p) => { st.page = p; load(); });
        };
        $("#q").oninput = Q.debounce(() => { st.q = $("#q").value; st.page = 1; load(); });
        ["status", "course"].forEach((k) => ($("#" + k).onchange = () => { st[k] = $("#" + k).value; st.page = 1; load(); }));
        $("#export").onclick = () => A.download("/api/admin/export/feedback.xlsx?" + A.qs({ q: st.q, status: st.status, course: st.course }));
        await load();
    };
})();
