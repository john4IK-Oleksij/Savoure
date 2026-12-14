/**
 * Savoure Restaurant — Luxury Toast & Popup Notification Handler
 */
(function () {
  "use strict";

  const AUTO_DISMISS_MS = 7000;

  function initToast(toast) {
    if (!toast || toast.dataset.toastInit === "true") return;
    toast.dataset.toastInit = "true";

    // Reveal with slide-in animation
    requestAnimationFrame(() => {
      toast.classList.add("toast--visible");
    });

    const progressBar = toast.querySelector(".toast__progress");
    const closeBtn = toast.querySelector(".toast__close");

    let remainingMs = AUTO_DISMISS_MS;
    let startTime = Date.now();
    let timerId = null;

    if (progressBar) {
      progressBar.style.transition = `transform ${AUTO_DISMISS_MS}ms linear`;
      requestAnimationFrame(() => {
        progressBar.style.transform = "scaleX(0)";
      });
    }

    function dismiss() {
      if (timerId) clearTimeout(timerId);
      toast.classList.remove("toast--visible");
      toast.classList.add("toast--leaving");
      setTimeout(() => {
        toast.remove();
      }, 400);
    }

    function startTimer() {
      startTime = Date.now();
      timerId = setTimeout(dismiss, remainingMs);
    }

    function pauseTimer() {
      if (timerId) {
        clearTimeout(timerId);
        timerId = null;
        remainingMs -= Date.now() - startTime;
        if (remainingMs < 0) remainingMs = 0;
      }
      if (progressBar) {
        const computedStyle = window.getComputedStyle(progressBar);
        progressBar.style.transition = "none";
        progressBar.style.transform = computedStyle.transform;
      }
    }

    function resumeTimer() {
      if (remainingMs > 0) {
        if (progressBar) {
          progressBar.style.transition = `transform ${remainingMs}ms linear`;
          progressBar.style.transform = "scaleX(0)";
        }
        startTimer();
      } else {
        dismiss();
      }
    }

    if (closeBtn) {
      closeBtn.addEventListener("click", (e) => {
        e.preventDefault();
        dismiss();
      });
    }

    toast.addEventListener("mouseenter", pauseTimer);
    toast.addEventListener("mouseleave", resumeTimer);

    // Dismiss toast when clicking anywhere outside the toast banner
    function onOutsideClick(e) {
      if (!toast.contains(e.target)) {
        document.removeEventListener("click", onOutsideClick);
        dismiss();
      }
    }
    setTimeout(() => {
      document.addEventListener("click", onOutsideClick);
    }, 50);

    startTimer();
  }

  function getOrCreateContainer() {
    let container = document.querySelector(".toast-container");
    if (!container) {
      container = document.createElement("div");
      container.className = "toast-container";
      container.setAttribute("aria-live", "polite");
      document.body.appendChild(container);
    }
    return container;
  }

  function showToast(message, type = "info", title = "") {
    const allowedTypes = new Set(["success", "error", "warning", "info"]);
    const safeType = allowedTypes.has(type) ? type : "info";
    const isUk = (document.documentElement.lang || "").toLowerCase().startsWith("uk");

    const container = getOrCreateContainer();
    const toast = document.createElement("div");
    toast.className = `toast toast--${safeType}`;
    toast.setAttribute("role", "alert");

    const defaultTitles = isUk
      ? {
          success: "Успішно",
          error: "Помилка",
          warning: "Увага",
          info: "Повідомлення",
        }
      : {
          success: "Success",
          error: "Error",
          warning: "Warning",
          info: "Notice",
        };

    const displayTitle = title || defaultTitles[safeType] || defaultTitles.info;

    const iconWrap = document.createElement("div");
    iconWrap.className = "toast__icon";
    iconWrap.setAttribute("aria-hidden", "true");
    iconWrap.innerHTML =
      '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      (safeType === "success"
        ? '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline>'
        : safeType === "error"
        ? '<circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line>'
        : '<circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line>') +
      "</svg>";

    const content = document.createElement("div");
    content.className = "toast__content";

    const titleEl = document.createElement("h4");
    titleEl.className = "toast__title";
    titleEl.textContent = String(displayTitle);

    const textEl = document.createElement("p");
    textEl.className = "toast__text";
    textEl.textContent = String(message ?? "");

    content.appendChild(titleEl);
    content.appendChild(textEl);

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "toast__close";
    closeBtn.setAttribute("aria-label", isUk ? "Закрити" : "Close");
    closeBtn.textContent = "\u00d7";

    const progress = document.createElement("div");
    progress.className = "toast__progress";
    progress.setAttribute("aria-hidden", "true");

    toast.appendChild(iconWrap);
    toast.appendChild(content);
    toast.appendChild(closeBtn);
    toast.appendChild(progress);

    container.appendChild(toast);
    initToast(toast);
  }

  // Initialize on page load for SSR Django messages
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".toast").forEach(initToast);
  });

  // Expose global helper
  window.showToast = showToast;
})();
