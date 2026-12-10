/* Login + registration pages. */
(function () {
    "use strict";
    const $ = Q.$;
    const setErr = (input, msg) => { const f = input.closest(".field"); if (!f)
        return; f.classList.toggle("invalid", !!msg); const e = f.querySelector(".error-text"); if (e)
        e.textContent = msg || ""; if (msg)
        input.setAttribute("aria-invalid", "true");
    else
        input.removeAttribute("aria-invalid"); };
    const msg = $("#msg");
    /* ------------------------------- login ------------------------------- */
    const login = $("#login-form");
    if (login) {
        login.addEventListener("submit", async (e) => {
            e.preventDefault();
            Q.alertBox(msg, "");
            const id = $("#identifier"), pw = $("#password");
            let ok = true;
            setErr(id, id.value.trim() ? "" : "Enter your e-mail or username.");
            setErr(pw, pw.value ? "" : "Enter your password.");
            if (!id.value.trim() || !pw.value)
                return;
            const btn = $("#submit");
            Q.busy(btn, true, "Signing in…");
            try {
                const r = await Q.api("/api/login", { method: "POST", body: { identifier: id.value.trim(), password: pw.value }, noRedirect: true });
                Q.alertBox(msg, r.message, "success");
                const next = login.dataset.next;
                setTimeout(() => (location.href = next && next.startsWith("/") ? next : r.redirect), 700);
            }
            catch (err) {
                Q.busy(btn, false);
                if (err.data && err.data.redirect) {
                    location.href = err.data.redirect;
                    return;
                }
                Q.alertBox(msg, err.message);
            }
        });
        return;
    }
    /* ------------------------------ signup ------------------------------- */
    const form = $("#signup-form");
    if (!form)
        return;
    const opts = JSON.parse($("#opts").textContent);
    const F = (id) => $("#" + id);
    const courses = [
        "BCA",
        "BSc Computer Science",
        "BSc Information Technology",
        "BSc Data Science",
        "BBA",
        "BCom",
        "BA",
        "BE / BTech",
        "MCA",
        "MSc Computer Science",
        "MBA",
        "Other"
    ];

    const categories = [
        "School",
        "College",
        "University",
        "Institute",
        "Teacher",
        "Student",
        "Other"
    ];

    // Fill the course and category dropdowns.
    courses.forEach((course) => {
        F("course").add(new Option(course, course));
    });

    categories.forEach((category) => {
        F("category").add(new Option(category, category));
    });

    // Return to the dropdown whenever the user wants to change their choice.
    const showDropdown = (selectId, wrapId, inputId) => {
        const select = F(selectId);
        const input = F(inputId);

        select.value = "";
        select.required = true;
        select.classList.remove("hidden");

        F(wrapId).classList.add("hidden");
        input.value = "";
        input.required = false;
        input.classList.remove("invalid");
        setErr(select, "");
        select.focus();
    };

    // Show a text box when the user selects Other.
    const showOtherInput = (selectId, wrapId, inputId) => {
        const select = F(selectId);
        const input = F(inputId);

        select.classList.add("hidden");
        select.required = false;
        F(wrapId).classList.remove("hidden");
        input.required = true;
        input.focus();
    };

    F("course").addEventListener("change", () => {
        if (F("course").value === "Other") {
            showOtherInput("course", "other-course-wrap", "other_course");
        }
    });

    F("course-list-btn").addEventListener("click", () => {
        showDropdown("course", "other-course-wrap", "other_course");
    });

    // Institute Type options
    const instituteTypes = {
        "School": [
            "Government School",
            "Private School",
            "International School"
        ],
        "College": [
            "Junior College",
            "Senior College",
            "Autonomous College"
        ],
        "University": [
            "Government University",
            "Private University",
            "Deemed University"
        ],
        "Institute": [
            "Training Institute",
            "Coaching Institute",
            "Technical Institute"
        ],
        "Teacher": [
            "School Teacher",
            "College Teacher",
            "Private Tutor"
        ],
        "Student": [
            "School Student",
            "College Student",
            "University Student"
        ],
        "Other": [
            "Other"
        ]
    };
    // Update institute types when the selected category changes.
    const updateInstituteTypes = (category) => {
        const typeSelect = F("institute_type");
        typeSelect.innerHTML = '<option value="">Select institute type</option>';

        (instituteTypes[category] || []).forEach((type) => {
            typeSelect.add(new Option(type, type));
        });

        typeSelect.disabled = !category;
    };

    F("category").addEventListener("change", () => {
        const selectedCategory = F("category").value;

        if (selectedCategory === "Other") {
            showOtherInput("category", "other-category-wrap", "other_category");
        }

        updateInstituteTypes(selectedCategory);
    });

    F("category-list-btn").addEventListener("click", () => {
        showDropdown("category", "other-category-wrap", "other_category");
        updateInstituteTypes("");
    });

    const ageOf = (v) => { if (!v)
        return null; const d = new Date(v + "T00:00:00"); if (isNaN(d))
        return null; const n = new Date(); let a = n.getFullYear() - d.getFullYear(); if (n.getMonth() < d.getMonth() || (n.getMonth() === d.getMonth() && n.getDate() < d.getDate()))
        a--; return a; };
    F("dob").max = new Date().toISOString().slice(0, 10);
    const updateAge = () => {
        const a = ageOf(F("dob").value);
        const minor = a !== null && a >= 0 && a < 18;
        $("#guardian-box").classList.toggle("hidden", !minor);
        $("#age-hint").textContent = a === null ? "" : minor ? "You are under 18 — a parent or guardian must give consent." : "";
    };
    F("dob").addEventListener("input", updateAge);
    F("dob").addEventListener("change", updateAge);
    const bar = F("strength");
    F("password").addEventListener("input", () => { const s = Q.passwordScore(F("password").value); bar.style.width = (s / 4) * 100 + "%"; bar.style.background = s < 2 ? "var(--q-peach-strong)" : "var(--q-primary)"; });
    const checkUser = Q.debounce(async () => {
        const v = F("username").value.trim().toLowerCase();
        if (!/^[a-z0-9][a-z0-9_.]{2,29}$/.test(v))
            return;
        try {
            const r = await Q.api("/api/check-availability?username=" + encodeURIComponent(v), { noRedirect: true });
            if (r.username_taken)
                setErr(F("username"), "That username is already taken.");
            else if (F("username").closest(".field").classList.contains("invalid"))
                setErr(F("username"), "");
        }
        catch (e) { /* hint only */ }
    }, 400);
    F("username").addEventListener("input", checkUser);
    const rules = [
        ["name", (v) => (v.trim().length >= 2 ? "" : "Enter your full name.")],
        ["username", (v) => (/^[a-z0-9][a-z0-9_.]{2,29}$/i.test(v.trim()) ? "" : "Use 3–30 letters, numbers, dots or underscores.")],
        ["email", (v) => (/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim()) ? "" : "Enter a valid e-mail address.")],
        ["password", (v) => (v.length >= 10 && v.length <= 128 ? "" : "Password must be 10–128 characters.")],
        ["confirm", (v) => (v === F("password").value ? "" : "Passwords do not match.")],
        ["dob", (v) => { const a = ageOf(v); return a === null ? "Enter your date of birth." : a < 5 ? "You must be at least 5 years old." : a > 110 ? "Check the date of birth." : ""; }],
        ["course", () => {
            const value = F("course").classList.contains("hidden")
                ? F("other_course").value.trim()
                : F("course").value;
            return value ? "" : "Select or enter your course.";
        }],
        ["category", () => {
            const value = F("category").classList.contains("hidden")
                ? F("other_category").value.trim()
                : F("category").value;
            return value ? "" : "Select or enter your category.";
        }],
        ["institute_type", (v) => (v ? "" : "Select the institute type.")], ["institute", (v) => (v.trim() ? "" : "Enter your institute name.")],
    ];
    rules.forEach(([id, fn]) => F(id).addEventListener("blur", () => setErr(F(id), fn(F(id).value))));
    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        Q.alertBox(msg, "");
        let bad = null;
        rules.forEach(([id, fn]) => { const m = fn(F(id).value); setErr(F(id), m); if (m && !bad)
            bad = F(id); });
        const a = ageOf(F("dob").value), minor = a !== null && a < 18;
        if (minor) {
            const g = [["guardian_name", (v) => (v.trim().length >= 2 ? "" : "Enter the guardian's full name.")], ["guardian_relationship", (v) => (v ? "" : "Select the relationship.")],
                ["guardian_email", (v) => (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim()) ? "Enter a valid guardian e-mail." : v.trim().toLowerCase() === F("email").value.trim().toLowerCase() ? "Must differ from the student's e-mail." : "")]];
            g.forEach(([id, fn]) => { const m = fn(F(id).value); setErr(F(id), m); if (m && !bad)
                bad = F(id); });
        }
        setErr(F("terms"), F("terms").checked ? "" : "Please accept the Terms and Privacy notice.");
        if (!F("terms").checked && !bad)
            bad = F("terms");
        if (bad) {
            bad.focus();
            return;
        }
        const body = { name: F("name").value, username: F("username").value.trim().toLowerCase(), email: F("email").value.trim(), password: F("password").value, dob: F("dob").value,
            phone: F("phone").value.trim(),
            course: F("course").classList.contains("hidden")
                ? F("other_course").value.trim()
                : F("course").value,
            category: F("category").classList.contains("hidden")
                ? F("other_category").value.trim()
                : F("category").value,
            institute_type: F("institute_type").value, institute: F("institute").value, terms_accepted: true };
        if (minor)
            Object.assign(body, { guardian_name: F("guardian_name").value, guardian_relationship: F("guardian_relationship").value, guardian_email: F("guardian_email").value.trim() });
        const btn = $("#submit");
        Q.busy(btn, true, "Creating account…");
        try {
            const r = await Q.api("/api/signup", { method: "POST", body, noRedirect: true });
            Q.alertBox(msg, r.message, "success");
            setTimeout(() => (location.href = r.redirect), r.status === "pending_parental_consent" ? 900 : 1300);
        }
        catch (err) {
            Q.busy(btn, false);
            Q.alertBox(msg, err.message);
            if (err.data && err.data.field && F(err.data.field)) {
                setErr(F(err.data.field), err.message);
                F(err.data.field).focus();
            }
            else
                msg.scrollIntoView({ behavior: "smooth", block: "center" });
        }
    });
})();
