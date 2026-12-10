(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc;
    Q.bootStudent();
    let data = null, filter = "all";
    async function load() {
        try {
            let id = new URLSearchParams(location.search).get("attempt");
            if (!id)
                id = (await Q.api("/api/attempts/latest-result")).id;
            data = await Q.api("/api/attempts/" + id + "/result");
        }
        catch (e) {
            $("#loading").classList.add("hidden");
            $("#error").classList.remove("hidden");
            $("#error").innerHTML = '<h3>No result to show</h3><p class="muted">' + esc(e.message) + '</p><a class="btn primary" href="/trail">Go to Level Trail</a>';
            return;
        }
        const r = data.result;
        $("#loading").classList.add("hidden");
        $("#result").classList.remove("hidden");
        $("#grade").textContent = r.grade;
        $("#grade").classList.toggle("fail", !r.passed);
        $("#title").textContent = data.title;
        document.title = data.title + " result · Question Me";
        $("#verdict").textContent = (r.passed ? "🎉 Passed — " : "Not passed yet — ") + Q.pct(r.percent) + " (pass mark " + data.config.passing_percent + "%)" + (data.auto_submitted ? " · submitted automatically when time ended" : "");
        $("#stats").innerHTML = [["Score", r.marks + " / " + r.total_marks, "accent"], ["Correct", r.correct, ""], ["Incorrect", r.incorrect, "accent2"], ["Unanswered", r.unattempted, ""]].map(([l, v, c]) => '<div class="stat ' + c + '"><div class="label">' + l + '</div><div class="value">' + v + "</div></div>").join("");
        const act = [];
        if (data.kind === "level") {
            act.push('<a class="btn warm" href="/test?level=' + data.level + '">Retake level ' + data.level + "</a>");
            if (data.next_level)
                act.push('<a class="btn primary" href="/test?level=' + data.next_level + '">Next: level ' + data.next_level + " →</a>");
            act.push('<a class="btn ghost" href="/trail">Level Trail</a>');
        }
        else
            act.push('<a class="btn warm" href="/test?mock=' + data.ref + '">Retake test</a><a class="btn primary" href="/mock-tests">Mock tests</a>');
        act.push('<a class="btn ghost" href="/progress">My progress</a><a class="btn ghost" href="/feedback?from=' + encodeURIComponent(location.pathname + location.search) + '">Give feedback</a>');
        $("#actions").innerHTML = act.join("");
        draw();
    }
    function draw() {
        const items = data.review.map((q, i) => ({ q, i, st: q.chosen == null ? "skipped" : q.chosen === q.correct_index ? "right" : "wrong" })).filter((x) => filter === "all" || x.st === filter);
        $("#review").innerHTML = items.length ? items.map(({ q, i, st }) => '<article class="review-item"><div class="row between"><strong>Question ' + (i + 1) + '</strong><span class="badge ' + (st === "right" ? "ok" : st === "wrong" ? "bad" : "gray") + '">' + (st === "right" ? "Correct" : st === "wrong" ? "Incorrect" : "Unanswered") + '</span></div><div class="qtext">' + esc(q.qtext) + "</div>" + (q.code ? '<pre class="code">' + esc(q.code) + "</pre>" : "") +
            q.opts.map((o, k) => '<div class="opt static ' + (k === q.correct_index ? "right" : k === q.chosen ? "wrong" : "") + '"><span class="letter">' + "ABCDEF"[k] + '</span><span class="otext">' + esc(o) + "</span>" + (k === q.correct_index ? '<span class="badge ok" style="margin-left:auto">Correct answer</span>' : k === q.chosen ? '<span class="badge bad" style="margin-left:auto">Your answer</span>' : "") + "</div>").join("") +
            (q.explanation ? '<div class="explain"><strong>Explanation.</strong> ' + esc(q.explanation) + "</div>" : "") + "</article>").join("") : '<div class="empty-state">Nothing in this view.</div>';
    }
    $("#rf").addEventListener("click", (e) => { const b = e.target.closest("[data-f]"); if (!b)
        return; filter = b.dataset.f; Q.$$("#rf .chip").forEach((c) => c.classList.toggle("active", c === b)); draw(); });
    load();
})();
