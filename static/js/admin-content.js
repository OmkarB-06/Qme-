/* Admin: Levels, Question Bank, Mock Tests, Notifications. */
(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc, A = window.Admin;
    const sel = (id, label, optionsHtml) => '<div class="field"><label for="' + id + '">' + label + '</label><select id="' + id + '">' + optionsHtml + "</select></div>";
    /* ================================ LEVELS ================================ */
    A.sections.levels = async (c) => {
        const st = { q: "", status: "", difficulty: "", sort: "number", dir: "asc", page: 1 };
        $("#top-actions").innerHTML = '<button class="btn primary" id="new-level">+ New level</button>';
        c.innerHTML = '<div id="counts" class="chips" style="margin-bottom:12px"></div><div class="toolbar"><input class="grow" id="q" type="search" placeholder="Search by level number or name…" aria-label="Search levels"><select id="status" aria-label="Status">' + A.options([{ value: "published", label: "Published" }, { value: "draft", label: "Draft" }, { value: "unpublished", label: "Unpublished" }], "", "All statuses") + '</select><select id="difficulty" aria-label="Difficulty">' + A.options(A.meta.difficulties, "", "All difficulties") + '</select><select id="sort" aria-label="Sort by">' + A.options([["number", "Sort: level number"], ["name", "Sort: name"], ["status", "Sort: status"], ["difficulty", "Sort: difficulty"], ["question_count", "Sort: questions"], ["time_limit_minutes", "Sort: time limit"], ["updated_at", "Sort: last updated"]].map(([value, label]) => ({ value, label })), "number") + '</select><button class="btn ghost" id="dir" title="Toggle sort direction">↑ Asc</button></div>' +
            '<div class="table-wrap"><table><thead><tr><th>#</th><th style="min-width:240px">Name</th><th>Difficulty</th><th class="num">Questions</th><th class="num">Time</th><th class="num">Pass</th><th style="min-width:150px">Question pool</th><th>Status</th><th>Students</th><th></th></tr></thead><tbody id="rows"></tbody></table></div><div class="pager" id="pager"></div>';
        const load = async () => {
            const d = await Q.api("/api/admin/levels?" + A.qs(st));
            $("#counts").innerHTML = '<span class="badge ok">Published ' + d.counts.published + '</span><span class="badge gray">Draft ' + d.counts.draft + '</span><span class="badge bad">Unpublished ' + d.counts.unpublished + "</span>";
            $("#rows").innerHTML = d.levels.length ? d.levels.map((l) => '<tr><td><strong>' + l.number + "</strong></td><td>" + esc(l.name) + '<div class="small muted">' + esc(l.description || "").slice(0, 70) + '</div></td><td><span class="badge">' + esc(l.difficulty) + '</span></td><td class="num">' + l.question_count + '</td><td class="num" style="white-space:nowrap">' + l.time_limit_minutes + ' min</td><td class="num">' + l.passing_percent + "%</td><td>" + (l.ready ? '<span class="badge ok" title="Questions assigned to this level, plus shared questions of the same difficulty used to top up">' + l.assigned_questions + " own · " + l.pool_capacity + " usable</span>" : '<span class="badge bad">Only ' + l.pool_capacity + " usable</span>") + (l.matches_standard_rule ? "" : ' <span class="badge warm" title="Differs from the standard rule (' + l.standard_rule.question_count + " Qs / " + l.standard_rule.time_limit_minutes + ' min)">custom</span>') + "</td><td>" + A.statusBadge(l.status) + (l.available ? "" : ' <span class="badge gray">paused</span>') + '</td><td class="small">' + (l.status === "published" ? "Visible" : "Hidden") + '</td><td style="white-space:nowrap"><button class="btn sm ghost" data-e="' + l.number + '">Edit</button> ' + (l.status === "published" ? '<button class="btn sm danger" data-s="unpublished" data-n="' + l.number + '">Unpublish</button>' : '<button class="btn sm primary" data-s="published" data-n="' + l.number + '">Publish</button>') + (l.status === "published" ? ' <button class="btn sm ghost" data-s="draft" data-n="' + l.number + '">Draft</button>' : "") + "</td></tr>").join("") : '<tr><td colspan="10"><div class="empty-state"><div class="big">🧩</div>No levels match. Adjust the search or filters.</div></td></tr>';
            A.pager($("#pager"), d, (p) => { st.page = p; load(); });
            const byNum = Object.fromEntries(d.levels.map((l) => [l.number, l]));
            Q.$$("[data-e]", c).forEach((b) => (b.onclick = () => levelForm(byNum[b.dataset.e])));
            Q.$$("[data-s]", c).forEach((b) => (b.onclick = async () => { try {
                await Q.api("/api/admin/levels/" + b.dataset.n + "/status", { method: "POST", body: { status: b.dataset.s } });
                Q.toast("Level " + b.dataset.n + " → " + b.dataset.s);
                load();
            }
            catch (e) {
                Q.toast(e.message, "error");
            } }));
        };
        const std = (n) => (n <= 10 ? { question_count: 15, time_limit_minutes: 15 } : { question_count: 30, time_limit_minutes: 30 });
        function levelForm(l) {
            const isNew = !l;
            l = l || { number: "", name: "", description: "", difficulty: "Medium", question_count: 15, time_limit_minutes: 15, passing_percent: 40, available: true };
            const m = Q.modal("<h3>" + (isNew ? "New level" : "Edit level " + l.number) + '</h3>' + (isNew ? '<div class="alert info">New levels are saved as <strong>Draft</strong> and are invisible to students until you publish them.</div>' : "") + '<div class="alert hidden"></div><div class="form-grid">' +
                A.field("lf-number", "Level number *", "number", l.number, 'min="1" max="500"' + (isNew ? "" : " disabled")) + A.field("lf-name", "Name *", "text", l.name, 'maxlength="80"') +
                '<div class="field wide"><label for="lf-desc">Description</label><textarea id="lf-desc" maxlength="500">' + esc(l.description) + "</textarea></div>" + sel("lf-diff", "Difficulty", A.options(A.meta.difficulties, l.difficulty)) + A.field("lf-pass", "Pass mark (%)", "number", l.passing_percent, 'min="1" max="100"') +
                A.field("lf-qc", "Questions per test", "number", l.question_count, 'min="1" max="200"', 'Standard: 15 for levels 1–10, 30 from level 11') + A.field("lf-time", "Time limit (minutes)", "number", l.time_limit_minutes, 'min="1" max="300"', "Standard: 15 for levels 1–10, 30 from level 11") +
                '<label class="check wide field"><input type="checkbox" id="lf-avail"' + (l.available ? " checked" : "") + "><span>Available to attempt (untick to pause a published level without unpublishing)</span></label></div>" +
                '<div class="modal-actions"><button class="btn ghost" id="lf-std" type="button">Apply standard rule</button><button class="btn ghost" id="lf-cancel" type="button">Cancel</button><button class="btn primary" id="lf-save">' + (isNew ? "Save as draft" : "Save changes") + "</button></div>");
            $("#lf-cancel", m).onclick = () => m.close();
            const applyStd = () => { const n = +$("#lf-number", m).value || l.number; const s = std(n); $("#lf-qc", m).value = s.question_count; $("#lf-time", m).value = s.time_limit_minutes; };
            $("#lf-std", m).onclick = applyStd;
            if (isNew)
                $("#lf-number", m).oninput = applyStd;
            $("#lf-save", m).onclick = async () => {
                const body = { name: $("#lf-name", m).value, description: $("#lf-desc", m).value, difficulty: $("#lf-diff", m).value, question_count: $("#lf-qc", m).value, time_limit_minutes: $("#lf-time", m).value, passing_percent: $("#lf-pass", m).value, available: $("#lf-avail", m).checked };
                try {
                    if (isNew)
                        await Q.api("/api/admin/levels", { method: "POST", body: { ...body, number: $("#lf-number", m).value } });
                    else
                        await Q.api("/api/admin/levels/" + l.number, { method: "PUT", body });
                    m.close();
                    Q.toast(isNew ? "Level saved as draft." : "Level updated.");
                    load();
                }
                catch (e) {
                    Q.alertBox(A.errBox(m), e.message);
                }
            };
        }
        $("#new-level").onclick = () => levelForm(null);
        $("#q").oninput = Q.debounce(() => { st.q = $("#q").value; st.page = 1; load(); });
        ["status", "difficulty", "sort"].forEach((k) => ($("#" + k).onchange = () => { st[k] = $("#" + k).value; st.page = 1; load(); }));
        $("#dir").onclick = () => { st.dir = st.dir === "asc" ? "desc" : "asc"; $("#dir").textContent = st.dir === "asc" ? "↑ Asc" : "↓ Desc"; load(); };
        await load();
    };
    /* ============================== QUESTION BANK ============================== */
    A.sections.questions = async (c) => {
        const st = { q: "", category: "", difficulty: "", level: "", status: "", page: 1 };
        $("#top-actions").innerHTML = '<a class="btn warm" href="/api/admin/questions/demo-pdf">⬇ Demo PDF (20 questions)</a><button class="btn secondary" id="import">⬆ Import</button><button class="btn primary" id="new-q">+ New question</button>';
        c.innerHTML = '<details class="card warm" style="margin-bottom:14px"><summary style="cursor:pointer;font-weight:750">How to prepare and import questions</summary><ol class="small" style="margin:10px 0 0;padding-left:20px"><li>Download the <a href="/api/admin/questions/template.csv">CSV template</a>, or the <a href="/api/admin/questions/demo-pdf">Demo PDF</a> to see 20 finished examples.</li><li>One question per row. Required columns: <code>Question</code>, <code>Option A</code>, <code>Option B</code>, <code>Correct</code> (A–D), <code>Category</code>, <code>Difficulty</code> (Easy / Medium / Hard). Optional: <code>Option C</code>, <code>Option D</code>, <code>Topic</code>, <code>Level</code>, <code>Explanation</code>, <code>Code</code>.</li><li>Use 2–4 distinct options. <code>Level</code> attaches a question to a level; leave it empty to add the question to the general pool.</li><li>Choose <strong>Import</strong>, tick “Check only” first to validate, then import. Duplicates and invalid rows are listed with their row numbers. Existing questions are never overwritten or deleted.</li></ol></details>' +
            '<div id="sum" class="chips" style="margin-bottom:12px"></div><div class="toolbar"><input class="grow" id="q" type="search" placeholder="Search question text, topic or category…"><select id="category">' + A.options(A.meta.question_categories, "", "All categories") + '</select><select id="difficulty">' + A.options(["Easy", "Medium", "Hard"], "", "All difficulties") + '</select><input id="level" type="number" min="1" placeholder="Level" style="width:100px;min-width:100px"><select id="status">' + A.options([{ value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }, { value: "review", label: "Needs review" }], "", "Any status") + "</select></div>" +
            '<div class="table-wrap"><table><thead><tr><th>ID</th><th>Level</th><th>Category · topic</th><th>Difficulty</th><th>Question</th><th>Status</th><th></th></tr></thead><tbody id="rows"></tbody></table></div><div class="pager" id="pager"></div>';
        let cache = {};
        const load = async () => {
            const d = await Q.api("/api/admin/questions?" + A.qs(st));
            cache = Object.fromEntries(d.questions.map((x) => [x.id, x]));
            $("#sum").innerHTML = '<span class="badge">Total ' + d.summary.total + '</span><span class="badge ok">Active ' + d.summary.active + "</span>" + (d.summary.needs_review ? '<span class="badge warm">Needs review ' + d.summary.needs_review + "</span>" : "");
            $("#rows").innerHTML = d.questions.length ? d.questions.map((x) => "<tr><td>" + x.id + "</td><td>" + (x.level || "—") + "</td><td>" + esc(x.category) + '<div class="small muted">' + esc(x.topic || "") + '</div></td><td><span class="badge">' + esc(x.difficulty) + '</span></td><td style="max-width:420px">' + esc((x.qtext || "").slice(0, 140)) + (x.needs_review ? '<div class="small" style="color:var(--q-warn)">⚠ Older record without answer options — edit it to add options and activate.</div>' : "") + "</td><td>" + (x.active ? '<span class="badge ok">Active</span>' : '<span class="badge gray">Inactive</span>') + '</td><td style="white-space:nowrap"><button class="btn sm ghost" data-e="' + x.id + '">Edit</button> <button class="btn sm ghost" data-t="' + x.id + '">' + (x.active ? "Deactivate" : "Activate") + "</button></td></tr>").join("") : '<tr><td colspan="7"><div class="empty-state"><div class="big">❓</div>No questions match.</div></td></tr>';
            A.pager($("#pager"), d, (p) => { st.page = p; load(); });
            Q.$$("[data-e]", c).forEach((b) => (b.onclick = () => qForm(cache[b.dataset.e])));
            Q.$$("[data-t]", c).forEach((b) => (b.onclick = async () => { const q = cache[b.dataset.t]; try {
                await Q.api("/api/admin/questions/" + q.id, { method: "PUT", body: { active: !q.active } });
                load();
            }
            catch (e) {
                Q.toast(e.message, "error");
            } }));
        };
        function qForm(q) {
            const isNew = !q;
            q = q || { qtext: "", code: "", opts: ["", "", "", ""], correct_index: 0, category: A.meta.question_categories[0] || "Aptitude", topic: "", difficulty: "Medium", level: "", explanation: "" };
            const opts = (q.opts || []).concat(["", "", "", ""]).slice(0, Math.max(4, (q.opts || []).length));
            const m = Q.modal("<h3>" + (isNew ? "New question" : "Edit question #" + q.id) + '</h3><div class="alert hidden"></div><div class="field"><label for="qf-text">Question *</label><textarea id="qf-text" maxlength="2000">' + esc(q.qtext) + '</textarea></div><div class="field"><label for="qf-code">Code snippet (optional)</label><textarea id="qf-code" maxlength="4000" style="font-family:var(--mono)">' + esc(q.code || "") + '</textarea></div><div class="field"><span class="label">Answer options * — select the correct one</span>' + opts.map((o, i) => '<div class="row" style="margin-bottom:6px;flex-wrap:nowrap"><input type="radio" name="qf-c" value="' + i + '"' + (q.correct_index === i ? " checked" : "") + ' aria-label="Option ' + "ABCDEF"[i] + ' is correct" style="width:auto"><input class="qf-o" maxlength="300" value="' + esc(o) + '" placeholder="Option ' + "ABCDEF"[i] + '"></div>').join("") + '</div><div class="form-grid"><div class="field"><label for="qf-cat">Category *</label><input id="qf-cat" list="cats" value="' + esc(q.category) + '" maxlength="60"><datalist id="cats">' + A.meta.question_categories.map((x) => '<option value="' + esc(x) + '">').join("") + "</datalist></div>" + A.field("qf-topic", "Topic", "text", q.topic, 'maxlength="80"') + sel("qf-diff", "Difficulty", A.options(["Easy", "Medium", "Hard"], q.difficulty)) + A.field("qf-level", "Level (optional)", "number", q.level || "", 'min="1"') + '</div><div class="field"><label for="qf-exp">Explanation</label><textarea id="qf-exp" maxlength="2000">' + esc(q.explanation || "") + '</textarea></div><div class="modal-actions"><button class="btn ghost" id="qf-x">Cancel</button><button class="btn primary" id="qf-s">Save question</button></div>', { wide: true });
            $("#qf-x", m).onclick = () => m.close();
            $("#qf-s", m).onclick = async () => {
                const raw = Q.$$(".qf-o", m).map((i) => i.value.trim()), chosenRaw = +(Q.$('input[name="qf-c"]:checked', m) || { value: 0 }).value;
                const kept = raw.map((v, i) => ({ v, i })).filter((x) => x.v), correct = kept.findIndex((x) => x.i === chosenRaw);
                if (correct < 0)
                    return Q.alertBox(A.errBox(m), "The option marked correct is empty. Fill it in or select another.");
                const body = { qtext: $("#qf-text", m).value, code: $("#qf-code", m).value, opts: kept.map((x) => x.v), correct_index: correct, category: $("#qf-cat", m).value, topic: $("#qf-topic", m).value, difficulty: $("#qf-diff", m).value, level: $("#qf-level", m).value, explanation: $("#qf-exp", m).value };
                try {
                    if (isNew)
                        await Q.api("/api/admin/questions", { method: "POST", body });
                    else
                        await Q.api("/api/admin/questions/" + q.id, { method: "PUT", body });
                    m.close();
                    Q.toast("Question saved.");
                    load();
                }
                catch (e) {
                    Q.alertBox(A.errBox(m), e.message);
                }
            };
        }
        $("#new-q").onclick = () => qForm(null);
        $("#import").onclick = () => {
            const m = Q.modal('<h3>Import questions</h3><p class="muted small">CSV or Excel (.xlsx), up to 1 MB / 2000 rows. See the instructions above for the columns.</p><div id="imp-out" class="alert hidden"></div><div class="field"><label for="imp-file">File</label><input id="imp-file" type="file" accept=".csv,.xlsx"></div><label class="check"><input type="checkbox" id="imp-dry" checked><span>Check only (do not import yet)</span></label><label class="check"><input type="checkbox" id="imp-skip"><span>Skip invalid rows and import the valid ones</span></label><div id="imp-errs" class="small" style="max-height:200px;overflow:auto;margin-top:10px"></div><div class="modal-actions"><a class="btn ghost" href="/api/admin/questions/template.csv">Download template</a><button class="btn ghost" id="imp-x">Close</button><button class="btn primary" id="imp-go">Run</button></div>');
            $("#imp-x", m).onclick = () => m.close();
            $("#imp-go", m).onclick = async () => {
                const f = $("#imp-file", m).files[0];
                if (!f)
                    return Q.alertBox($("#imp-out", m), "Choose a file first.");
                const fd = new FormData();
                fd.append("file", f);
                fd.append("dry_run", $("#imp-dry", m).checked ? "1" : "0");
                fd.append("skip_invalid", $("#imp-skip", m).checked ? "1" : "0");
                Q.busy($("#imp-go", m), true, "Working…");
                try {
                    const r = await Q.api("/api/admin/questions/import", { method: "POST", form: fd });
                    Q.alertBox($("#imp-out", m), r.message + (r.errors.length ? " " + r.errors.length + " row(s) had problems." : ""), r.errors.length ? "warn" : "success");
                    $("#imp-errs", m).innerHTML = r.errors.map((e) => "<div>Row " + e.row + ": " + esc(e.error) + "</div>").join("");
                    if (!r.dry_run && r.imported)
                        load();
                }
                catch (e) {
                    Q.alertBox($("#imp-out", m), e.message);
                    if (e.data && e.data.errors)
                        $("#imp-errs", m).innerHTML = e.data.errors.map((x) => "<div>Row " + x.row + ": " + esc(x.error) + "</div>").join("");
                }
                Q.busy($("#imp-go", m), false);
            };
        };
        $("#q").oninput = Q.debounce(() => { st.q = $("#q").value; st.page = 1; load(); });
        ["category", "difficulty", "status"].forEach((k) => ($("#" + k).onchange = () => { st[k] = $("#" + k).value; st.page = 1; load(); }));
        $("#level").oninput = Q.debounce(() => { st.level = $("#level").value; st.page = 1; load(); });
        await load();
    };
    /* ================================ MOCK TESTS ================================ */
    A.sections.mocks = async (c) => {
        const st = { q: "", status: "", page: 1 };
        $("#top-actions").innerHTML = '<button class="btn primary" id="new-mock">+ New mock test</button>';
        c.innerHTML = '<div class="toolbar"><input class="grow" id="q" type="search" placeholder="Search tests by name…"><select id="status">' + A.options([{ value: "published", label: "Published" }, { value: "draft", label: "Draft" }, { value: "unpublished", label: "Unpublished" }], "", "All statuses") + '</select></div><div class="table-wrap"><table><thead><tr><th>Test</th><th>Difficulty</th><th class="num">Questions</th><th class="num">Duration</th><th class="num">Marks</th><th>Audience</th><th>Question pool</th><th class="num">Attempts</th><th>Status</th><th></th></tr></thead><tbody id="rows"></tbody></table></div><div class="pager" id="pager"></div>';
        let cache = {};
        const dt = (v) => (v ? v.slice(0, 16) : "");
        const load = async () => {
            const d = await Q.api("/api/admin/mock-tests?" + A.qs(st));
            cache = Object.fromEntries(d.tests.map((t) => [t.id, t]));
            $("#rows").innerHTML = d.tests.length ? d.tests.map((t) => "<tr><td><strong>" + esc(t.name) + '</strong><div class="small muted">' + esc((t.description || "").slice(0, 70)) + '</div></td><td><span class="badge">' + esc(t.difficulty) + '</span></td><td class="num">' + t.question_count + '</td><td class="num">' + t.duration_minutes + ' min</td><td class="num">' + t.total_marks + (t.negative_marks ? '<div class="small muted">−' + t.negative_marks + "/wrong</div>" : "") + '</td><td class="small">' + (t.courses.length ? esc(t.courses.join(", ")) : "All courses") + (t.student_categories.length ? "<br>" + esc(t.student_categories.join(", ")) : "") + "</td><td>" + (t.ready ? '<span class="badge ok">' + t.pool_size + " usable</span>" : '<span class="badge bad">Only ' + t.pool_size + "</span>") + '</td><td class="num">' + t.attempts + "</td><td>" + A.statusBadge(t.status) + '</td><td style="white-space:nowrap"><button class="btn sm ghost" data-e="' + t.id + '">Edit</button> ' + (t.status === "published" ? '<button class="btn sm danger" data-s="unpublished" data-i="' + t.id + '">Unpublish</button>' : '<button class="btn sm primary" data-s="published" data-i="' + t.id + '">Publish</button>') + "</td></tr>").join("") : '<tr><td colspan="10"><div class="empty-state"><div class="big">📝</div>No mock tests yet. Create one to get started.</div></td></tr>';
            A.pager($("#pager"), d, (p) => { st.page = p; load(); });
            Q.$$("[data-e]", c).forEach((b) => (b.onclick = () => form(cache[b.dataset.e])));
            Q.$$("[data-s]", c).forEach((b) => (b.onclick = async () => { try {
                const r = await Q.api("/api/admin/mock-tests/" + b.dataset.i + "/status", { method: "POST", body: { status: b.dataset.s } });
                Q.toast(b.dataset.s === "published" ? "Published. " + r.notified + " student(s) notified." : "Test " + b.dataset.s + ".");
                load();
            }
            catch (e) {
                Q.toast(e.message, "error");
            } }));
        };
        function form(t) {
            const isNew = !t;
            t = t || { name: "", description: "", difficulty: "Mixed", question_count: 20, duration_minutes: 30, marks_per_question: 1, negative_marks: 0, passing_percent: 40, question_categories: [], courses: [], student_categories: [], available_from: "", available_until: "" };
            const m = Q.modal("<h3>" + (isNew ? "New mock test" : "Edit mock test") + "</h3>" + (isNew ? '<div class="alert info">Saved as <strong>Draft</strong>. Publishing notifies only the students it applies to.</div>' : t.status === "published" ? '<div class="alert warn">This test is published. Saving important changes (duration, questions, marks, name, availability) notifies the relevant students once.</div>' : "") + '<div class="alert hidden"></div><div class="form-grid">' +
                '<div class="field wide"><label for="mf-name">Test name *</label><input id="mf-name" maxlength="120" value="' + esc(t.name) + '"></div><div class="field wide"><label for="mf-desc">Description</label><textarea id="mf-desc" maxlength="1000">' + esc(t.description) + "</textarea></div>" +
                sel("mf-diff", "Difficulty", A.options(A.meta.difficulties, t.difficulty)) + A.field("mf-qc", "Number of questions", "number", t.question_count, 'min="1" max="200"') + A.field("mf-dur", "Duration (minutes)", "number", t.duration_minutes, 'min="1" max="300"') + A.field("mf-marks", "Marks per question", "number", t.marks_per_question, 'min="0.25" max="10" step="0.25"') + A.field("mf-neg", "Negative marks per wrong answer", "number", t.negative_marks, 'min="0" max="10" step="0.25"') + A.field("mf-pass", "Pass mark (%)", "number", t.passing_percent, 'min="1" max="100"') +
                A.field("mf-from", "Available from", "datetime-local", dt(t.available_from), "", "Optional") + A.field("mf-until", "Available until", "datetime-local", dt(t.available_until), "", "Optional") + "</div>" +
                '<fieldset><legend>Question categories</legend><div class="perm-grid">' + A.checks("mf-cat", A.meta.question_categories, t.question_categories) + '</div><p class="hint">None ticked = questions from every category.</p></fieldset><fieldset><legend>Who should see and be notified? (empty = everyone)</legend><div class="perm-grid">' + A.checks("mf-course", A.meta.courses, t.courses) + '</div><hr style="border:0;border-top:1px solid var(--q-line-2)"><div class="perm-grid">' + A.checks("mf-scat", A.meta.student_categories, t.student_categories) + '</div></fieldset><div class="modal-actions"><button class="btn ghost" id="mf-x">Cancel</button><button class="btn primary" id="mf-s">' + (isNew ? "Save as draft" : "Save changes") + "</button></div>", { wide: true });
            $("#mf-x", m).onclick = () => m.close();
            $("#mf-s", m).onclick = async () => {
                const body = { name: $("#mf-name", m).value, description: $("#mf-desc", m).value, difficulty: $("#mf-diff", m).value, question_count: $("#mf-qc", m).value, duration_minutes: $("#mf-dur", m).value, marks_per_question: $("#mf-marks", m).value, negative_marks: $("#mf-neg", m).value, passing_percent: $("#mf-pass", m).value, available_from: $("#mf-from", m).value, available_until: $("#mf-until", m).value, question_categories: A.checked(m, "mf-cat"), courses: A.checked(m, "mf-course"), student_categories: A.checked(m, "mf-scat") };
                try {
                    const r = isNew ? await Q.api("/api/admin/mock-tests", { method: "POST", body }) : await Q.api("/api/admin/mock-tests/" + t.id, { method: "PUT", body });
                    m.close();
                    Q.toast(r.notified ? "Saved. " + r.notified + " student(s) notified of the change." : "Mock test saved.");
                    load();
                }
                catch (e) {
                    Q.alertBox(A.errBox(m), e.message);
                }
            };
        }
        $("#new-mock").onclick = () => form(null);
        $("#q").oninput = Q.debounce(() => { st.q = $("#q").value; st.page = 1; load(); });
        $("#status").onchange = () => { st.status = $("#status").value; st.page = 1; load(); };
        await load();
    };
    /* ============================== NOTIFICATIONS ============================== */
    A.sections.notifications = async (c) => {
        let page = 1;
        $("#top-actions").innerHTML = '<button class="btn primary" id="new-n">+ New announcement</button>';
        c.innerHTML = '<p class="muted small">One shared store: what students see in their Notifications panel is exactly what is listed here, and read counts update live.</p><div class="table-wrap"><table><thead><tr><th>Notification</th><th>Type</th><th>Audience</th><th class="num">Recipients</th><th>Read</th><th>Sent</th><th>Status</th><th></th></tr></thead><tbody id="rows"></tbody></table></div><div class="pager" id="pager"></div>';
        const load = async () => {
            const d = await Q.api("/api/admin/notifications?page=" + page);
            $("#rows").innerHTML = d.notifications.length ? d.notifications.map((n) => "<tr><td><strong>" + esc(n.title) + '</strong><div class="small muted">' + esc((n.body || "").slice(0, 110)) + "</div></td><td><span class=\"badge\">" + esc((n.kind || "").replace(/_/g, " ")) + "</span></td><td class=\"small\">" + (n.audience && n.audience.type === "all" ? "Everyone" : esc([].concat((n.audience || {}).courses || [], (n.audience || {}).student_categories || []).join(", ") || "Targeted")) + '</td><td class="num">' + n.recipients + '</td><td style="min-width:120px"><div class="bar-track"><i style="width:' + (n.recipients ? Math.round((n.read_count / n.recipients) * 100) : 0) + '%"></i></div><span class="small muted">' + n.read_count + " / " + n.recipients + "</span></td><td>" + Q.fmtDate(n.created_at, true) + "</td><td>" + A.statusBadge(n.status) + "</td><td>" + (n.status === "published" ? '<button class="btn sm ghost" data-w="' + n.id + '">Withdraw</button>' : "") + "</td></tr>").join("") : '<tr><td colspan="8"><div class="empty-state"><div class="big">🔔</div>No notifications yet.</div></td></tr>';
            A.pager($("#pager"), d, (p) => { page = p; load(); });
            Q.$$("[data-w]", c).forEach((b) => (b.onclick = async () => { if (!(await Q.confirm("Withdraw this notification? Students will no longer see it (history is kept).", { ok: "Withdraw", danger: true })))
                return; await Q.api("/api/admin/notifications/" + b.dataset.w, { method: "DELETE" }); load(); }));
        };
        $("#new-n").onclick = () => {
            const m = Q.modal('<h3>New announcement</h3><div class="alert hidden"></div>' + A.field("nn-title", "Title *", "text", "", 'maxlength="160"') + A.field("nn-body", "Message", "textarea", "", 'maxlength="2000"') + '<fieldset><legend>Audience (empty = every active student)</legend><div class="perm-grid">' + A.checks("nn-course", A.meta.courses) + '</div><hr style="border:0;border-top:1px solid var(--q-line-2)"><div class="perm-grid">' + A.checks("nn-scat", A.meta.student_categories) + '</div></fieldset><div class="modal-actions"><button class="btn ghost" id="nn-x">Cancel</button><button class="btn primary" id="nn-s">Send</button></div>');
            $("#nn-x", m).onclick = () => m.close();
            $("#nn-s", m).onclick = async () => { try {
                await Q.api("/api/admin/notifications", { method: "POST", body: { title: $("#nn-title", m).value, body: $("#nn-body", m).value, courses: A.checked(m, "nn-course"), student_categories: A.checked(m, "nn-scat") } });
                m.close();
                Q.toast("Notification sent.");
                load();
            }
            catch (e) {
                Q.alertBox(A.errBox(m), e.message);
            } };
        };
        await load();
    };
})();
