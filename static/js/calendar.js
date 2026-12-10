(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc;
    Q.bootStudent();
    let history = [], cur = new Date();
    cur.setDate(1);
    const key = (y, m, d) => y + "-" + String(m + 1).padStart(2, "0") + "-" + String(d).padStart(2, "0");
    function draw() {
        const y = cur.getFullYear(), m = cur.getMonth(), first = cur.getDay(), days = new Date(y, m + 1, 0).getDate(), by = {};
        history.forEach((r) => (by[r.date] = (by[r.date] || []).concat(r)));
        $("#month").textContent = cur.toLocaleString(undefined, { month: "long", year: "numeric" });
        let h = "SMTWTFS".split("").map((d) => '<div class="head">' + d + "</div>").join("") + '<div style="background:none"></div>'.repeat(first), t = new Date();
        for (let d = 1; d <= days; d++) {
            const k = key(y, m, d), c = (by[k] || []).length;
            h += '<button class="' + (c ? "l" + Math.min(3, c) : "") + (t.getFullYear() === y && t.getMonth() === m && t.getDate() === d ? " today" : "") + '" data-k="' + k + '" style="border:0;font:inherit;cursor:' + (c ? "pointer" : "default") + '" aria-label="' + d + ", " + c + ' tests">' + d + "</button>";
        }
        $("#grid").innerHTML = h;
        $("#grid").onclick = (e) => { const b = e.target.closest("[data-k]"); if (!b || !by[b.dataset.k])
            return; $("#day-title").textContent = Q.fmtDate(b.dataset.k); $("#day-list").innerHTML = by[b.dataset.k].map((r) => '<div class="review-item" style="margin:0 0 8px"><strong>' + esc(r.title) + "</strong><div class=\"small\">" + Q.pct(r.percent) + " · grade " + esc(r.grade) + " · " + (r.passed ? "passed" : "not passed") + "</div>" + (r.attempt_id ? '<a class="small" href="/result?attempt=' + r.attempt_id + '">Review</a>' : "") + "</div>").join(""); };
    }
    $("#prev").onclick = () => { cur.setMonth(cur.getMonth() - 1); draw(); };
    $("#next").onclick = () => { cur.setMonth(cur.getMonth() + 1); draw(); };
    Q.api("/api/history").then((d) => { history = d.history; draw(); }).catch((e) => Q.toast(e.message, "error"));
})();
