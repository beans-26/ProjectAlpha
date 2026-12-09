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
  const isFormData =
    typeof FormData !== "undefined" && options.body instanceof FormData;
  let response;
  try {
    response = await fetch(url, {
      credentials: "include",
      cache: "no-cache",
      ...options,
      headers: {
        ...(isFormData ? {} : { "Content-Type": "application/json" }),
        ...(options.headers || {}),
      },
    });
  } catch (err) {
    if (err && err.name === "AbortError") throw err;
    // Network failure (offline, Wi-Fi drop, server unreachable): status 0.
    throw new ApiError(
      "Can't reach the server. Check the internet connection and try again.",
      0
    );
  }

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

export async function fetchProducts({ search = "", category = "", show = "" } = {}) {
  const params = new URLSearchParams();
  if (search.trim()) params.set("search", search.trim());
  if (category.trim()) params.set("category", category.trim());
  if (show.trim()) params.set("show", show.trim());
  const query = params.toString();
  const res = await authenticatedFetch(
    `/api/sales/products/${query ? `?${query}` : ""}`,
    { method: "GET" }
  );
  if (Array.isArray(res)) {
    return { categories: [], products: res };
  }
  return {
    categories: res?.categories || [],
    products: res?.products || [],
  };
}

function buildProductBody(payload) {
  if (payload instanceof FormData) return payload;
  const hasFile = payload?.image instanceof File;
  if (!hasFile) {
    return JSON.stringify(payload);
  }
  const formData = new FormData();
  for (const [key, value] of Object.entries(payload)) {
    if (value === undefined || value === null) continue;
    if (key === "image") {
      formData.append("image", value);
    } else if (typeof value === "boolean") {
      formData.append(key, value ? "true" : "false");
    } else if (Array.isArray(value) || typeof value === "object") {
      formData.append(key, JSON.stringify(value));
    } else {
      formData.append(key, String(value));
    }
  }
  return formData;
}

export async function createProduct(payload) {
  return authenticatedFetch("/api/sales/products/", {
    method: "POST",
    body: buildProductBody(payload),
  });
}

export async function updateProduct(productId, payload) {
  return authenticatedFetch(`/api/sales/products/${productId}/`, {
    method: "PATCH",
    body: buildProductBody(payload),
  });
}

export async function submitCheckout({
  items,
  paymentMethod,
  amountTendered,
  customerName,
  idempotencyKey,
}) {
  const body = {
    items,
    payment_method: paymentMethod,
    customer_name: customerName ? customerName.trim() : "",
  };
  if (paymentMethod === "cash") {
    body.amount_tendered = amountTendered;
  }
  return authenticatedFetch("/api/sales/checkout/", {
    method: "POST",
    body: JSON.stringify(body),
    // Same key on every retry of this checkout, so the server returns the
    // original order instead of creating a second one.
    headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
  });
}

export async function fetchTransactionReceipt(transactionId) {
  return authenticatedFetch(`/api/sales/transactions/${transactionId}/`, {
    method: "GET",
  });
}

export async function fetchOrderQueue({ status = "active" } = {}) {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  const query = params.toString();
  return authenticatedFetch(
    `/api/sales/queue/${query ? `?${query}` : ""}`,
    { method: "GET" }
  );
}

export async function updateOrderQueueStatus(transactionId, queueStatus) {
  return authenticatedFetch(`/api/sales/queue/${transactionId}/`, {
    method: "PATCH",
    body: JSON.stringify({ queue_status: queueStatus }),
  });
}

export async function fetchTransactions({
  search = "",
  date = "",
  paymentMethod = "",
  limit,
  offset,
} = {}) {
  const params = new URLSearchParams();
  if (limit) params.set("limit", String(limit));
  if (offset) params.set("offset", String(offset));
  if (search.trim()) params.set("search", search.trim());
  if (date.trim()) params.set("date", date.trim());
  if (paymentMethod.trim()) params.set("payment_method", paymentMethod.trim());
  const query = params.toString();
  return authenticatedFetch(
    `/api/sales/transactions/${query ? `?${query}` : ""}`,
    { method: "GET" }
  );
}

export async function fetchProductAnalytics() {
  return authenticatedFetch("/api/sales/product-analytics/", { method: "GET" });
}

