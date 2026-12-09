import { ApiError } from "./auth.js";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

// Public calls: no staff cookies are sent, so the customer site never depends on a login.
async function publicRequest(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { cache: "no-cache", ...options });
  } catch {
    throw new ApiError("Can't reach the shop right now. Check your internet connection and try again.", 0);
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const fieldErrors = data?.field ? { [data.field]: data.detail } : {};
    const error = new ApiError(data?.detail || "Something went wrong. Please try again.", response.status, fieldErrors);
    error.code = data?.code || "error";
    throw error;
  }
  return data;
}

export function fetchOnlineMenu() {
  return publicRequest("/api/sales/online/menu/");
}

/** `form` is a FormData with name, email, items (JSON) and receipt (file). */
export async function submitOnlineOrder({ idempotencyKey, form }) {
  const response = await publicRequest("/api/sales/online/orders/", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: form,
  });
  return response;
}

export function fetchOnlineTrack(token) {
  return publicRequest(`/api/sales/online/track/${encodeURIComponent(token)}/`);
}

export function resubmitOnlineReceipt(token, file) {
  const form = new FormData();
  form.append("receipt", file, file.name);
  return publicRequest(`/api/sales/online/track/${encodeURIComponent(token)}/receipt/`, {
    method: "POST",
    body: form,
  });
}
