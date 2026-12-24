(function () {
  const API = window.UsabilityAPI;
  const esc = API.escapeHtml;

  const STEP_LABELS = [
    "Information & Consent",
    "Section A: Background & App Usage",
    "Section B: Perceived Usability",
    "Section C: User Satisfaction",
    "Section D: Continued Usage Intention",
    "Section E: Open-Ended Feedback",
    "Review & Submit",
  ];

  const state = {
    step: 0,
    config: null,
    questionnaire: null,
    apps: [],
    selectedAppId: null,
    selectedAppName: "",
    selectedCategory: "",
    answers: {},
    feedback: {},
    idempotencyKey: generateIdempotencyKey(),
  };

  function generateIdempotencyKey() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return "uc-" + Date.now() + "-" + Math.random().toString(36).slice(2, 12);
  }

  function showFieldError(field, message) {
    const el = document.getElementById(`err-${field}`);
    if (!el) return;
    if (!message) {
      el.textContent = "";
      el.classList.add("hidden");
    } else {
      el.textContent = message;
      el.classList.remove("hidden");
    }
  }

  function clearErrors() {
    API.showBanner("survey-alert", "");
    document.querySelectorAll(".form-error").forEach((el) => {
      el.textContent = "";
      el.classList.add("hidden");
    });
    document.querySelectorAll(".likert-item.has-error").forEach((el) => el.classList.remove("has-error"));
  }

  function populateSelect(id, options, placeholder) {
    const sel = document.getElementById(id);
    if (!sel) return;
    sel.innerHTML = `<option value="">${esc(placeholder)}</option>`;
    (options || []).forEach((opt) => {
      const o = document.createElement("option");
      o.value = opt;
      o.textContent = opt;
      sel.appendChild(o);
    });
  }

  function renderApps() {
    const container = document.getElementById("app-list");
    const cat = document.getElementById("category-filter").value;
    const filtered = cat ? state.apps.filter((a) => a.category === cat) : state.apps;

    if (!filtered.length) {
      container.innerHTML = `<div class="alert alert-warning" style="grid-column:1/-1; margin:0;">No active applications found${cat ? " in this category" : ""}. Please choose another category or ask the researcher to add apps.</div>`;
      return;
    }

    container.innerHTML = filtered
      .map((app) => {
        const selected = Number(state.selectedAppId) === Number(app.app_id);
        const initials = app.name
          .split(/\s+/)
          .slice(0, 2)
          .map((p) => p[0] || "")
          .join("")
          .toUpperCase();
        const logoHtml = app.logo_url
          ? `<img class="app-logo-thumb" src="${esc(app.logo_url)}" alt="${esc(app.name)} logo">`
          : `<span class="app-logo-thumb">${esc(initials || "A")}</span>`;
        return `
          <button type="button" class="app-choice ${selected ? "selected" : ""}" data-app-id="${app.app_id}" data-app-name="${esc(app.name)}" data-app-category="${esc(app.category)}">
            ${logoHtml}
            <div style="min-width:0;">
              <div style="font-weight:600; color:var(--text);">${esc(app.name)}</div>
              <div class="small muted">${esc(app.category)}</div>
            </div>
          </button>`;
      })
      .join("");

    container.querySelectorAll(".app-choice").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedAppId = Number(btn.dataset.appId);
        state.selectedAppName = btn.dataset.appName;
        state.selectedCategory = btn.dataset.appCategory;
        if (!document.getElementById("category-filter").value) {
          document.getElementById("category-filter").value = state.selectedCategory;
        }
        document.getElementById("selected-app-pill").innerHTML =
          `Selected application: <strong>${esc(state.selectedAppName)}</strong> (${esc(state.selectedCategory)})`;
        showFieldError("app_id", "");
        renderApps();
      });
    });
  }

  function renderLikertSection(sectionCode) {
    const section = state.questionnaire.sections.find((s) => s.section === sectionCode);
    const container = document.getElementById(`section-${sectionCode}-items`);
    if (!section || !container) return;

    const scale = state.questionnaire.likert_scale;
    container.innerHTML = section.questions
      .map((q) => {
        const current = state.answers[q.question_id];
        const dimBadge =
          sectionCode === "B" && q.dimension
            ? `<span class="badge badge-blue" style="margin-left:6px;">${esc(q.dimension)}</span>`
            : "";
        return `
          <div class="likert-item" id="item-q${q.question_id}">
            <div>
              <strong>Q${q.question_number}.</strong> ${esc(q.text)} ${dimBadge}
              ${q.is_required ? '<span style="color:var(--danger);">*</span>' : ""}
            </div>
            <div class="likert-options" role="radiogroup" aria-label="Q${q.question_number}">
              ${scale
                .map(
                  (opt) => `
                  <label class="likert-option ${Number(current) === Number(opt.value) ? "selected" : ""}">
                    <input type="radio" name="q_${q.question_id}" value="${opt.value}" ${Number(current) === Number(opt.value) ? "checked" : ""}>
                    <strong>${opt.value}</strong>
                    <span>${esc(opt.label)}</span>
                  </label>`
                )
                .join("")}
            </div>
            <div id="err-q${q.question_id}" class="form-error hidden"></div>
          </div>`;
      })
      .join("");

    container.querySelectorAll("input[type='radio']").forEach((radio) => {
      radio.addEventListener("change", () => {
        const qid = Number(radio.name.replace("q_", ""));
        state.answers[qid] = Number(radio.value);
        const item = document.getElementById(`item-q${qid}`);
        if (item) {
          item.classList.remove("has-error");
          item.querySelectorAll(".likert-option").forEach((lbl) => lbl.classList.remove("selected"));
          radio.closest(".likert-option").classList.add("selected");
        }
        showFieldError(`q${qid}`, "");
      });
    });
  }

  function renderOpenSection() {
    const section = state.questionnaire.sections.find((s) => s.section === "E");
    const container = document.getElementById("section-E-items");
    if (!section || !container) return;

    container.innerHTML = section.questions
      .map((q) => {
        const val = state.feedback[q.question_id] || "";
        return `
          <div class="form-group" id="item-q${q.question_id}">
            <label class="form-label" for="fb-${q.question_id}">
              Q${q.question_number}. ${esc(q.text)}
              ${q.is_required ? '<span style="color:var(--danger);">*</span>' : '<span class="muted small">(Optional)</span>'}
            </label>
            <textarea id="fb-${q.question_id}" maxlength="2000" placeholder="Type your response here...">${esc(val)}</textarea>
            <div id="err-q${q.question_id}" class="form-error hidden"></div>
          </div>`;
      })
      .join("");

    container.querySelectorAll("textarea").forEach((ta) => {
      ta.addEventListener("input", () => {
        const qid = Number(ta.id.replace("fb-", ""));
        state.feedback[qid] = ta.value;
        showFieldError(`q${qid}`, "");
      });
    });
  }

  function renderReview() {
    const container = document.getElementById("review-summary");
    const appOtherEl = document.getElementById("app-name-other");
    const answeredCount = Object.keys(state.answers).length;
    const totalLikert = state.questionnaire.questions.filter((q) => q.question_type === "likert").length;

    container.innerHTML = `
      <div class="card card-compact" style="background:var(--surface-muted); box-shadow:none;">
        <div class="grid grid-2 small">
          <div><strong>Age Group:</strong> ${esc(document.getElementById("age-group").value)}</div>
          <div><strong>App Category:</strong> ${esc(document.getElementById("category-filter").value || state.selectedCategory)}</div>
          <div><strong>Selected App:</strong> ${esc(state.selectedAppName)}${appOtherEl && appOtherEl.value.trim() ? " (" + esc(appOtherEl.value.trim()) + ")" : ""}</div>
          <div><strong>Usage Duration:</strong> ${esc(document.getElementById("usage-duration").value)}</div>
          <div><strong>Usage Frequency:</strong> ${esc(document.getElementById("usage-frequency").value)}</div>
          <div><strong>Likert Items Answered:</strong> ${answeredCount} / ${totalLikert}</div>
        </div>
      </div>
      <div class="small muted">
        Click <strong>Submit Evaluation</strong> to save your anonymous response.
      </div>`;
  }

  function showStep(step) {
    state.step = step;
    document.querySelectorAll("[data-step]").forEach((el) => {
      el.classList.toggle("hidden", Number(el.dataset.step) !== step);
    });
    const total = STEP_LABELS.length;
    const pct = Math.round(((step + 1) / total) * 100);
    document.getElementById("step-label").textContent = `Step ${step + 1} of ${total}: ${STEP_LABELS[step]}`;
    document.getElementById("step-pct").textContent = `${pct}%`;
    document.getElementById("progress-fill").style.width = `${pct}%`;

    document.getElementById("btn-prev").classList.toggle("hidden", step === 0);
    document.getElementById("btn-next").classList.toggle("hidden", step === total - 1);
    document.getElementById("btn-submit").classList.toggle("hidden", step !== total - 1);

    if (step === 6) renderReview();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function validateStep(step) {
    clearErrors();
    let ok = true;

    if (step === 0) {
      if (!document.getElementById("consent-checkbox").checked) {
        showFieldError("consent", "You must confirm that you are 18+ and give informed consent to continue.");
        ok = false;
      }
    } else if (step === 1) {
      if (!document.getElementById("age-group").value) {
        showFieldError("age_group", "Please select your age group.");
        ok = false;
      }
      if (!document.getElementById("category-filter").value) {
        showFieldError("app_category", "Please select an app category.");
        ok = false;
      }
      if (!state.selectedAppId) {
        showFieldError("app_id", "Please select a mobile application from the list.");
        ok = false;
      }
      if (!document.getElementById("usage-duration").value) {
        showFieldError("usage_duration", "Please select how long you have used the app.");
        ok = false;
      }
      if (!document.getElementById("usage-frequency").value) {
        showFieldError("usage_frequency", "Please select how often you use the app.");
        ok = false;
      }
    } else if ([2, 3, 4].includes(step)) {
      const code = step === 2 ? "B" : step === 3 ? "C" : "D";
      const section = state.questionnaire.sections.find((s) => s.section === code);
      section.questions.forEach((q) => {
        if (q.is_required && !state.answers[q.question_id]) {
          showFieldError(`q${q.question_id}`, "Please select a rating from 1 to 5.");
          const item = document.getElementById(`item-q${q.question_id}`);
          if (item) item.classList.add("has-error");
          ok = false;
        }
      });
    } else if (step === 5) {
      const section = state.questionnaire.sections.find((s) => s.section === "E");
      section.questions.forEach((q) => {
        const text = (state.feedback[q.question_id] || "").trim();
        if (q.is_required && !text) {
          showFieldError(`q${q.question_id}`, "Please provide a brief answer to continue.");
          ok = false;
        }
      });
    }

    if (!ok) {
      API.showBanner("survey-alert", "Please complete the highlighted required fields before continuing.", "danger");
    }
    return ok;
  }

  async function handleSubmit(evt) {
    evt.preventDefault();
    clearErrors();
    const btn = document.getElementById("btn-submit");
    btn.disabled = true;
    btn.textContent = "Submitting...";

    const appOtherEl = document.getElementById("app-name-other");
    const payload = {
      app_id: state.selectedAppId,
      questionnaire_version: state.questionnaire.questionnaire_version,
      consent_given: document.getElementById("consent-checkbox").checked,
      age_group: document.getElementById("age-group").value,
      app_category: document.getElementById("category-filter").value || state.selectedCategory,
      app_name_other: appOtherEl ? appOtherEl.value.trim() || null : null,
      usage_duration: document.getElementById("usage-duration").value,
      usage_frequency: document.getElementById("usage-frequency").value,
      answers: Object.entries(state.answers).map(([qid, value]) => ({
        question_id: Number(qid),
        value: Number(value),
      })),
      feedback: Object.entries(state.feedback)
        .filter(([, text]) => text && text.trim())
        .map(([qid, text]) => ({
          question_id: Number(qid),
          text: text.trim(),
        })),
      idempotency_key: state.idempotencyKey,
    };

    try {
      await API.request("/api/v1/responses", { method: "POST", body: payload });
      window.location.href = "/thank-you";
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Submit Evaluation";
      API.showBanner("survey-alert", err.message || "Could not submit your evaluation.", "danger");
      if (err.details && err.details.length) {
        const first = err.details[0];
        if (first.field === "consent_given") showStep(0);
        else if (["app_id", "age_group", "app_category", "usage_duration", "usage_frequency"].includes(first.field)) showStep(1);
        else if (first.field === "answers" && first.question_id) {
          const q = Number(first.question_id);
          showStep(q <= 12 ? 2 : q <= 16 ? 3 : 4);
          showFieldError(`q${q}`, "Please provide a valid rating (1–5).");
        } else if (first.field === "feedback" && first.question_id) {
          showStep(5);
          showFieldError(`q${first.question_id}`, "Please complete this feedback item.");
        }
      }
    }
  }

  async function init() {
    try {
      const [cfgRes, qRes, appsRes] = await Promise.all([
        API.request("/api/v1/public/config"),
        API.request("/api/v1/questionnaire"),
        API.request("/api/v1/apps"),
      ]);
      state.config = cfgRes.data;
      state.questionnaire = qRes.data;
      state.apps = appsRes.data;

      document.getElementById("version-badge").textContent = `Version ${state.questionnaire.questionnaire_version}`;
      const secA = state.questionnaire.sections.find((s) => s.section === "A").questions;
      const q1 = secA.find((q) => q.question_number === 1);
      const q2 = secA.find((q) => q.question_number === 2);
      const q4 = secA.find((q) => q.question_number === 4);
      const q5 = secA.find((q) => q.question_number === 5);

      populateSelect("age-group", q1 ? q1.options : [], "Select your age group...");
      populateSelect("category-filter", q2 ? q2.options : state.config.categories, "All categories — choose one...");
      populateSelect("usage-duration", q4 ? q4.options : [], "Select usage duration...");
      populateSelect("usage-frequency", q5 ? q5.options : [], "Select usage frequency...");

      document.getElementById("category-filter").addEventListener("change", () => {
        showFieldError("app_category", "");
        renderApps();
      });

      renderApps();
      renderLikertSection("B");
      renderLikertSection("C");
      renderLikertSection("D");
      renderOpenSection();

      document.getElementById("btn-next").addEventListener("click", () => {
        if (validateStep(state.step)) showStep(state.step + 1);
      });
      document.getElementById("btn-prev").addEventListener("click", () => {
        clearErrors();
        showStep(Math.max(0, state.step - 1));
      });
      document.getElementById("survey-form").addEventListener("submit", handleSubmit);

      document.getElementById("survey-loading").classList.add("hidden");
      document.getElementById("survey-form").classList.remove("hidden");
      showStep(0);
    } catch (err) {
      document.getElementById("survey-loading").classList.add("hidden");
      API.showBanner("survey-alert", "Failed to load the survey: " + err.message, "danger");
    }
  }

  init();
})();
