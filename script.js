const taskForm = document.querySelector("#taskForm");
const taskInput = document.querySelector("#taskInput");
const taskList = document.querySelector("#taskList");
const emptyState = document.querySelector("#emptyState");
const progressCount = document.querySelector("#progressCount");
const progressBar = document.querySelector("#progressBar");
const clearCompletedButton = document.querySelector("#clearCompleted");
const filterButtons = document.querySelectorAll(".filter");
const errorMessage = document.querySelector("#errorMessage");

let tasks = [];
let currentFilter = "all";

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await response.text();
  let result;
  try {
    result = body ? JSON.parse(body) : {};
  } catch {
    throw new Error(`The server returned an invalid response (${response.status}).`);
  }
  if (!response.ok) {
    throw new Error(result.error || `Request failed (${response.status}).`);
  }
  return result;
}

function showError(message = "") {
  errorMessage.textContent = message;
}

function formatTimestamp(value) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "medium",
  }).format(new Date(value));
}

async function refreshTasks() {
  tasks = await request("/api/tasks");
  renderTasks();
}

function renderTasks() {
  taskList.innerHTML = "";

  const visibleTasks = tasks.filter((task) => {
    if (currentFilter === "active") return !task.completed;
    if (currentFilter === "completed") return task.completed;
    return true;
  });

  visibleTasks.forEach((task) => {
    const item = document.createElement("li");
    item.className = `task${task.completed ? " completed" : ""}`;
    item.dataset.id = task.id;

    const checkbox = document.createElement("input");
    checkbox.className = "task-check";
    checkbox.type = "checkbox";
    checkbox.checked = task.completed;
    checkbox.setAttribute("aria-label", `Mark "${task.title}" as ${task.completed ? "active" : "completed"}`);

    const title = document.createElement("span");
    title.className = "task-title";
    title.textContent = task.title;

    const metadata = document.createElement("span");
    metadata.className = "task-metadata";
    metadata.textContent = `Added ${formatTimestamp(task.created_at)} · Updated ${formatTimestamp(task.updated_at)}`;

    const details = document.createElement("div");
    details.className = "task-details";
    details.append(title, metadata);

    const editButton = document.createElement("button");
    editButton.className = "edit-button";
    editButton.type = "button";
    editButton.textContent = "Edit";
    editButton.setAttribute("aria-label", `Edit "${task.title}"`);

    const deleteButton = document.createElement("button");
    deleteButton.className = "delete-button";
    deleteButton.type = "button";
    deleteButton.textContent = "×";
    deleteButton.setAttribute("aria-label", `Delete "${task.title}"`);

    item.append(checkbox, details, editButton, deleteButton);
    taskList.append(item);
  });

  const completedCount = tasks.filter((task) => task.completed).length;
  progressCount.textContent = `${completedCount} / ${tasks.length}`;
  progressBar.style.width = tasks.length
    ? `${(completedCount / tasks.length) * 100}%`
    : "0%";
  emptyState.classList.toggle("visible", visibleTasks.length === 0);
  emptyState.textContent =
    tasks.length === 0 ? "Nothing here yet." : "No tasks match this filter.";
}

taskForm.addEventListener("submit", (event) => {
  event.preventDefault();

  const title = taskInput.value.trim();
  if (!title) return;

  request("/api/tasks", {
    method: "POST",
    body: JSON.stringify({ title }),
  })
    .then(() => {
      taskInput.value = "";
      showError();
      return refreshTasks();
    })
    .catch((error) => showError(error.message));
});

taskList.addEventListener("change", (event) => {
  if (!event.target.matches(".task-check")) return;

  const item = event.target.closest(".task");
  const task = tasks.find((entry) => entry.id === Number(item.dataset.id));
  if (!task) return;

  request(`/api/tasks/${task.id}`, {
    method: "PUT",
    body: JSON.stringify({ completed: event.target.checked }),
  })
    .then(() => {
      showError();
      return refreshTasks();
    })
    .catch((error) => showError(error.message));
});

taskList.addEventListener("click", (event) => {
  const item = event.target.closest(".task");
  if (!item) return;
  const task = tasks.find((entry) => entry.id === Number(item.dataset.id));
  if (!task) return;

  if (event.target.matches(".edit-button")) {
    if (item.classList.contains("editing")) {
      const input = item.querySelector(".edit-input");
      request(`/api/tasks/${task.id}`, {
        method: "PUT",
        body: JSON.stringify({ title: input.value }),
      })
        .then(() => {
          showError();
          return refreshTasks();
        })
        .catch((error) => showError(error.message));
      return;
    }

    item.classList.add("editing");
    const details = item.querySelector(".task-details");
    const input = document.createElement("input");
    input.className = "edit-input";
    input.value = task.title;
    input.maxLength = 120;
    input.setAttribute("aria-label", "Edit task title");
    details.replaceChildren(input);
    event.target.textContent = "Save";
    event.target.setAttribute("aria-label", `Save "${task.title}"`);

    const cancelButton = document.createElement("button");
    cancelButton.className = "cancel-edit-button";
    cancelButton.type = "button";
    cancelButton.textContent = "Cancel";
    cancelButton.setAttribute("aria-label", "Cancel editing");
    item.insertBefore(cancelButton, event.target.nextSibling);
    input.focus();
    input.select();
  } else if (event.target.matches(".cancel-edit-button")) {
    renderTasks();
  } else if (event.target.matches(".delete-button")) {
    request(`/api/tasks/${task.id}`, { method: "DELETE" })
      .then(() => {
        showError();
        return refreshTasks();
      })
      .catch((error) => showError(error.message));
  }
});

taskList.addEventListener("keydown", (event) => {
  if (!event.target.matches(".edit-input")) return;
  if (event.key === "Escape") {
    renderTasks();
  } else if (event.key === "Enter") {
    event.preventDefault();
    event.target.closest(".task").querySelector(".edit-button").click();
  }
});

filterButtons.forEach((button) => {
  button.addEventListener("click", () => {
    currentFilter = button.dataset.filter;
    filterButtons.forEach((filter) => filter.classList.remove("active"));
    button.classList.add("active");
    renderTasks();
  });
});

clearCompletedButton.addEventListener("click", () => {
  request("/api/tasks/clear-completed", { method: "POST" })
    .then(() => {
      showError();
      return refreshTasks();
    })
    .catch((error) => showError(error.message));
});

refreshTasks().catch((error) => showError(error.message));