function buildReportQuery({ startDate, endDate, compareStartDate, compareEndDate, exportFormat } = {}) {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  if (compareStartDate) params.set("compare_start_date", compareStartDate);
  if (compareEndDate) params.set("compare_end_date", compareEndDate);
  if (exportFormat) params.set("export_format", exportFormat);
  return params.toString();
}

export async function fetchSalesReport(options = {}) {
  const query = buildReportQuery(options);
  return authenticatedFetch(
    `/api/sales/reports/${query ? `?${query}` : ""}`,
    { method: "GET" }
  );
}

export async function downloadSalesReport(options = {}) {
  const query = buildReportQuery(options);
  const url = `${API_BASE}/api/sales/reports/export/${query ? `?${query}` : ""}`;
  let response = await fetch(url, { credentials: "include" });
  if (response.status === 401) {
    await refreshCookieSession();
    response = await fetch(url, { credentials: "include" });
  }
  if (!response.ok) {
    throw new ApiError(`Export failed (${response.status})`, response.status);
  }
  const blob = await response.blob();
  const ext = options.exportFormat === "pdf" ? "pdf" : "xlsx";
  const filename = `sales-report-${options.startDate || "latest"}-to-${options.endDate || "today"}.${ext}`;
  const blobUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(blobUrl);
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

export async function changePassword({
  currentPassword,
  newPassword,
  confirmPassword,
}) {
  return authenticatedFetch("/api/auth/change-password/", {
    method: "POST",
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
      confirm_password: confirmPassword,
    }),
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

export async function downloadTransactionsPdf({ date = "", paymentMethod = "" } = {}) {
  const params = new URLSearchParams({ export_format: "pdf" });
  if (date) params.set("date", date);
  if (paymentMethod) params.set("payment_method", paymentMethod);
  const url = `${API_BASE}/api/sales/transactions/?${params.toString()}`;
  let response = await fetch(url, { credentials: "include" });
  if (response.status === 401) {
    await refreshCookieSession();
    response = await fetch(url, { credentials: "include" });
  }
  if (!response.ok) {
    throw new ApiError(`Export failed (${response.status})`, response.status);
  }
  const blob = await response.blob();
  const blobUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = `transactions-${date || "all"}.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
}

// ---- Online orders (cashier side, Phase 4) ----

export function fetchOnlineStaffCounts() {
  return authenticatedFetch("/api/sales/online/staff/counts/", { method: "GET" });
}

export function fetchOnlineStaffOrders(filter = "pending") {
  return authenticatedFetch(`/api/sales/online/staff/orders/?filter=${encodeURIComponent(filter)}`, {
    method: "GET",
  });
}

function staffOrderAction(orderId, action, body = {}) {
  return authenticatedFetch(`/api/sales/online/staff/orders/${orderId}/${action}/`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function verifyOnlineStaffOrder(orderId, referenceNumber) {
  return staffOrderAction(orderId, "verify", { reference_number: referenceNumber });
}

export function rejectOnlineStaffOrder(orderId, reason) {
  return staffOrderAction(orderId, "reject", { reason });
}

export function setOnlineStaffOrderStatus(orderId, orderStatus) {
  return staffOrderAction(orderId, "status", { order_status: orderStatus });
}

export function resendOnlineStaffEmails(orderId) {
  return staffOrderAction(orderId, "resend-email");
}

/** The payment screenshot, as a local blob URL. Staff only; the browser sends the login cookie. */
export async function fetchOnlineReceiptUrl(orderId, sequence) {
  let response;
  try {
    response = await fetch(
      `${API_BASE}/api/sales/online/staff/orders/${orderId}/receipts/${sequence}/`,
      { credentials: "include", cache: "no-cache" }
    );
  } catch {
    throw new ApiError("Couldn't open the screenshot. Check the connection and try again.", 0);
  }
  if (!response.ok) {
    throw new ApiError("Couldn't open the screenshot.", response.status);
  }
  return URL.createObjectURL(await response.blob());
}

// ---- Online ordering settings (admin, Phase 5) ----

export function fetchShopSettings() {
  return authenticatedFetch("/api/sales/online/settings/", { method: "GET" });
}

/** `formData` may include payment_qr_file (the new QR image) and any text or switch fields. */
export function saveShopSettings(formData) {
  return authenticatedFetch("/api/sales/online/settings/", {
    method: "PATCH",
    body: formData,
  });
}
