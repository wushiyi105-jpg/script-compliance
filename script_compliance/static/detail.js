(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (value) => String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
  let current = null;

  function fail(text) {
    const node = $("detail-error");
    node.textContent = text || "";
    node.classList.toggle("hidden", !text);
  }

  function severityTag(severity) {
    if (severity === "禁播") return "<span class='tag high'>禁播</span>";
    if (severity === "高风险") return "<span class='tag'>高风险</span>";
    return "<span class='tag'>通过</span>";
  }

  function render(review) {
    current = review;
    const facts = review.hard_facts;
    const counts = facts.counts;
    const output = review.model_output;
    const plan = review.agent_plan || {};
    $("detail-title").textContent = review.title;
    $("detail-sub").textContent = "复核编号 " + review.review_id + " · " + review.status;
    $("detail-badge").textContent = review.status === "confirmed" ? "已定稿" : "待确认";
    $("m-lines").textContent = counts.lines;
    $("m-hits").textContent = counts.hits;
    $("m-violating").textContent = counts.violating_lines;
    $("m-blocked").textContent = counts.by_severity["禁播"] || 0;
    $("summary").textContent = output.summary;

    const rewrites = {};
    output.rewrites.forEach((item) => { rewrites[item.line_id] = item; });
    const findings = {};
    output.findings.forEach((item) => { findings[item.line_id] = item; });

    document.querySelector("#comparison-table tbody").innerHTML = facts.lines.map((line) => {
      const item = rewrites[line.line_id] || {};
      const finding = findings[line.line_id] || {};
      const revised = line.required_action === "删除"
        ? "（删除，不再播报）" : esc(item.revised || "—");
      return "<tr><td><strong>" + esc(line.line_id) + "</strong><br><span class='muted'>" +
        esc(line.speaker) + "</span></td><td>" + esc(line.text) + "</td><td>" +
        (esc(line.terms.join("、")) || "无") + "</td><td>" + severityTag(line.max_severity) +
        "</td><td>" + esc(finding.action || line.required_action) + "</td><td>" + revised +
        "</td></tr>";
    }).join("");

    $("findings").innerHTML = output.findings.map((item) =>
      "<div class='action'><div class='head'><b>" + esc(item.line_id) + "</b>" +
      severityTag(item.severity) + "<span class='tag'>" + esc(item.action) + "</span></div><p>" +
      esc(item.note) + "</p><p class='muted'>命中 " + esc(item.hit_ids.join("、")) + "</p></div>"
    ).join("");

    $("hits").innerHTML = facts.lines.flatMap((line) =>
      line.hits.map((hit) =>
        "<div class='quote'><div class='head'><b>" + esc(hit.hit_id) + "</b>" +
        severityTag(hit.severity) + "<span class='tag'>" + esc(hit.category) + "</span></div>" +
        "<p class='said'>" + esc(hit.term) + "</p><p class='muted'>" + esc(line.line_id) +
        " · " + esc(hit.rule_ref) + " · 位置 " + hit.start + "–" + hit.end + "</p></div>"
      )
    ).join("");

    $("checklist").innerHTML = output.checklist.map((item) =>
      "<div class='action'><div class='head'><b>" + esc(item.rule_ref) + "</b></div><p>" +
      esc(item.statement) + "</p></div>"
    ).join("");

    $("trace").innerHTML = "<ol>" + (plan.trace || []).map((step) =>
      "<li><b>" + esc(step.action === "tool" ? step.tool : "final") + "</b>（" +
      (step.ok ? "成功" : "失败") + "）：" + esc(step.reason || "") +
      (step.observation_sha256 ? "<br><small class='muted'>观测 " +
        esc(step.observation_sha256.slice(0, 12)) + "…</small>" : "") +
      (step.error ? "<br><small class='muted'>" + esc(step.error) + "</small>" : "") + "</li>"
    ).join("") + "</ol><p class='muted'>" + (plan.step_count || 0) + " 步，" +
      (plan.tool_calls || 0) + " 次工具调用。</p>";

    $("digests").innerHTML =
      "<dt>input</dt><dd>" + esc(review.input_sha256) + "</dd>" +
      "<dt>原模型稿</dt><dd>" + esc(review.original_output_sha256) + "</dd>" +
      "<dt>编辑终稿</dt><dd>" + esc(review.model_output_sha256) + "</dd>" +
      "<dt>编辑条数</dt><dd>" + esc((review.edit_log || []).length) + "</dd>" +
      "<dt>facts</dt><dd>" + esc(review.hard_facts_sha256) + "</dd>" +
      "<dt>plan</dt><dd>" + esc(review.plan_sha256 || "—") + "</dd>" +
      "<dt>final</dt><dd>" + esc(review.final_sha256) + "</dd>" +
      "<dt>门禁</dt><dd>" + review.gate.checks.length + " 项全过</dd>";
  }

  async function load() {
    const response = await fetch("/reviews/" + encodeURIComponent(window.REVIEW_ID));
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      fail(body.detail || "对照稿不存在");
      return;
    }
    render(body);
  }

  async function confirmReview() {
    if (!current) return;
    const response = await fetch("/reviews/" + encodeURIComponent(current.review_id) + "/confirm", {
      method: "POST",
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      fail(body.detail || "确认失败");
      return;
    }
    fail("");
    await load();
  }

  async function exportCard() {
    if (!current) return;
    const response = await fetch("/reviews/" + encodeURIComponent(current.review_id) + "/card");
    const text = await response.text();
    const blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = current.review_id + ".md";
    link.click();
    URL.revokeObjectURL(link.href);
  }

  $("confirm-review").addEventListener("click", confirmReview);
  $("export-card").addEventListener("click", exportCard);
  load();
})();
