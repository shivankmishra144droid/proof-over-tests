const demo = document.getElementById("demo");
const bug = demo.dataset.bug;
const slips = document.getElementById("receipts");
const form = document.getElementById("refund");
const note = document.getElementById("note");
const run = document.getElementById("run");
const outcome = document.getElementById("outcome");
let steps = demo.dataset.steps.split(",");

form.hidden = run.hidden = false;

async function show(next) {
  if (next.length > 8) {
    note.textContent = "That's the limit of eight refunds. Start over to try more.";
    return;
  }
  try {
    const reply = await fetch(`/demo/receipts?bug=${bug}&steps=${next.join(",")}`);
    if (!reply.ok) throw new Error(reply.status);
    slips.innerHTML = await reply.text();
    slips.classList.add("fresh");
    steps = next;
    note.textContent = "Try a refund. Both versions run for real.";
  } catch {
    note.textContent = "No answer from the server. Wait a few seconds and press again.";
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  show([...steps, String(Math.round(form.amount.valueAsNumber * 100))]);
});
document.getElementById("again").addEventListener("click", () => {
  if (steps.length) show([...steps, "again"]);
  else note.textContent = "Make a refund first, then send it again.";
});
document.getElementById("clear").addEventListener("click", () => show([]));

run.addEventListener("click", async () => {
  const rows = [...document.querySelectorAll(".rules li")];
  run.disabled = true;
  outcome.textContent = "";
  rows.forEach((row) => { row.className = ""; row.lastElementChild.textContent = ""; });
  let failed = 0;
  try {
    for (const [i, row] of rows.entries()) {
      row.className = "running";
      row.lastElementChild.textContent = "Running";
      const reply = await fetch(`/demo/test?bug=${bug}&rule=${i + 1}`);
      if (!reply.ok) throw new Error(reply.status);
      const { passed } = await reply.json();
      row.className = passed ? "passed" : "failed";
      row.lastElementChild.textContent = passed ? "Passed" : "Failed";
      failed += passed ? 0 : 1;
    }
    outcome.textContent = failed
      ? `Caught. ${failed} of ${rows.length} tests failed on the broken code.`
      : "Missed. Every test passed on the broken code.";
  } catch {
    rows.forEach((row) => { if (!/passed|failed/.test(row.className)) { row.className = ""; row.lastElementChild.textContent = ""; } });
    outcome.textContent = "The tests stopped part-way. Press the button to run them again.";
  }
  run.disabled = false;
  run.textContent = "Run them again";
});

// The planted line writes itself in once, when the code first comes into view.
const code = document.getElementById("code");
code.classList.add("wait");
new IntersectionObserver((seen, watcher) => {
  if (!seen.some((entry) => entry.isIntersecting)) return;
  code.classList.replace("wait", "ready");
  watcher.disconnect();
}, { threshold: 0.4 }).observe(code);
