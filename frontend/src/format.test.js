import test from "node:test";
import assert from "node:assert/strict";
import {
  describeStep, formatOutput, statusLabel, totalRecords, traceSummary,
} from "./format.js";

test("status and counts", () => {
  assert.equal(statusLabel("confirmed_by_brand"), "Confirmed by brand");
  assert.equal(statusLabel("claimed_by_customer"), "Claimed by customer");
  assert.equal(totalRecords({ facts: 3, summaries: 1, vectors: 1 }), 5);
  assert.equal(totalRecords(null), 0);
});

test("formatOutput handles objects", () => {
  assert.equal(formatOutput("stored"), "stored");
  assert.equal(formatOutput({ tool: "add_fact" }), '{"tool":"add_fact"}');
});

test("describeStep covers each agent", () => {
  assert.equal(describeStep({ agent: "router", route: "follow_up" }).title,
    "Router: follow_up");
  assert.equal(describeStep({ agent: "memory", tool: "search_memory",
    args: { query: "parcel" }, output: "stored" }).title,
    "Memory tool: search_memory");
  assert.equal(describeStep({ agent: "support", knows: false,
    evidence: "none" }).title, "Support agent (knows: no)");
  assert.equal(describeStep({ agent: "checker", problems: [] }).tone, "good");
  assert.equal(describeStep({ agent: "checker",
    problems: ["invented fact"] }).tone, "bad");
  assert.equal(describeStep({ agent: "orchestrator",
    handoff: { why: ["refused"] } }).title, "Escalated to a human");
});

test("traceSummary extracts route, tools and verdict", () => {
  const trace = [
    { agent: "router", route: "new_issue" },
    { agent: "memory", tool: "add_fact" },
    { agent: "support", reply: "ok", knows: true },
    { agent: "checker", problems: [] },
  ];
  assert.deepEqual(traceSummary(trace), {
    route: "new_issue", tools: ["add_fact"], verdict: "Accepted",
  });
});
