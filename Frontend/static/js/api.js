/* Shared API & DOM helpers for UsabilityCheck.
 * All dynamic text MUST go through escapeHtml() or textContent to prevent XSS.
 */

window.UsabilityAPI = (function () {
  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatNumber(value, decimals = 2) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
    return Number(value).toFixed(decimals);
  }

  function formatDate(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function buildQuery(params) {
    const q = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== null && v !== undefined && String(v).trim() !== "") {
        q.set(k, String(v).trim());
      }
    });
    const str = q.toString();
    return str ? `?${str}` : "";
  }

  async function request(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = Object.assign({}, options.headers || {});
    if (options.body && !(options.body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
    }
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      const token = getCsrfToken();
      if (token) headers["X-CSRF-Token"] = token;
    }

    const res = await fetch(url, {
      method,
      headers,
      credentials: "same-origin",
      body:
        options.body && !(options.body instanceof FormData)
          ? JSON.stringify(options.body)
          : options.body,
    });

    const contentType = res.headers.get("content-type") || "";
    const payload = contentType.includes("application/json") ? await res.json() : null;

    if (!res.ok) {
      if (res.status === 401 && url.includes("/api/v1/admin")) {
        window.location.href = "/researcher/login";
      }
      const err = new Error(
        (payload && payload.error && payload.error.message) || `Request failed (${res.status})`
      );
      err.status = res.status;
      err.code = payload && payload.error ? payload.error.code : "ERROR";
      err.details = payload && payload.error ? payload.error.details || [] : [];
      throw err;
    }

    const refreshedCsrf = res.headers.get("X-CSRF-Token");
    if (refreshedCsrf) {
      let meta = document.querySelector('meta[name="csrf-token"]');
      if (meta) meta.setAttribute("content", refreshedCsrf);
    }
    return payload;
  }

  function showBanner(containerId, message, type = "danger") {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (!message) {
      el.innerHTML = "";
      el.classList.add("hidden");
      return;
    }
    el.className = `alert alert-${type}`;
    el.textContent = message;
    el.classList.remove("hidden");
  }

  return {
    getCsrfToken,
    escapeHtml,
    formatNumber,
    formatDate,
    buildQuery,
    request,
    showBanner,
  };
})();
