/* Student feedback form: animated answer types + "go back to where you came from". */
(function () {
    "use strict";
    const $ = Q.$;
    Q.bootStudent();
    const wrap = $(".fb-wrap");
    /* ---- where to return: ?from=… (set by the page that opened the form), else the referrer, else the dashboard ---- */
    function backUrl() {
        if (wrap.dataset.back)
            return wrap.dataset.back;
        try {
            const r = new URL(document.referrer);
            if (r.origin === location.origin && !/^\/(feedback|login|signup)/.test(r.pathname))
                return r.pathname + r.search;
        }
        catch (e) { /* no referrer */ }
        return "/dashboard";
    }
    const BACK = backUrl();
    Q.$$("#back-top, #skip, #back-now, #back-btn").forEach((a) => a.setAttribute("href", BACK));
    const form = $("#fb-form");
    if (!form)
        return; // "already submitted" view has no form
    const val = {}, features = new Set(), TOTAL = 10;
    function progress() {
        const text = ["liked", "problems", "suggestions", "comments"].filter((k) => $("#" + k).value.trim()).length;
        const n = ["rating", "ease", "question_quality", "time_limit", "recommend"].filter((k) => val[k] !== undefined).length + (features.size ? 1 : 0) + text;
        $("#fb-bar").style.width = (n / TOTAL) * 100 + "%";
        $("#fb-count").textContent = n + " of " + TOTAL + " answered";
        Q.$$(".fb-q").forEach((q) => { const k = q.dataset.q; q.classList.toggle("done", k === "features" ? features.size > 0 : $("#" + k) && $("#" + k).tagName === "TEXTAREA" ? !!$("#" + k).value.trim() : val[k] !== undefined); });
    }
    const pop = (el) => { el.classList.remove("pop"); void el.offsetWidth; el.classList.add("pop"); };
    /* 1. faces */
    $(".faces").addEventListener("click", (e) => {
        const b = e.target.closest(".face");
        if (!b)
            return;
        val.rating = +b.dataset.n;
        Q.$$(".face").forEach((f) => { const on = f === b; f.classList.toggle("active", on); f.setAttribute("aria-checked", on); });
        pop(b);
        const l = $("#face-label");
        l.textContent = b.dataset.label;
        l.classList.remove("show");
        void l.offsetWidth;
        l.classList.add("show");
        progress();
    });
    /* 2-3. stars (hover preview + pop) */
    Q.$$(".stars-input").forEach((row) => {
        const key = row.dataset.key;
        row.setAttribute("role", "radiogroup");
        row.innerHTML = [1, 2, 3, 4, 5].map((n) => '<button type="button" class="star" role="radio" aria-checked="false" data-n="' + n + '" aria-label="' + n + ' star' + (n > 1 ? "s" : "") + '">★</button>').join("");
        const paint = (upTo) => Q.$$(".star", row).forEach((s) => s.classList.toggle("on", +s.dataset.n <= upTo));
        row.addEventListener("mouseover", (e) => { const s = e.target.closest(".star"); if (s)
            paint(+s.dataset.n); });
        row.addEventListener("mouseleave", () => paint(val[key] || 0));
        row.addEventListener("click", (e) => { const s = e.target.closest(".star"); if (!s)
            return; val[key] = +s.dataset.n; paint(val[key]); Q.$$(".star", row).forEach((x) => x.setAttribute("aria-checked", +x.dataset.n === val[key])); pop(s); progress(); });
    });
    /* 4. choose one (click again to clear) */
    Q.$$(".choice").forEach((box) => box.addEventListener("click", (e) => {
        const b = e.target.closest("[data-v]");
        if (!b)
            return;
        const key = box.dataset.key, same = val[key] === b.dataset.v;
        val[key] = same ? undefined : b.dataset.v;
        Q.$$("[data-v]", box).forEach((c) => c.classList.toggle("active", c.dataset.v === val[key]));
        if (!same)
            pop(b);
        progress();
    }));
    /* 5. choose many */
    $("#features").addEventListener("click", (e) => {
        const b = e.target.closest("[data-f]");
        if (!b)
            return;
        features.has(b.dataset.f) ? features.delete(b.dataset.f) : features.add(b.dataset.f);
        const on = features.has(b.dataset.f);
        b.classList.toggle("active", on);
        b.setAttribute("aria-pressed", on);
        if (on)
            pop(b);
        progress();
    });
    /* 6. 0-10 scale */
    $("#recommend").addEventListener("click", (e) => {
        const b = e.target.closest("[data-n]");
        if (!b)
            return;
        val.recommend = +b.dataset.n;
        Q.$$("#recommend .chip").forEach((c) => { const on = +c.dataset.n <= val.recommend; c.classList.toggle("filled", on); c.classList.toggle("active", +c.dataset.n === val.recommend); c.setAttribute("aria-checked", +c.dataset.n === val.recommend); });
        pop(b);
        progress();
    });
    /* 7-10. text with live counters */
    Q.$$("textarea").forEach((t) => t.addEventListener("input", () => { const c = $('.counter[data-for="' + t.id + '"]'); if (c)
        c.textContent = t.value.length + " / 1000"; progress(); }));
    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!val.rating) {
            Q.alertBox($("#msg"), "Please pick a face for question 1 — your overall experience.");
            $('[data-q="rating"]').scrollIntoView({ behavior: "smooth", block: "center" });
            pop($(".faces"));
            return;
        }
        const body = { rating: val.rating, liked: $("#liked").value, problems: $("#problems").value, suggestions: $("#suggestions").value, comments: $("#comments").value, return_to: BACK };
        ["ease", "question_quality", "time_limit", "recommend"].forEach((k) => { if (val[k] !== undefined)
            body[k] = val[k]; });
        if (features.size)
            body.features = Array.from(features);
        Q.busy($("#submit"), true, "Sending…");
        try {
            const r = await Q.api("/api/save-feedback", { method: "POST", body });
            $("#fb-card").classList.add("hidden");
            $("#thanks").classList.remove("hidden");
            window.scrollTo({ top: 0, behavior: "smooth" });
            setTimeout(() => (location.href = r.redirect), 2200);
        }
        catch (err) {
            Q.busy($("#submit"), false);
            if (err.status === 409 && err.data.redirect)
                location.href = err.data.redirect;
            else
                Q.alertBox($("#msg"), err.message);
        }
    });
    progress();
})();
