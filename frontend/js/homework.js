(() => {
  const API_URL =
    window.API_BASE ||
    window.API_BASE_URL ||
    localStorage.getItem("api_base") ||
    `${window.location.protocol || "http:"}//${window.location.hostname || "127.0.0.1"}:8000`;

  function getActiveSchoolId() {
  return (
    localStorage.getItem("katheer_active_school_id") ||
    localStorage.getItem("active_school_id") ||
    sessionStorage.getItem("katheer_active_school_id") ||
    sessionStorage.getItem("active_school_id") ||
    ""
  ).toString().trim();
}

function getAuthHeaders() {
  const token =
    localStorage.getItem("access_token") ||
    localStorage.getItem("token") ||
    localStorage.getItem("al_hilal_token") ||
    sessionStorage.getItem("access_token") ||
    sessionStorage.getItem("token") ||
    sessionStorage.getItem("al_hilal_token");

    const headers = { "Content-Type": "application/json" };
    if (token) {
      headers["Authorization"] = token.startsWith("Bearer ") ? token : `Bearer ${token}`;
    }
    return headers;
  }

  function getCurrentUserRole() {
    try {
      const raw = localStorage.getItem("current_user") || localStorage.getItem("user");
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed?.role) return String(parsed.role).toLowerCase();
      }
    } catch (_) {}
    return (localStorage.getItem("user_role") || localStorage.getItem("role") || "").toLowerCase();
  }

  async function copyAssignmentText(assignment, buttonEl) {
    const dueText = assignment.due_date
      ? `\nDue: ${new Date(assignment.due_date).toLocaleString()}`
      : "";
    const subjectText = assignment.subject ? ` (${assignment.subject})` : "";
    const formatted = `${assignment.title}${subjectText}${dueText}\n\n${assignment.instructions}`;

    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(formatted);
      } else {
        const temp = document.createElement("textarea");
        temp.value = formatted;
        document.body.appendChild(temp);
        temp.select();
        document.execCommand("copy");
        document.body.removeChild(temp);
      }
      const original = buttonEl.textContent;
      buttonEl.textContent = "Copied!";
      setTimeout(() => {
        buttonEl.textContent = original;
      }, 1500);
    } catch (_) {
      alert("Could not copy automatically. You can select and copy the text box directly.");
    }
  }

  async function populateClassesIfAvailable() {
    const filterSelect = document.getElementById("homeworkClassFilter");
    const formSelect = document.getElementById("assignmentClassId");
    if (!filterSelect && !formSelect) return;

    if (Array.isArray(window.portalClasses) && window.portalClasses.length > 0) {
      window.portalClasses.forEach((cls) => {
        const id = cls.id ?? cls.class_id;
        const label = cls.name || cls.class_name || `Class #${id}`;
        if (filterSelect && !filterSelect.querySelector(`option[value="${id}"]`)) {
          filterSelect.add(new Option(label, id));
        }
        if (formSelect && !formSelect.querySelector(`option[value="${id}"]`)) {
          formSelect.add(new Option(label, id));
        }
      });
    }
  }

  async function loadAssignments() {
    const listEl = document.getElementById("homeworkList");
    if (!listEl) return;

    const classFilter = document.getElementById("homeworkClassFilter")?.value;
    const studentSelect = document.getElementById("homeworkStudentSelect");
    const studentId = studentSelect && studentSelect.value ? studentSelect.value : null;

    const params = new URLSearchParams();
    const activeSchoolId = getActiveSchoolId();
    if (activeSchoolId) params.set("school_id", activeSchoolId);
    if (studentId) params.set("student_id", studentId);
    else if (classFilter) params.set("class_id", classFilter);

    const qs = params.toString() ? `?${params.toString()}` : "";
    const headers = getAuthHeaders();
  if (!headers.Authorization) {
    listEl.innerHTML = `<p class="homework-empty">Sign in to view assignments.</p>`;
    return;
  }
  listEl.innerHTML = `<p class="homework-empty">Loading assignments...</p>`;

    try {
      const res = await fetch(`${API_URL}/assignments${qs}`, {
        headers: getAuthHeaders(),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Failed to load assignments (${res.status})`);
      }

      const items = await res.json();
      if (!Array.isArray(items) || items.length === 0) {
        listEl.innerHTML = `<p class="homework-empty">No assignments posted yet.</p>`;
        return;
      }

      listEl.innerHTML = "";
      items.forEach((item) => {
        const card = document.createElement("div");
        card.className = `assignment-card${item.completed ? " is-completed" : ""}`;

        const top = document.createElement("div");
        top.className = "assignment-top";

        const titleWrap = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = item.title;
        const meta = document.createElement("div");
        meta.className = "assignment-meta";
        const parts = [`Class #${item.class_id}`];
        if (item.subject) parts.push(`Subject: ${item.subject}`);
        if (item.due_date) parts.push(`Due: ${new Date(item.due_date).toLocaleString()}`);
        meta.textContent = parts.join(" • ");
        titleWrap.appendChild(title);
        titleWrap.appendChild(meta);

        const badge = document.createElement("span");
        badge.className = "status-badge";
        badge.textContent = item.completed ? "Completed" : "Pending";

        top.appendChild(titleWrap);
        top.appendChild(badge);

        const instructions = document.createElement("div");
        instructions.className = "assignment-instructions";
        instructions.textContent = item.instructions;

        const footer = document.createElement("div");
        footer.className = "assignment-footer";

        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "btn-secondary";
        copyBtn.textContent = "Copy Homework";
        copyBtn.addEventListener("click", () => copyAssignmentText(item, copyBtn));
        footer.appendChild(copyBtn);

        if (studentId) {
          const doneBtn = document.createElement("button");
          doneBtn.type = "button";
          doneBtn.className = "btn-primary";
          doneBtn.textContent = item.completed ? "Mark Pending" : "Mark Done";
          doneBtn.addEventListener("click", async () => {
            const toggleRes = await fetch(`${API_URL}/assignments/${item.id}/complete`, {
              method: "POST",
              headers: getAuthHeaders(),
              body: JSON.stringify({
                student_id: Number(studentId),
                completed: !item.completed,
              }),
            });
            if (toggleRes.ok) {
              loadAssignments();
            }
          });
          footer.appendChild(doneBtn);
        }

        card.appendChild(top);
        card.appendChild(instructions);
        card.appendChild(footer);
        listEl.appendChild(card);
      });
    } catch (err) {
      listEl.innerHTML = `<p class="homework-empty">${err.message}</p>`;
    }
  }

  async function handleCreateAssignment(e) {
    e.preventDefault();
    const statusEl = document.getElementById("assignmentFormStatus");
    const classId = Number(document.getElementById("assignmentClassId")?.value);
    const subject = document.getElementById("assignmentSubject")?.value.trim() || null;
    const title = document.getElementById("assignmentTitle")?.value.trim();
    const instructions = document.getElementById("assignmentInstructions")?.value.trim();
    const dueRaw = document.getElementById("assignmentDueDate")?.value;
    const dueDate = dueRaw ? new Date(dueRaw).toISOString() : null;

    if (!classId || !title || !instructions) {
      if (statusEl) statusEl.textContent = "Please fill in class, title, and instructions.";
      return;
    }

    try {
      const res = await fetch(`${API_URL}/assignments`, {
        method: "POST",
        headers: getAuthHeaders(),
        body: JSON.stringify({
          class_id: classId,
          subject,
          title,
          instructions,
          due_date: dueDate,
          is_published: true,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Error posting assignment (${res.status})`);
      }

      e.target.reset();
      if (statusEl) statusEl.textContent = "Assignment published!";
      loadAssignments();
    } catch (err) {
      if (statusEl) statusEl.textContent = err.message;
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const role = getCurrentUserRole();
    const form = document.getElementById("createAssignmentForm");
    if (form && ["teacher", "admin", "school_admin", "principal", "super_admin"].includes(role)) {
      form.style.display = "block";
      form.addEventListener("submit", handleCreateAssignment);
    }

    document.getElementById("refreshHomeworkBtn")?.addEventListener("click", loadAssignments);
    document.getElementById("homeworkClassFilter")?.addEventListener("change", loadAssignments);
    document.getElementById("homeworkStudentSelect")?.addEventListener("change", loadAssignments);

    await populateClassesIfAvailable();
    loadAssignments();
  });

  window.loadAssignments = loadAssignments;
})();
