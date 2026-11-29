const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

function parseApiError(data, fallbackMessage) {
  if (!data || typeof data !== "object") {
    return { message: fallbackMessage, fieldErrors: {} };
  }

  const fieldErrors = {};
  const messages = [];

  if (typeof data.detail === "string") {
    messages.push(data.detail);
  }

  if (Array.isArray(data.non_field_errors)) {
    messages.push(...data.non_field_errors.map(String));
  }

  for (const [key, value] of Object.entries(data)) {
    if (key === "detail" || key === "non_field_errors") continue;
    const text = Array.isArray(value) ? value.join(" ") : String(value);
    fieldErrors[key] = text;
    messages.push(`${key}: ${text}`);
  }

  return {
    message: messages[0] || fallbackMessage,
    fieldErrors,
  };
}

export class ApiError extends Error {
  constructor(message, status, fieldErrors = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

async function apiFetch(path, options = {}) {
  const url = `${API_BASE}${path}`;
  const response = await fetch(url, {
    credentials: "include",
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  }

  if (!response.ok) {
    const { message, fieldErrors } = parseApiError(
      data,
      `Request failed (${response.status})`
    );
    throw new ApiError(message, response.status, fieldErrors);
  }

  return data;
}

async function refreshCookieSession() {
  return apiFetch("/api/auth/refresh/", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

async function authenticatedFetch(path, options = {}) {
  try {
    return await apiFetch(path, options);
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      await refreshCookieSession();
      return apiFetch(path, options);
    }
    throw err;
  }
}

export async function loginUser({ username, password, remember = true }) {
  return apiFetch("/api/auth/login/", {
    method: "POST",
    body: JSON.stringify({ username, password, remember }),
  });
}

export async function fetchCurrentUser() {
  return authenticatedFetch("/api/auth/me/", { method: "GET" });
}

export async function fetchDashboardSummary() {
  return authenticatedFetch("/api/sales/dashboard/", { method: "GET" });
}

export async function fetchProducts() {
  return authenticatedFetch("/api/sales/products/", { method: "GET" });
}

export async function fetchAdminUsers() {
  return authenticatedFetch("/api/auth/users/", { method: "GET" });
}

export async function createAdminUser({
  username,
  email,
  password,
  firstName,
  lastName,
  isStaff,
}) {
  return authenticatedFetch("/api/auth/users/", {
    method: "POST",
    body: JSON.stringify({
      username,
      email,
      password,
      first_name: firstName,
      last_name: lastName,
      is_staff: Boolean(isStaff),
    }),
  });
}

export async function updateAdminUser(userId, patch) {
  return authenticatedFetch(`/api/auth/users/${userId}/`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export async function logoutUser() {
  try {
    await authenticatedFetch("/api/auth/logout/", {
      method: "POST",
      body: JSON.stringify({}),
    });
  } catch {
    // Ignore errors when session is already expired
  }
}
