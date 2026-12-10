/* Parental consent screens: student "pending" page, guardian verification/decision, consent withdrawal. */
(function () {
    "use strict";
    const $ = Q.$, esc = Q.esc, msg = $("#msg"), state = $("#state");
    const J = (u, body) => Q.api(u, { method: "POST", body, noRedirect: true });
    const countdown = (btn, secs, label) => {
        if (!btn)
            return;
        clearInterval(btn._t);
        let s = secs;
        btn.disabled = s > 0;
        const tick = () => { if (s > 0) {
            btn.textContent = label + " (" + s + "s)";
            s--;
        }
        else {
            btn.textContent = label;
            btn.disabled = false;
            clearInterval(btn._t);
        } };
        tick();
        if (secs > 0)
            btn._t = setInterval(tick, 1000);
    };
    /* ===================== student pending page ===================== */
    if ($("#pending-root")) {
        let timer;
        const steps = (st) => {
            const order = ["awaiting_verification", "awaiting_consent", "granted"];
            const idx = st === "pending_review" ? 2 : order.indexOf(st);
            const row = (i, t, d) => '<li class="' + (idx > i ? "done" : idx === i ? "now" : "") + '"><span class="dot">' + (idx > i ? "✓" : i + 1) + "</span><div><strong>" + t + '</strong><div class="small muted">' + d + "</div></div></li>";
            return '<ul class="timeline">' + row(0, "E-mail sent to your parent or guardian", "They receive a secure link and a 6-digit code.") + row(1, "Parent or guardian verifies the code", "Code is valid for 5 minutes and works once.") + row(2, "Parent or guardian gives consent", "Your account is activated right after.") + "</ul>";
        };
        const render = (s) => {
            let h = '<p>Hi <strong>' + esc(s.student_name) + "</strong>. ";
            if (s.activated) {
                h += '</p><div class="alert success">Consent received — your account is active.</div><a class="btn primary block" href="/login">Sign in</a>';
                state.innerHTML = h;
                clearInterval(timer);
                return;
            }
            const open = s.status === "awaiting_verification" || s.status === "awaiting_consent";
            if (open)
                h += "We asked <strong>" + esc(s.guardian_name) + "</strong> (" + esc(s.relationship.toLowerCase()) + ") at <strong>" + esc(s.guardian_email_masked) + "</strong> to confirm. Until they do, you cannot sign in.</p>" + steps(s.status);
            else if (s.status === "pending_review")
                h += "Your guardian gave consent. An administrator now reviews the registration before activation.</p>" + steps(s.status);
            else if (s.status === "expired")
                h += '</p><div class="alert warn">The verification window expired and the account remains inactive. You can send a new request.</div>';
            else if (s.status === "declined")
                h += '</p><div class="alert error">Your parent or guardian declined consent, so this account stays inactive. Please contact your institute\'s administrator if this was a mistake.</div>';
            else if (s.status === "withdrawn")
                h += '</p><div class="alert error">Consent for this account was withdrawn by your parent or guardian.</div>';
            else
                h += "</p>";
            const acts = [];
            if (s.can_resend)
                acts.push('<button class="btn secondary" id="resend">Resend code</button>');
            if (s.can_restart)
                acts.push('<button class="btn primary" id="restart">Send a new request</button>');
            if (s.can_correct_email)
                acts.push('<button class="btn ghost" id="change">Correct parent e-mail</button>');
            acts.push('<a class="btn ghost" href="/login">Back to sign in</a>');
            state.innerHTML = h + '<div class="row" style="margin-top:14px">' + acts.join("") + "</div>";
            countdown($("#resend"), s.resend_wait, "Resend code");
            const act = async (url, body, ok) => { try {
                const r = await J(url, body);
                Q.alertBox(msg, r.message || ok, "success");
                load();
            }
            catch (e) {
                Q.alertBox(msg, e.message);
                if (e.data && e.data.wait)
                    load();
            } };
            $("#resend") && $("#resend").addEventListener("click", () => act("/api/consent/resend", {}, "Code sent."));
            $("#restart") && $("#restart").addEventListener("click", () => act("/api/consent/restart", {}, "Request sent."));
            $("#change") && $("#change").addEventListener("click", () => {
                const m = Q.modal('<h3>Correct the parent or guardian e-mail</h3><p class="muted small">We will send a fresh code to the new address and the old one stops working. Enter your account password to confirm.</p><div class="field"><label for="ne">New guardian e-mail</label><input id="ne" type="email"></div><div class="field"><label for="np">Your password</label><input id="np" type="password" autocomplete="current-password"></div><div id="me" class="alert hidden"></div><div class="modal-actions"><button class="btn ghost" id="c">Cancel</button><button class="btn primary" id="s">Update and resend</button></div>');
                $("#c", m).onclick = () => m.close();
                $("#s", m).onclick = async () => { try {
                    const r = await J("/api/consent/change-email", { email: $("#ne", m).value, password: $("#np", m).value });
                    m.close();
                    Q.alertBox(msg, r.message, "success");
                    load();
                }
                catch (e) {
                    Q.alertBox($("#me", m), e.message);
                } };
            });
        };
        const load = async () => { try {
            render(await Q.api("/api/consent/status", { noRedirect: true }));
        }
        catch (e) {
            clearInterval(timer);
            state.innerHTML = '<div class="alert error">' + esc(e.message) + '</div><a class="btn primary" href="/login">Go to sign in</a>';
        } };
        load();
        timer = setInterval(load, 15000);
        return;
    }
    /* ======================= guardian page ======================= */
    const g = $("#guardian-root");
    if (g) {
        const token = g.dataset.token;
        const load = async () => {
            let info;
            try {
                info = await J("/api/consent/guardian/info", { token });
            }
            catch (e) {
                state.innerHTML = '<div class="alert error">' + esc(e.message) + '</div><p class="muted small">Ask the student to send a new request from their sign-in page.</p>';
                return;
            }
            if (info.status === "granted" || info.status === "pending_review") {
                state.innerHTML = '<div class="alert success">Consent has already been recorded. Thank you.</div><p class="small muted">You can withdraw consent later using the link in your confirmation e-mail.</p>';
                return;
            }
            if (info.status === "declined") {
                state.innerHTML = '<div class="alert info">You declined consent. The student\'s account remains inactive.</div>';
                return;
            }
            if (info.status === "expired" || info.status === "withdrawn") {
                state.innerHTML = '<div class="alert warn">This request is no longer active (' + esc(info.status) + ").</div>";
                return;
            }
            if (!info.verified) {
                state.innerHTML = '<p>Hello <strong>' + esc(info.guardian_name) + "</strong>, <strong>" + esc(info.student_first_name) + "</strong> says you are their " + esc(info.relationship.toLowerCase()) + ". Enter the 6-digit code from your e-mail to continue.</p>" +
                    '<div class="field"><label for="otp">Verification code</label><input id="otp" class="otp-input" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="••••••"></div><button class="btn primary block lg" id="verify">Verify code</button>' +
                    '<div class="row between" style="margin-top:12px"><span class="small muted">Code expires in 5 minutes · max 5 attempts</span><button class="btn ghost sm" id="resend">Resend code</button></div>';
                countdown($("#resend"), info.resend_wait, "Resend code");
                $("#otp").addEventListener("input", (e) => (e.target.value = e.target.value.replace(/\D/g, "").slice(0, 6)));
                $("#verify").addEventListener("click", async () => {
                    const b = $("#verify");
                    Q.busy(b, true, "Checking…");
                    try {
                        await J("/api/consent/guardian/verify", { token, code: $("#otp").value });
                        Q.alertBox(msg, "");
                        load();
                    }
                    catch (e) {
                        Q.busy(b, false);
                        Q.alertBox(msg, e.message);
                    }
                });
                $("#resend").addEventListener("click", async () => { try {
                    const r = await J("/api/consent/guardian/resend", { token });
                    Q.alertBox(msg, r.message, "success");
                    load();
                }
                catch (e) {
                    Q.alertBox(msg, e.message);
                } });
                return;
            }
            state.innerHTML = '<div class="alert success">E-mail verified. Please read and decide.</div><h3>Privacy information for <strong>' + esc(info.student_name) + '</strong></h3>' +
                '<div class="privacy-box"><p>Question Me (Q me) is a practice platform for aptitude, reasoning and programming. If you consent, we will process the student\'s:</p><ul><li>account details (name, username, e-mail, date of birth, course, institute);</li><li>test attempts, scores and progress; feedback they choose to submit;</li><li>your name, relationship and e-mail as the verifying guardian, and the record of this consent.</li></ul><p>We use this only to provide the service, show progress and send test notifications. We do not show advertising to the student, do not track or profile them beyond learning progress, and do not sell data. You may withdraw consent at any time using the link we e-mail you; the account is then deactivated and flagged for data review or erasure. Full details: <a href="/privacy" target="_blank" rel="noopener">Privacy notice</a>. Consent text version ' + esc(info.text_version) + '.</p></div>' +
                '<div class="field" style="margin-top:14px"><label class="check"><input type="checkbox" id="attest"><span>I confirm that I am <strong>18 or older</strong>, I am the student\'s <strong>' + esc(info.relationship.toLowerCase()) + '</strong>, I have read the privacy information above, and I <strong>consent</strong> to the processing described for this student.</span></label></div>' +
                '<div class="row"><button class="btn primary" id="grant">I give consent</button><button class="btn danger" id="decline">I do not consent</button></div>';
            const decide = async (decision) => {
                if (decision === "grant" && !$("#attest").checked) {
                    Q.alertBox(msg, "Please tick the confirmation box to give consent.");
                    return;
                }
                if (!(await Q.confirm(decision === "grant" ? "Give consent for this student to use Question Me?" : "Decline consent? The student's account will stay inactive.", { ok: decision === "grant" ? "Give consent" : "Decline", danger: decision !== "grant" })))
                    return;
                try {
                    const r = await J("/api/consent/guardian/decision", { token, decision, attest: decision === "grant" ? $("#attest").checked : false });
                    state.innerHTML = '<div class="alert ' + (decision === "grant" ? "success" : "info") + '">' + esc(r.message) + "</div>";
                    Q.alertBox(msg, "");
                }
                catch (e) {
                    Q.alertBox(msg, e.message);
                }
            };
            $("#grant").addEventListener("click", () => decide("grant"));
            $("#decline").addEventListener("click", () => decide("decline"));
        };
        load();
        return;
    }
    /* ======================= withdrawal page ======================= */
    const mg = $("#manage-root");
    if (mg) {
        const token = mg.dataset.token;
        state.innerHTML = '<p>To protect the student, we will e-mail a one-time code to the guardian address on file before withdrawing consent.</p><button class="btn primary block" id="send">E-mail me a code</button>';
        $("#send").addEventListener("click", async () => {
            const b = $("#send");
            Q.busy(b, true, "Sending…");
            try {
                await J("/api/consent/manage/request-code", { token });
                state.innerHTML = '<div class="field"><label for="otp">Confirmation code</label><input id="otp" class="otp-input" inputmode="numeric" maxlength="6" placeholder="••••••"></div><button class="btn danger block lg" id="go">Withdraw consent</button><p class="small muted" style="margin-top:10px">Withdrawing deactivates the student\'s account immediately.</p>';
                $("#otp").addEventListener("input", (e) => (e.target.value = e.target.value.replace(/\D/g, "").slice(0, 6)));
                $("#go").addEventListener("click", async () => {
                    if (!(await Q.confirm("Withdraw consent and deactivate this student's account?", { ok: "Withdraw", danger: true })))
                        return;
                    try {
                        const r = await J("/api/consent/manage/withdraw", { token, code: $("#otp").value });
                        state.innerHTML = '<div class="alert success">' + esc(r.message) + "</div>";
                        Q.alertBox(msg, "");
                    }
                    catch (e) {
                        Q.alertBox(msg, e.message);
                    }
                });
            }
            catch (e) {
                Q.busy(b, false);
                Q.alertBox(msg, e.message);
            }
        });
    }
})();
