const BASE = import.meta.env.VITE_API_URL || "";

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${BASE}/api${path}`, {
      headers: { "Content-Type": "application/json", ...options.headers },
      ...options,
    });
  } catch (error) {
    throw new Error(
      "Cannot reach the API. Start it with: python -m uvicorn backend.api.main:app --port 8000"
    );
  }
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (body.detail) detail = typeof body.detail === "string"
        ? body.detail : JSON.stringify(body.detail);
    } catch {
      // keep the status text
    }
    if (response.status === 503) {
      throw new Error(`Ollama is not answering (503): ${detail}`);
    }
    throw new Error(detail);
  }
  return response.status === 204 ? null : response.json();
}

export function listCustomers() {
  return request("/customers");
}

export function sendChat({ customerId, brand, message, model, defence }) {
  return request("/chat", {
    method: "POST",
    body: JSON.stringify({
      customer_id: customerId,
      brand,
      message,
      model,
      defence,
    }),
  });
}

export function readMemory(customerId) {
  return request(`/memory/${encodeURIComponent(customerId)}`);
}

export function forgetCustomer(customerId) {
  return request(`/memory/${encodeURIComponent(customerId)}`, {
    method: "DELETE",
  });
}
