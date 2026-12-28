/* Midnight Paper — accessible, movement-led UI motion.
   Business logic remains in app.js; this file only decorates presentation. */
(() => {
  "use strict";

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (reducedMotion.matches) return;

  const revealSelector = [
    ".page-heading",
    ".dashboard-card",
    ".inventory-section",
    ".product-form-section",
    ".billing-products",
    ".billing-cart",
    ".bill-summary",
    ".sales-history-section",
    ".receipt-section"
  ].join(",");

  const dynamicSelector = [
    ".billing-product-card",
    ".cart-item",
    "#product-list tr",
    "#sales-history-list tr"
  ].join(",");

  const observer = "IntersectionObserver" in window
    ? new IntersectionObserver((entries, currentObserver) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("motion-visible");
          currentObserver.unobserve(entry.target);
        });
      }, { threshold: 0.08, rootMargin: "0px 0px -28px 0px" })
    : null;

  function revealElement(element) {
    if (!(element instanceof HTMLElement) || element.classList.contains("motion-reveal")) return;
    element.classList.add("motion-reveal");
    if (observer) observer.observe(element);
    else element.classList.add("motion-visible");
  }

  function revealWithin(root) {
    if (!(root instanceof HTMLElement)) return;
    if (root.matches(revealSelector)) revealElement(root);
    root.querySelectorAll(revealSelector).forEach(revealElement);
  }

  function animateDynamic(root) {
    if (!(root instanceof HTMLElement)) return;
    const candidates = [];
    if (root.matches(dynamicSelector)) candidates.push(root);
    candidates.push(...root.querySelectorAll(dynamicSelector));

    candidates.forEach((element, index) => {
      element.classList.remove("motion-enter");
      element.style.setProperty("--motion-delay", Math.min(index, 7) * 42 + "ms");
      void element.offsetWidth;
      element.classList.add("motion-enter");
      element.addEventListener("animationend", () => {
        element.classList.remove("motion-enter");
        element.style.removeProperty("--motion-delay");
      }, { once: true });
    });
  }

  revealWithin(document.body);
  animateDynamic(document.body);

  const pageObserver = new MutationObserver((records) => {
    records.forEach((record) => {
      if (record.type === "childList") {
        record.addedNodes.forEach((node) => {
          if (!(node instanceof HTMLElement)) return;
          revealWithin(node);
          animateDynamic(node);
        });
      }

      if (record.type === "attributes" && record.attributeName === "hidden" &&
          record.target instanceof HTMLElement && !record.target.hidden) {
        record.target.classList.remove("motion-panel-enter");
        void record.target.offsetWidth;
        record.target.classList.add("motion-panel-enter");
        revealWithin(record.target);
      }
    });
  });

  pageObserver.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["hidden"]
  });

  document.addEventListener("click", (event) => {
    const button = event.target instanceof Element ? event.target.closest("button") : null;
    if (!button || button.disabled) return;
    button.classList.remove("motion-tap");
    void button.offsetWidth;
    button.classList.add("motion-tap");
    button.addEventListener("animationend", () => button.classList.remove("motion-tap"), { once: true });
  });

  const finalizeButton = document.getElementById("finalize-bill-btn");
  if (finalizeButton) {
    const progressObserver = new MutationObserver(() => {
      const processing = finalizeButton.textContent.trim() === "Processing...";
      finalizeButton.classList.toggle("motion-processing", processing);
    });
    progressObserver.observe(finalizeButton, { childList: true, characterData: true, subtree: true });
  }

  reducedMotion.addEventListener?.("change", (event) => {
    if (event.matches) {
      observer?.disconnect();
      pageObserver.disconnect();
      document.querySelectorAll(".motion-reveal").forEach((element) => {
        element.classList.add("motion-visible");
        element.classList.remove("motion-enter", "motion-panel-enter");
      });
    }
  });
})();
