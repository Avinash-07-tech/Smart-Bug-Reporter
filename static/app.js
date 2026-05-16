const form = document.querySelector("#issueForm");
const issuesEl = document.querySelector("#issues");
const messageEl = document.querySelector("#formMessage");
const filterEl = document.querySelector("#filter");

let issues = [];

const formatDate = (value) =>
  new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
}

function severityClass(severity) {
  return `severity-${severity.toLowerCase()}`;
}

function visibleIssues() {
  const filter = filterEl.value;
  if (filter === "All") return issues;
  if (filter === "High") return issues.filter((issue) => issue.severity === "High");
  return issues.filter((issue) => issue.status === filter);
}

function updateStats() {
  document.querySelector("#statTotal").textContent = issues.length;
  document.querySelector("#statOpen").textContent = issues.filter((issue) => issue.status === "Open").length;
  document.querySelector("#statProgress").textContent = issues.filter(
    (issue) => issue.status === "In Progress",
  ).length;
  document.querySelector("#statHigh").textContent = issues.filter((issue) => issue.severity === "High").length;
}

function renderIssues() {
  updateStats();
  const list = visibleIssues();
  if (!list.length) {
    issuesEl.innerHTML = `<div class="empty">No issues match this view yet.</div>`;
    return;
  }

  issuesEl.innerHTML = list
    .map(
      (issue) => `
        <article class="issue" data-id="${issue.id}" data-severity="${issue.severity}">
          <div class="issue-title">
            <h3>${escapeHtml(issue.title)}</h3>
            <span class="issue-meta">#${issue.id}</span>
          </div>
          <p>${escapeHtml(issue.summary)}</p>
          <div class="badge-row">
            <span class="badge ${severityClass(issue.severity)}">${issue.severity}</span>
            <span class="badge status">${issue.status}</span>
            <span class="issue-meta">By ${escapeHtml(issue.reporter)} · ${formatDate(issue.createdAt)}</span>
          </div>
          <div class="issue-actions">
            ${["Open", "In Progress", "Resolved"]
              .map(
                (status) => `
                  <button class="${issue.status === status ? "active" : ""}" data-status="${status}">
                    ${status}
                  </button>
                `,
              )
              .join("")}
          </div>
        </article>
      `,
    )
    .join("");
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => {
    const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" };
    return entities[char];
  });
}

async function loadIssues() {
  issues = await api("/api/issues");
  renderIssues();
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector("button");
  const formData = new FormData(form);
  const payload = Object.fromEntries(formData.entries());

  button.disabled = true;
  messageEl.textContent = "Analyzing issue...";
  try {
    const issue = await api("/api/issues", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    issues = [issue, ...issues];
    form.reset();
    messageEl.textContent = `Created #${issue.id}. AI classified it as ${issue.severity}.`;
    renderIssues();
  } catch (error) {
    messageEl.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

issuesEl.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-status]");
  if (!button) return;

  const article = button.closest(".issue");
  const id = Number(article.dataset.id);
  const status = button.dataset.status;
  const updated = await api(`/api/issues/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });

  issues = issues.map((issue) => (issue.id === id ? updated : issue));
  renderIssues();
});

filterEl.addEventListener("change", renderIssues);
loadIssues().catch((error) => {
  issuesEl.innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
});
