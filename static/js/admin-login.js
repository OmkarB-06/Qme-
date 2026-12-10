(function () {
    "use strict";
    const $ = Q.$;
    $("#admin-login").addEventListener("submit", async (e) => {
        e.preventDefault();
        Q.alertBox($("#msg"), "");
        if (!$("#email").value.trim() || !$("#password").value)
            return Q.alertBox($("#msg"), "Enter your e-mail and password.");
        Q.busy($("#submit"), true, "Signing in…");
        try {
            const r = await Q.api("/api/admin/login", { method: "POST", body: { email: $("#email").value, password: $("#password").value }, noRedirect: true });
            location.href = r.redirect;
        }
        catch (err) {
            Q.busy($("#submit"), false);
            Q.alertBox($("#msg"), err.message);
        }
    });
})();
