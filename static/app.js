// Small enhancements: add/remove time slots and copy the share link.
document.addEventListener("click", (event) => {
  const target = event.target;

  if (target.id === "add-slot") {
    const container = document.getElementById("slots");
    const row = document.createElement("div");
    row.className = "slot-row";
    row.innerHTML =
      '<input type="datetime-local" name="slot" aria-label="Proposed time">' +
      '<button type="button" class="link remove-slot" aria-label="Remove time">✕</button>';
    container.appendChild(row);
    row.querySelector("input").focus();
  }

  if (target.classList.contains("remove-slot")) {
    const rows = document.querySelectorAll("#slots .slot-row");
    if (rows.length > 1) target.closest(".slot-row").remove();
    else target.closest(".slot-row").querySelector("input").value = "";
  }

  if (target.dataset.copy) {
    const input = document.querySelector(target.dataset.copy);
    navigator.clipboard.writeText(input.value).then(
      () => { target.textContent = "Copied!"; setTimeout(() => (target.textContent = "Copy"), 1500); },
      () => { input.select(); }
    );
  }
});
