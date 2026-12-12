const el = (id) => document.getElementById(id),
  member = el("member"),
  task = el("task"),
  msg = el("msg");
const label = (x) =>
  x.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
const node = (name, text) => {
  const n = document.createElement(name);
  if (text != null) n.textContent = text;
  return n;
};
let state, group, selected;
function options(box, items, prev) {
  box.replaceChildren(...items.map(([id, title]) => new Option(title, id)));
  if (items.some((i) => i[0] === prev)) box.value = prev;
}
function show() {
  selected = state.members.find((x) => x.id === member.value)?.data || {};
  const groups = [...new Set(Object.values(state.forms).map((x) => x.group))];
  if (!groups.includes(group))
    group = groups.includes("Clinical") ? "Clinical" : groups[0];
  el("tabs").replaceChildren(
    ...groups.map((x) => {
      const b = node("button", x);
      if (x === group) b.className = "primary";
      b.onclick = () => {
        group = x;
        msg.textContent = "";
        show();
      };
      return b;
    }),
  );
  el("group").textContent = group;
  options(
    task,
    Object.entries(state.forms)
      .filter(([k, v]) => v.group === group)
      .map(([k]) => [k, label(k)]),
    task.value,
  );
  inputs();
  records();
}
function describe(obj) {
  const list = node("dl");
  for (const [k, v] of Object.entries(obj)) {
    if (v && typeof v === "object") {
      const sub = node("details"),
        count = Array.isArray(v) ? " · " + v.length : "";
      sub.append(
        node(
          "summary",
          Array.isArray(obj)
            ? [
                v.name || v.kind || v.category || v.id || Number(k) + 1,
                v.status || v.day || v.at,
              ]
                .filter(Boolean)
                .join(" · ")
            : label(k) + count,
        ),
        describe(v),
      );
      list.append(sub);
    } else
      list.append(
        node("dt", label(k)),
        node(
          "dd",
          ["amount", "total", "deposit", "cost", "authorized"].includes(k) &&
            typeof v === "number"
            ? "$" + (v / 100).toFixed(2)
            : (v ?? "—"),
        ),
      );
  }
  return list;
}
function records() {
  const out = el("records"),
    term = el("search").value.toLowerCase();
  out.replaceChildren();
  function add(title, v, open = false) {
    if (!(title + JSON.stringify(v)).toLowerCase().includes(term)) return;
    const d = node("details");
    d.open = open;
    d.append(node("summary", title), describe(v));
    out.append(d);
  }
  if (state.emergencies?.length)
    add(
      "Responder queue · " + state.emergencies.length,
      state.emergencies,
      true,
    );
  if (
    ["Settlement", "Network", "Business", "Connections", "Governance"].includes(
      group,
    ) &&
    state.operations
  ) {
    add("Partner activity", state.operations);
    if (group === "Settlement") add("Ledger totals · USD cents", state.journal);
    if (group === "Business") {
      add("Enrollment pipeline", state.leads);
      add(
        "Residential orders",
        state.homes.flatMap((h) => h.orders || []),
      );
    }
  }
  if (group === "Settlement")
    for (const link of selected.payment_links || []) {
      if (link.url?.startsWith("https://checkout.stripe.com/")) {
        const a = node("a", "Open test checkout · " + link.invoice);
        a.href = link.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        out.append(a);
      }
    }
  if (group === "Living")
    for (const h of state.homes)
      add(
        h.name +
          " · " +
          h.city +
          " · $" +
          h.monthly +
          "/mo · " +
          (h.open ? h.available + " beds available" : "On hold"),
        h,
      );
  if (["Visits", "Quality", "Network"].includes(group))
    for (const p of state.providers)
      add(p.name + " · " + (p.verified ? "Verified" : "Review required"), p);
  for (const [k, v] of Object.entries(selected))
    add(
      label(k) + (Array.isArray(v) ? " · " + v.length : ""),
      v && typeof v === "object" ? v : { value: v },
      ["visit", "residence", "invoices", "cases", "records"].includes(k),
    );
  if (!out.children.length) out.textContent = "No matching records.";
}
function inputs() {
  const f = state.forms[task.value],
    wrap = el("inputs");
  wrap.replaceChildren();
  const hints = {
    destination: "Registered Stripe test account acct_…",
    service: "Match the service on the booking",
    radius_km: "Maximum travel radius in km",
    reading_time: "Timestamp shown in recent readings",
    device: "Registered gateway device ID",
    scheduled_time: "Local ISO date and time with +01:00",
    references: "Three reference IDs separated by commas",
    period: "YYYY-MM",
    start: "2027-01-01T08:00+01:00",
    end: "2027-01-01T16:00+01:00",
    payer: "Sponsor identity subject",
    deposit_USD: "Use 0 for a single payment",
    identity_reference: "Identity check reference",
    FHIR_JSON: "Patient-linked FHIR R4 resource",
    agreement: "Approved external payment agreement reference",
  };
  const lists = {
    operation: (state.operations || []).filter((x) => x.state === "blocked"),
    lead: (state.leads || []).filter((x) => x.state === "Invited"),
    emergency: state.emergencies || [],
    availability: state.providers.flatMap((x) => x.availability || []),
    order_id: state.homes.flatMap((x) => x.orders || []),
    visit: (selected.visit_receipts || []).map((v) => ({
      id: v.receipt,
      name: v.date,
    })),
    dependent: state.members,
    order: selected.orders || [],
    home: state.homes,
    provider: state.providers,
    case: selected.cases || [],
    proposal: selected.proposals || [],
    invoice: selected.invoices || [],
    record: selected.records || [],
  };
  const fields = [...f.fields];
  if (state.role === "demo" && task.value === "vote") fields.push("payer");
  for (const key of fields) {
    const l = node("label", label(key));
    let choices =
      f.choices[key]?.map((x) => [x, x]) ||
      lists[key]?.map((x) => [
        x.id,
        [
          x.medicine || x.name || x.kind || x.purpose || x.severity || x.payer,
          x.due,
          x.amount ? "$" + (x.amount / 100).toFixed(2) : "",
          x.status,
          x.id,
        ]
          .filter(Boolean)
          .join(" · "),
      ]);
    if (key === "payer" && task.value === "vote")
      choices = (selected.pledges || []).map((x) => [x.payer, x.payer]);
    const n = node(
      choices
        ? "select"
        : ["FHIR_JSON", "note", "report", "message", "tasks"].includes(key)
          ? "textarea"
          : "input",
    );
    if (choices) options(n, [["", "Choose " + label(key)], ...choices]);
    else if (key.endsWith("_date") || key.endsWith("_expiry")) n.type = "date";
    n.name = key;
    n.required = true;
    n.placeholder =
      task.value === "score" && key !== "provider" ? "0–100" : hints[key] || "";
    l.append(n);
    wrap.append(l);
  }
  if (task.value === "arrive") {
    const b = node("button", "Use current GPS");
    b.type = "button";
    b.onclick = () =>
      navigator.geolocation.getCurrentPosition(
        ({ coords }) => {
          for (const k of ["latitude", "longitude"])
            el("run").elements[k].value = coords[k];
        },
        () => (msg.textContent = "Location unavailable."),
        { enableHighAccuracy: true },
      );
    wrap.append(b);
  }
  el("submit").textContent = label(task.value);
}
async function sync(fields) {
  el("submit").disabled = true;
  try {
    const res = await fetch(
      "/desk",
      fields
        ? {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "Idempotency-Key": crypto.randomUUID(),
            },
            body: JSON.stringify({
              action: task.value,
              fields,
              rev: state.rev,
            }),
          }
        : {},
    );
    if (res.status === 401) {
      location.assign("/login?desk=1");
      return;
    }
    const x = await res.json().catch(() => ({}));
    if (!res.ok)
      throw Error(
        x.error || "Access or payment required. Check your assignment.",
      );
    state = x;
    el("out").hidden = x.role === "demo";
    el("back").hidden = x.role === "facility";
    el("role").textContent =
      x.role === "demo" ? "Sandbox · simulated services only" : label(x.role);
    options(
      member,
      x.members.map((m) => [m.id, m.name]),
      member.value,
    );
    el("stats").replaceChildren(
      ...Object.entries(x.metrics).map(([k, v]) => {
        const a = node("article", k);
        a.append(node("strong", v));
        return a;
      }),
    );
    show();
    el("response").hidden = !state.emergencies?.length;
    el("response").textContent =
      "Open responder cases · " +
      (state.emergencies?.length || 0) +
      " · Follow the local emergency procedure now. A queued request does not confirm dispatch.";
    msg.textContent = fields ? "Saved · revision " + state.rev : "";
  } catch (e) {
    msg.textContent = e.message;
  } finally {
    el("submit").disabled = false;
  }
}
el("run").onsubmit = (e) => {
  e.preventDefault();
  sync({ ...Object.fromEntries(new FormData(e.target)), id: member.value });
};
el("refresh").onclick = () => sync();
el("out").onclick = async () => {
  await fetch("/logout", { method: "POST" });
  location.reload();
};
el("search").oninput = records;
member.onchange = () => {
  msg.textContent = "";
  show();
};
task.onchange = () => {
  msg.textContent = "";
  inputs();
};
sync();

// Update the urgent indicator without discarding an unfinished form.
setInterval(async () => {
  if (!["admin", "demo"].includes(state?.role)) return;
  const status = el("response");
  try {
    const res = await fetch("/response-board", { cache: "no-store" });
    if (res.status === 401) {
      location.replace("/login?desk=1");
      return;
    }
    if (!res.ok) throw Error();
    const { cases } = await res.json();
    status.hidden = !cases.length;
    status.textContent =
      "Open responder cases · " +
      cases.length +
      " · Refresh and open Governance. Follow your local emergency procedure immediately.";
  } catch {
    status.hidden = false;
    status.textContent =
      "Response board offline. Use your local escalation procedure.";
  }
}, 10000);
