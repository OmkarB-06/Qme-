/* Test screen. The server owns the question order, the timer deadline and the scoring;
   this script only displays questions, saves each answer and asks the server to submit. */
(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc, root = $("#test-root");
    const state = { a: null, i: 0, answers: {}, offset: 0, deadline: 0, submitting: false, pending: Promise.resolve(), timer: null };
    Q.bootStudent();
    function fail(message, extra) {
        $("#loading").classList.add("hidden");
        const e = $("#error");
        e.classList.remove("hidden");
        e.innerHTML = '<h3>We couldn\'t start this test</h3><p class="muted">' + esc(message) + '</p><div class="row"><a class="btn primary" href="/trail">Level Trail</a><a class="btn ghost" href="/mock-tests">Mock tests</a>' + (extra || "") + "</div>";
    }
    async function start() {
        const kind = root.dataset.kind, ref = +root.dataset.ref;
        try {
            const a = await Q.api("/api/attempts", { method: "POST", body: { kind, ref } });
            state.a = a;
            state.answers = Object.assign({}, a.answers);
            state.i = Math.min(a.current_index || 0, a.questions.length - 1);
            state.offset = new Date(a.server_now).getTime() - Date.now();
            state.deadline = new Date(a.deadline_at).getTime();
            $("#loading").classList.add("hidden");
            $("#test").classList.remove("hidden");
            $("#t-title").textContent = a.title;
            $("#t-sub").textContent = (a.resumed ? "Resumed · " : "") + a.question_count + " questions · " + a.time_limit_minutes + " minutes";
            document.title = a.title + " · Question Me";
            $("#total").textContent = a.questions.length;
            if (a.resumed)
                Q.toast("Welcome back — your earlier answers and question order were restored.");
            buildJump();
            show(state.i);
            tick();
            state.timer = setInterval(tick, 500);
        }
        catch (e) {
            fail(e.message);
        }
    }
    const remaining = () => Math.max(0, Math.round((state.deadline - (Date.now() + state.offset)) / 1000));
    function tick() {
        const s = remaining(), t = $("#timer");
        t.textContent = String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
        t.classList.toggle("low", s <= 60);
        if (s <= 0 && !state.submitting) {
            clearInterval(state.timer);
            submit(true);
        }
    }
    function buildJump() {
        $("#jump").innerHTML = state.a.questions.map((q, i) => '<button class="jbtn" data-i="' + i + '" aria-label="Question ' + (i + 1) + '">' + (i + 1) + "</button>").join("");
    }
    function refreshJump() {
        Q.$$("#jump .jbtn").forEach((b) => { const i = +b.dataset.i; b.classList.toggle("answered", state.answers[i] !== undefined); b.classList.toggle("current", i === state.i); });
        const n = Object.keys(state.answers).length;
        $("#answered").textContent = n;
        $("#bar").style.width = (n / state.a.questions.length) * 100 + "%";
    }
    function show(i) {
        state.i = i;
        const q = state.a.questions[i], n = state.a.questions.length;
        $("#q-count").textContent = "Question " + (i + 1) + " of " + n;
        $("#q-cat").textContent = [q.category, q.difficulty].filter(Boolean).join(" · ");
        $("#q-text").textContent = q.qtext;
        const code = $("#q-code");
        code.classList.toggle("hidden", !q.code);
        code.textContent = q.code || "";
        $("#q-opts").innerHTML = q.opts.map((o, k) => '<button class="opt' + (state.answers[i] === k ? " selected" : "") + '" role="radio" aria-checked="' + (state.answers[i] === k) + '" data-k="' + k + '"><span class="letter">' + "ABCDEF"[k] + '</span><span class="otext">' + esc(o) + "</span></button>").join("");
        $("#prev").disabled = i === 0;
        $("#next").textContent = i === n - 1 ? "Review & submit" : "Next →";
        refreshJump();
        persist({ current_index: i });
    }
    /* answers are queued so they are saved in order; failures are retried and shown to the student */
    function persist(body) {
        if (state.submitting)
            return;
        const saveState = $("#save-state");
        state.pending = state.pending.then(async () => {
            for (let attempt = 0; attempt < 4; attempt++) {
                try {
                    saveState.textContent = "Saving…";
                    await Q.api("/api/attempts/" + state.a.id + "/answer", { method: "PUT", body, noRedirect: true });
                    saveState.textContent = "✓ Saved";
                    return;
                }
                catch (e) {
                    if (e.status === 410 || e.status === 409) {
                        clearInterval(state.timer);
                        location.href = (e.data && e.data.redirect) || "/result?attempt=" + state.a.id;
                        return;
                    }
                    if (e.status === 401) {
                        location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search);
                        return;
                    }
                    saveState.textContent = "⚠ Not saved — retrying…";
                    await new Promise((r) => setTimeout(r, 1200 * (attempt + 1)));
                }
            }
            saveState.textContent = "⚠ Could not save. Check your connection.";
        });
    }
    $("#q-opts").addEventListener("click", (e) => { const b = e.target.closest(".opt"); if (b)
        choose(+b.dataset.k); });
    function choose(k) { state.answers[state.i] = k; Q.$$("#q-opts .opt").forEach((o) => { const on = +o.dataset.k === k; o.classList.toggle("selected", on); o.setAttribute("aria-checked", on); }); refreshJump(); persist({ index: state.i, choice: k, current_index: state.i }); }
    $("#clear").addEventListener("click", () => { if (state.answers[state.i] === undefined)
        return; delete state.answers[state.i]; show(state.i); persist({ index: state.i, choice: null, current_index: state.i }); });
    $("#prev").addEventListener("click", () => state.i > 0 && show(state.i - 1));
    $("#next").addEventListener("click", () => { if (state.i < state.a.questions.length - 1)
        show(state.i + 1);
    else
        confirmSubmit(); });
    $("#jump").addEventListener("click", (e) => { const b = e.target.closest(".jbtn"); if (b)
        show(+b.dataset.i); });
    $("#submit-btn").addEventListener("click", confirmSubmit);
    document.addEventListener("keydown", (e) => {
        if (!state.a || e.target.closest("input,textarea") || document.querySelector(".modal-backdrop"))
            return;
        if (e.key === "ArrowRight" && state.i < state.a.questions.length - 1)
            show(state.i + 1);
        else if (e.key === "ArrowLeft" && state.i > 0)
            show(state.i - 1);
        else {
            const k = "abcdef".indexOf(e.key.toLowerCase());
            const k2 = "123456".indexOf(e.key);
            const idx = k >= 0 ? k : k2;
            if (idx >= 0 && idx < state.a.questions[state.i].opts.length)
                choose(idx);
        }
    });
    async function confirmSubmit() {
        const left = state.a.questions.length - Object.keys(state.answers).length;
        const ok = await Q.confirm(left ? "You still have " + left + " unanswered question" + (left > 1 ? "s" : "") + ". Unanswered questions score zero." : "All questions are answered. Submit your test now?", { title: "Submit test?", ok: "Submit", cancel: "Keep working" });
        if (ok)
            submit(false);
    }
    async function submit(auto) {
        if (state.submitting)
            return;
        state.submitting = true;
        const btn = $("#submit-btn");
        Q.busy(btn, true, auto ? "Time is up — submitting…" : "Submitting…");
        await state.pending.catch(() => { });
        for (let attempt = 0; attempt < 5; attempt++) {
            try {
                const r = await Q.api("/api/attempts/" + state.a.id + "/submit", { method: "POST", noRedirect: true });
                location.href = r.redirect;
                return;
            }
            catch (e) {
                if (e.status === 404)
                    break;
                await new Promise((r) => setTimeout(r, 1000 * (attempt + 1)));
            }
        }
        state.submitting = false;
        Q.busy(btn, false);
        Q.alertBox($("#error"), "");
        Q.toast("We could not submit yet. Your answers are saved — press Submit again.", "error");
        if (!auto)
            return;
        state.timer = setInterval(tick, 3000);
    }
    start();
})();
