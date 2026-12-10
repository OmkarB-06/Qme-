/* Question Me - tiny SVG chart library (bar, line, donut) with tooltips and empty states. No external code. */
(function () {
    "use strict";
    const NS = "http://www.w3.org/2000/svg";
    const C = { primary: "#9381FF", strong: "#5A45D6", lav: "#B8B8FF", peach: "#FFD8BE", peachStrong: "#F0A874", ink: "#1F1A47", muted: "#5E5A8A", line: "#E1DEFA", cream: "#FFEEDD" };
    const PALETTE = [C.primary, C.peachStrong, C.lav, C.strong, C.peach, "#7C6AF0", "#FFC49B", "#9A98E8"];
    const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
    const el = (n, a = {}, parent) => { const e = document.createElementNS(NS, n); for (const k in a)
        e.setAttribute(k, a[k]); if (parent)
        parent.appendChild(e); return e; };
    function shell(host, title) {
        host.innerHTML = "";
        host.classList.add("chart-box");
        const tip = document.createElement("div");
        tip.className = "chart-tip";
        host.appendChild(tip);
        return { tip, show(x, y, html) { tip.innerHTML = html; tip.style.left = x + "px"; tip.style.top = y + "px"; tip.style.opacity = 1; }, hide() { tip.style.opacity = 0; } };
    }
    function empty(host, msg) { host.innerHTML = '<div class="empty-state"><div class="big" aria-hidden="true">📊</div>' + esc(msg || "No data for the selected filters yet.") + "</div>"; }
    function pos(host, evt) { const r = host.getBoundingClientRect(); return [evt.clientX - r.left, evt.clientY - r.top]; }
    function niceMax(v) { if (v <= 5)
        return Math.max(v, 1); const p = Math.pow(10, Math.floor(Math.log10(v))); return Math.ceil(v / p) * p; }
    function axes(svg, W, H, m, max, ticks = 4) {
        if (max <= 5 && Number.isInteger(max))
            ticks = max; // small counts: whole-number gridlines only
        for (let i = 0; i <= ticks; i++) {
            const y = m.t + (H - m.t - m.b) * (1 - i / ticks);
            el("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, stroke: C.line, "stroke-width": 1 }, svg);
            const t = el("text", { x: m.l - 8, y: y + 4, "text-anchor": "end", "font-size": 11, fill: C.muted }, svg);
            t.textContent = Math.round((max * i / ticks) * 10) / 10;
        }
    }
    function thinLabels(labels, n) { const step = Math.ceil(labels.length / n); return labels.map((l, i) => (i % step === 0 ? l : "")); }
    /* series: [{name, values, color}] ; labels: [] */
    function bar(host, { labels, series, unit = "", max, stacked = false, horizontal = false }) {
        if (!labels || !labels.length || !series.some((s) => s.values.some((v) => v > 0)))
            return empty(host);
        const t = shell(host);
        const W = 640, H = horizontal ? Math.max(220, labels.length * 30 + 40) : 300;
        const m = horizontal ? { l: 130, r: 20, t: 14, b: 26 } : { l: 40, r: 12, t: 14, b: 54 };
        const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Bar chart" });
        host.insertBefore(svg, t.tip);
        const total = (i) => series.reduce((a, s) => a + (s.values[i] || 0), 0);
        const top = max || niceMax(stacked ? Math.max(...labels.map((_, i) => total(i))) : Math.max(...series.flatMap((s) => s.values)));
        if (!horizontal)
            axes(svg, W, H, m, top);
        const n = labels.length, shown = horizontal ? labels : thinLabels(labels, Math.floor((W - m.l - m.r) / 54));
        labels.forEach((lab, i) => {
            series.forEach((s, si) => {
                const v = s.values[i] || 0, color = s.color || PALETTE[si % PALETTE.length];
                let x, y, w, h;
                if (horizontal) {
                    const band = (H - m.t - m.b) / n;
                    h = Math.min(20, band * 0.7);
                    y = m.t + band * i + (band - h) / 2;
                    x = m.l;
                    w = (W - m.l - m.r) * (v / top);
                }
                else {
                    const band = (W - m.l - m.r) / n, group = stacked ? 1 : series.length, bw = Math.min(46, (band * 0.72) / group);
                    x = m.l + band * i + (band - bw * group) / 2 + (stacked ? 0 : bw * si);
                    w = bw;
                    h = (H - m.t - m.b) * (v / top);
                    y = H - m.b - h - (stacked ? (series.slice(0, si).reduce((a, q) => a + (q.values[i] || 0), 0) / top) * (H - m.t - m.b) : 0);
                }
                const r = el("rect", { x, y, width: Math.max(w, 0), height: Math.max(h, 0), rx: 4, fill: color, tabindex: 0 }, svg);
                const show = (e) => { const [px, py] = e.type === "focus" ? [x + w / 2, y] : pos(host, e); t.show(px, py, "<b>" + esc(lab) + "</b><br>" + esc(s.name || "") + " " + v + unit); };
                r.addEventListener("mousemove", show);
                r.addEventListener("focus", show);
                r.addEventListener("mouseleave", t.hide);
                r.addEventListener("blur", t.hide);
            });
            if (horizontal) {
                const band = (H - m.t - m.b) / n;
                const tx = el("text", { x: m.l - 8, y: m.t + band * i + band / 2 + 4, "text-anchor": "end", "font-size": 11, fill: C.ink }, svg);
                tx.textContent = lab.length > 18 ? lab.slice(0, 17) + "…" : lab;
            }
            else if (shown[i]) {
                const band = (W - m.l - m.r) / n;
                const tx = el("text", { x: m.l + band * i + band / 2, y: H - m.b + 16, "text-anchor": "middle", "font-size": 11, fill: C.muted, transform: n > 8 ? `rotate(-30 ${m.l + band * i + band / 2} ${H - m.b + 16})` : "" }, svg);
                tx.textContent = lab;
            }
        });
        legend(host, series);
    }
    function line(host, { labels, series, allowZero = false, emptyMessage }) {
        if (!labels || !labels.length || (!allowZero && !series.some((s) => s.values.some((v) => v > 0))))
            return empty(host, emptyMessage);
        const t = shell(host);
        const W = 640, H = 300, m = { l: 40, r: 14, t: 14, b: 54 };
        const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Line chart" });
        host.insertBefore(svg, t.tip);
        const top = niceMax(Math.max(1, ...series.flatMap((s) => s.values)));
        axes(svg, W, H, m, top);
        const n = labels.length, X = (i) => m.l + (n === 1 ? (W - m.l - m.r) / 2 : ((W - m.l - m.r) * i) / (n - 1)), Y = (v) => H - m.b - (H - m.t - m.b) * (v / top);
        series.forEach((s, si) => {
            const color = s.color || PALETTE[si % PALETTE.length];
            const pts = s.values.map((v, i) => [X(i), Y(v)]);
            if (si === 0 && pts.length > 1)
                el("path", { d: "M" + pts.map((p) => p.join(",")).join("L") + `L${pts[pts.length - 1][0]},${H - m.b}L${pts[0][0]},${H - m.b}Z`, fill: color, opacity: 0.16 }, svg);
            el("path", { d: "M" + pts.map((p) => p.join(",")).join("L"), fill: "none", stroke: color, "stroke-width": 2.5, "stroke-linejoin": "round" }, svg);
            pts.forEach((p, i) => {
                const c = el("circle", { cx: p[0], cy: p[1], r: n > 40 ? 2.5 : 4.5, fill: "#fff", stroke: color, "stroke-width": 2.5, tabindex: 0 }, svg);
                const show = (e) => { const [px, py] = e.type === "focus" ? [p[0], p[1]] : pos(host, e); t.show(px, py, "<b>" + esc(labels[i]) + "</b><br>" + esc(s.name || "") + " " + s.values[i]); };
                c.addEventListener("mousemove", show);
                c.addEventListener("focus", show);
                c.addEventListener("mouseleave", t.hide);
                c.addEventListener("blur", t.hide);
            });
        });
        thinLabels(labels, 9).forEach((lab, i) => { if (!lab)
            return; const tx = el("text", { x: X(i), y: H - m.b + 18, "text-anchor": "middle", "font-size": 11, fill: C.muted }, svg); tx.textContent = lab; });
        legend(host, series);
    }
    function donut(host, { labels, values, colors, centerLabel }) {
        const total = (values || []).reduce((a, b) => a + b, 0);
        if (!total)
            return empty(host);
        const t = shell(host);
        const S = 220, R = 88, r = 54, cx = S / 2, cy = S / 2;
        const svg = el("svg", { viewBox: `0 0 ${S} ${S}`, role: "img", "aria-label": "Donut chart", style: "max-width:240px;width:100%;margin:auto" });
        host.insertBefore(svg, t.tip);
        let a0 = -Math.PI / 2;
        const tip = (node, i, v, cy0) => {
            const show = (e) => { const [px, py] = e.type === "focus" ? [cx, cy0] : pos(host, e); t.show(px, py, "<b>" + esc(labels[i]) + "</b><br>" + v + " (" + Math.round((v / total) * 100) + "%)"); };
            node.addEventListener("mousemove", show);
            node.addEventListener("focus", show);
            node.addEventListener("mouseleave", t.hide);
            node.addEventListener("blur", t.hide);
        };
        const nonZero = values.map((v, i) => [v, i]).filter(([v]) => v > 0);
        if (nonZero.length === 1) { // one category holds everything: draw a full ring
            const [v, i] = nonZero[0], color = (colors && colors[i]) || PALETTE[i % PALETTE.length];
            tip(el("circle", { cx, cy, r: (R + r) / 2, fill: "none", stroke: color, "stroke-width": R - r, tabindex: 0 }, svg), i, v, cy - R);
        }
        else {
            values.forEach((v, i) => {
                if (!v)
                    return;
                const a1 = a0 + (v / total) * Math.PI * 2, large = a1 - a0 > Math.PI ? 1 : 0, color = (colors && colors[i]) || PALETTE[i % PALETTE.length];
                const p = (a, rad) => [cx + rad * Math.cos(a), cy + rad * Math.sin(a)];
                const [x0, y0] = p(a0, R), [x1, y1] = p(a1, R), [x2, y2] = p(a1, r), [x3, y3] = p(a0, r);
                tip(el("path", { d: `M${x0},${y0}A${R},${R} 0 ${large} 1 ${x1},${y1}L${x2},${y2}A${r},${r} 0 ${large} 0 ${x3},${y3}Z`, fill: color, stroke: "#fff", "stroke-width": 2, tabindex: 0 }, svg), i, v, cy - R);
                a0 = a1;
            });
        }
        const c1 = el("text", { x: cx, y: cy + 2, "text-anchor": "middle", "font-size": 26, "font-weight": 800, fill: C.ink }, svg);
        c1.textContent = total;
        const c2 = el("text", { x: cx, y: cy + 20, "text-anchor": "middle", "font-size": 11, fill: C.muted }, svg);
        c2.textContent = centerLabel || "total";
        legend(host, labels.map((l, i) => ({ name: l + " (" + values[i] + ")", color: (colors && colors[i]) || PALETTE[i % PALETTE.length] })));
    }
    function legend(host, series) {
        if (!series || (series.length < 2 && !series[0]?.color))
            return;
        const d = document.createElement("div");
        d.className = "chart-legend";
        d.innerHTML = series.map((s, i) => '<span><i style="background:' + (s.color || PALETTE[i % PALETTE.length]) + '"></i>' + esc(s.name || "") + "</span>").join("");
        host.appendChild(d);
    }
    window.QCharts = { bar, line, donut, empty, C, PALETTE };
})();
