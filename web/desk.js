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
let state,
  group,
  selected,
  reviewMode = "allreviews";
function queue() {
  const box = el("oversight"),
    list = el("work");
  box.hidden = !state?.review_queue;
  list.replaceChildren();
  if (box.hidden) return;
  for (const mode of ["allreviews", "mine", "past"]) {
    el(mode).setAttribute("aria-pressed", String(mode === reviewMode));
    el(mode).onclick = () => {
      reviewMode = mode;
      queue();
    };
  }
  const history = reviewMode === "past";
  const jobs = history
    ? state.decisions
    : state.review_queue.filter((x) => reviewMode !== "mine" || x.enabled);
  el("total").textContent = String(jobs.length);
  for (const x of jobs) {
    const row = node("div");
    row.className = "reviewrow";
    const mid = history ? x.subject : x.member;
    const name =
      state.members.find((m) => m.id === mid)?.name || mid || "Network";
    const area = node("span", history ? "#" + x.revision : x.area);
    area.className = x.urgent ? "urgentflag" : "areaflag";
    const content = node("div");
    content.append(node("strong", history ? label(x.action) : x.title));
    const info = history
      ? [
          name,
          x.target !== mid ? x.target : "",
          x.actor,
          x.authority,
          new Date(x.at * 1000).toLocaleString(),
        ]
      : [name, x.detail];
    content.append(node("p", info.filter(Boolean).join(" · ")));
    row.append(area, content);
    if (history) {
      if (Object.keys(x.summary).length) {
        const details = node("details");
        details.append(node("summary", "Details"), describe(x.summary));
        content.append(details);
      }
    } else {
      const b = node("button", x.enabled ? label(x.action) : "Restricted");
      b.disabled = !x.enabled;
      b.onclick = () => {
        if (state.members.some((m) => m.id === mid)) member.value = mid;
        group = state.forms[x.action].group;
        task.value = "";
        el("search").value = "";
        show();
        task.value = x.action;
        inputs();
        for (const [key, value] of Object.entries(x.fields)) {
          const field = el("run").elements.namedItem(key);
          if (field) field.value = value;
        }
        msg.textContent = "";
        task.focus();
        el("group").scrollIntoView({ block: "start" });
      };
      row.append(b);
    }
    list.append(row);
  }
  if (!jobs.length)
    list.append(
      node(
        "p",
        history
          ? "No decisions recorded yet."
          : "No outstanding reviews in this view.",
      ),
    );
}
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
    recipient: "Keycloak subject of the incoming responder",
    offline_reference: "Verified external contact or handoff reference",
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
    hold: state.holds?.[member.value] ? [state.holds[member.value]] : [],
    operation:
      task.value === "resume"
        ? (state.operations || []).filter((x) => x.state === "blocked")
        : (state.review_queue || [])
            .filter((x) => x.action === task.value)
            .map((x) => ({ id: x.fields.operation, name: x.title })),
    lead: (state.leads || []).filter((x) => x.state === "Invited"),
    emergency: (state.emergencies || []).filter(
      (e) => e.member === member.value,
    ),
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
  const help = {
    hold_transfers:
      "Stops new approvals and unattempted caregiver transfers for this member. Check any in-flight transfers separately.",
    lift_hold:
      "Removing the hold leaves each transfer awaiting separate reapproval.",
    restore_transfer:
      "Confirm the held transfer and its authorized amount before returning it to the worker.",
    offer_handoff: "You remain responsible until the named responder accepts.",
    fallback_close:
      "Verify help independently first. Closing cannot recall a dispatch already sent.",
    review_exception:
      "Log the partner investigation. This will not retry the operation or mark it successful.",
    release_transfer:
      "Check that the payment and destination belong to the selected visit. Test transfers only.",
    close_call:
      "Confirm the actual handoff directly. A partner receipt alone does not establish arrival.",
    resolve:
      "Review the investigation and corrective action before closing the case.",
  };
  el("guard").hidden = !help[task.value];
  el("guard").textContent = help[task.value] || "";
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
    if (res.status === 403) {
      el("oversight").hidden = true;
      el("records").replaceChildren();
      el("inputs").replaceChildren();
      state = undefined;
      throw Error("Access denied. Refresh to reload your available actions.");
    }
    if (!res.ok)
      throw Error(
        x.error || "Access or payment required. Check your assignment.",
      );
    state = x;
    el("connections").hidden=!["admin","demo"].includes(x.role);
    if(el("connections").open)loadStatus()
    queue();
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
    el("submit").disabled = !state;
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

async function loadStatus(){
 const out=el("services")
 out.replaceChildren(node("p","Checking delivery status…"))
 try{
 const res=await fetch("/integration-status",{cache:"no-store"})
 if(!res.ok)throw Error()
 const data=await res.json()
 out.replaceChildren(node("p",data.enabled.length?"Enabled destinations • "+data.enabled.join(", "):"No outbound integration enabled."))
 for(const w of data.warnings)out.append(node("strong",w),node("br"))
 for(const [k,v] of Object.entries(data.heartbeats))out.append(node("p",label(k)+" · last cycle "+new Date(v*1000).toLocaleString()))
 for(const row of data.delivery)out.append(node("p",row.destination+" · "+row.state+" · "+row.count+" · "+new Date(row.latest_update*1000).toLocaleString()))
 out.append(node("p","Journal entries without a TigerBeetle delivery record · "+data.untracked_journals))
 for(const row of data.exceptions){
  const wrapper=node("div")
  wrapper.append(node("p",row.destination+" · "+row.error+" · "+row.source))
  if(data.can_retry){
   const ticket=node("input"),b=node("button","Retry this delivery")
   ticket.placeholder="Incident ticket reference"
   ticket.setAttribute("aria-label","Incident ticket reference")
   b.onclick=async()=>{
    if(!ticket.value.trim()){ticket.focus();return}
    b.disabled=true
    try{
     const result=await fetch("/integration-retry",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({destination:row.destination,source:row.source,ticket:ticket.value})})
     if(!result.ok)throw Error()
     await loadStatus()
    }catch{wrapper.append(node("p","Retry not confirmed. Refresh before acting."))}
   }
   wrapper.append(ticket,b)
  }
  out.append(wrapper)
 }
 }catch{out.replaceChildren(node("p","Status unavailable. Check your access and service health."))}
}
el("connections").ontoggle=()=>{if(el("connections").open)loadStatus()}
