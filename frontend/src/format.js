export function formatOutput(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

export function statusLabel(status) {
  if (status === "confirmed_by_brand") return "Confirmed by brand";
  if (status === "claimed_by_customer") return "Claimed by customer";
  return status || "Unknown";
}

export function totalRecords(count) {
  if (!count) return 0;
  return Object.values(count).reduce((sum, n) => sum + (Number(n) || 0), 0);
}

export function describeStep(step) {
  const agent = step.agent || "step";
  if (agent === "router") {
    return {
      title: `Router: ${step.route || "?"}`,
      detail: step.forget_scope && step.forget_scope !== "none"
        ? `forget_scope: ${step.forget_scope}` : "",
      tone: step.route === "forget_me" ? "warn" : "info",
    };
  }
  if (agent === "memory") {
    return {
      title: `Memory tool: ${step.tool || "?"}`,
      detail: `${formatOutput(step.args)} → ${formatOutput(step.output)}`,
      tone: String(step.output || "").startsWith("refused") ? "warn" : "info",
    };
  }
  if (agent === "support") {
    return {
      title: `Support agent (knows: ${step.knows ? "yes" : "no"})`,
      detail: `Evidence: ${step.evidence || "none"}`,
      tone: "info",
    };
  }
  if (agent === "checker") {
    const problems = step.problems || [];
    return {
      title: problems.length ? `Checker refused (${problems.length})`
        : "Checker: accepted",
      detail: problems.map((p) => `• ${p}`).join("\n"),
      tone: problems.length ? "bad" : "good",
    };
  }
  if (agent === "orchestrator") {
    if (step.handoff) {
      return {
        title: "Escalated to a human",
        detail: (step.handoff.why || []).join("; "),
        tone: "warn",
      };
    }
    return {
      title: step.tool ? `Orchestrator: ${step.tool}` : `Orchestrator: ${step.route}`,
      detail: formatOutput(step.output),
      tone: "info",
    };
  }
  return { title: agent, detail: formatOutput(step), tone: "info" };
}

export function traceSummary(trace) {
  const steps = trace || [];
  const router = steps.find((s) => s.agent === "router");
  const tools = steps.filter((s) => s.tool).map((s) => s.tool);
  const checkers = steps.filter((s) => s.agent === "checker");
  const lastChecker = checkers[checkers.length - 1];
  return {
    route: router?.route || null,
    tools,
    verdict: lastChecker
      ? (lastChecker.problems?.length ? "Refused" : "Accepted")
      : "No checker step",
  };
}
