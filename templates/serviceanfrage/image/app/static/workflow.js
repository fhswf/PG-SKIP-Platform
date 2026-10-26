const processingForm = document.getElementById("processing-form");
const forwardingSelection = document.getElementById("forwarding-selection");
if (processingForm && forwardingSelection) {
  const updateProcessingSelection = () => {
    forwardingSelection.hidden = processingForm.querySelector('input[name="processing_method"]:checked')?.value !== "delegate";
  };
  processingForm.querySelectorAll('input[name="processing_method"]').forEach(input => {
    input.addEventListener("change", updateProcessingSelection);
  });
  updateProcessingSelection();
}

function reveal(element) {
  for (let current = element; current; current = current.parentElement) {
    if (current instanceof HTMLDetailsElement) current.open = true;
  }
}

function revealTarget() {
  if (!location.hash) return;
  let target;
  try {
    target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
  } catch (_) {
    return;
  }
  if (!target) return;
  reveal(target);
  target.scrollIntoView({block: "start"});
  if (target.id === "processing-adjustments") {
    target.querySelector("select, input")?.focus({preventScroll: true});
  }
}

revealTarget();
window.addEventListener("hashchange", revealTarget);
document.addEventListener("click", event => {
  const link = event.target.closest('a[href^="#"]');
  if (link && link.hash === location.hash) revealTarget();
});
document.addEventListener("invalid", event => reveal(event.target), true);

document.querySelectorAll("form[data-analysis-form]").forEach(form => {
  form.addEventListener("submit", event => {
    if (event.defaultPrevented) return;
    if (form.dataset.submitting) {
      event.preventDefault();
      return;
    }
    form.dataset.submitting = "true";
    form.setAttribute("aria-busy", "true");
    const button = event.submitter || form.querySelector('button[type="submit"]');
    if (button) {
      button.dataset.originalLabel = button.textContent;
      button.textContent = button.dataset.busyLabel || "Wird analysiert …";
      button.setAttribute("aria-disabled", "true");
      button.classList.add("is-busy");
    }
    const progress = form.querySelector(".analysis-progress");
    if (progress) progress.hidden = false;
  });
});

window.addEventListener("pageshow", () => {
  document.querySelectorAll("form[data-analysis-form]").forEach(form => {
    delete form.dataset.submitting;
    form.removeAttribute("aria-busy");
    form.querySelectorAll("button[data-original-label]").forEach(button => {
      button.textContent = button.dataset.originalLabel;
      delete button.dataset.originalLabel;
      button.removeAttribute("aria-disabled");
      button.classList.remove("is-busy");
    });
    const progress = form.querySelector(".analysis-progress");
    if (progress) progress.hidden = true;
  });
});
