function wireBusy(formId, btnId, statusId, busyLabel) {
  const form = document.getElementById(formId);
  if (!form) return;
  const btn = document.getElementById(btnId);
  const status = document.getElementById(statusId);
  form.addEventListener("submit", () => {
    btn.disabled = true;
    btn.textContent = busyLabel;
    status.hidden = false;
    document.body.classList.add("is-busy");
  });
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form.sync-form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const message = form.dataset.confirm;
      if (message && !window.confirm(message)) {
        event.preventDefault();
        return;
      }
      const button = form.querySelector("button");
      if (button) {
        button.disabled = true;
        if (form.dataset.busy) button.textContent = form.dataset.busy;
      }
      const status = form.querySelector(".import-status");
      if (status) status.hidden = false;
      if (form.dataset.pageBusy === "1") document.body.classList.add("is-busy");
    });
  });
});

// Drop zone for part photos. Photos go up one at a time so a large set is not refused.
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("photo-drop");
  if (!form) return;
  const input = form.querySelector("input[type=file]");
  const status = form.querySelector("[role=status]");

  async function upload(files) {
    const failed = [];
    let saved = 0;
    input.disabled = true;
    for (const [index, file] of files.entries()) {
      status.textContent = `Adding photo ${index + 1} of ${files.length}…`;
      const body = new FormData();
      body.append("photos", file);
      try {
        const response = await fetch(form.action, {
          method: "POST",
          headers: { "X-Requested-With": "fetch" },
          body,
        });
        if (response.ok) {
          saved += 1;
        } else {
          const answer = await response.json().catch(() => ({}));
          failed.push(`${file.name}: ${answer.error || "could not be saved. Photos can be up to 40 MB."}`);
        }
      } catch {
        failed.push(`${file.name}: could not be saved.`);
      }
    }
    input.disabled = false;
    input.value = "";
    if (!failed.length) {
      window.location.reload();
      return;
    }
    status.textContent = `${saved} added. ${failed.join(" ")}`;
  }

  form.querySelector("button").hidden = true;
  input.addEventListener("change", () => {
    if (input.files.length) upload([...input.files]);
  });
  // A photo dropped beside the box would otherwise replace the whole page.
  for (const name of ["dragover", "drop"]) {
    window.addEventListener(name, (event) => event.preventDefault());
  }
  form.addEventListener("dragover", () => form.classList.add("is-over"));
  form.addEventListener("dragleave", () => form.classList.remove("is-over"));
  form.addEventListener("drop", (event) => {
    form.classList.remove("is-over");
    if (event.dataTransfer.files.length) upload([...event.dataTransfer.files]);
  });
});

document.addEventListener("DOMContentLoaded", () => {
  const running = document.getElementById("website-running");
  if (!running) return;
  const timer = setInterval(async () => {
    const response = await fetch(running.dataset.status).catch(() => null);
    if (!response || !response.ok) return;
    if (!(await response.json()).running) {
      clearInterval(timer);
      window.location.reload();
    }
  }, 2000);
});
