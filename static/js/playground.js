/* NR86 Playground interaction layer — presentation only. */
(() => {
  "use strict";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const hero = document.querySelector(".playground-hero");
  const heroButton = document.getElementById("hero-inventory-btn");

  if (heroButton) {
    heroButton.addEventListener("click", () => {
      const inventoryTab = document.getElementById("inventory-tab-btn");
      if (inventoryTab) inventoryTab.click();
      document.getElementById("inventory-tab-panel")?.scrollIntoView({
        behavior: reduceMotion ? "auto" : "smooth",
        block: "start"
      });
    });
  }

  if (!reduceMotion && hero) {
    hero.addEventListener("pointermove", event => {
      const bounds = hero.getBoundingClientRect();
      const x = (event.clientX - bounds.left) / bounds.width - .5;
      const y = (event.clientY - bounds.top) / bounds.height - .5;
      hero.style.setProperty("--pointer-x", x.toFixed(3));
      hero.style.setProperty("--pointer-y", y.toFixed(3));
    });
    hero.addEventListener("pointerleave", () => {
      hero.style.removeProperty("--pointer-x");
      hero.style.removeProperty("--pointer-y");
    });
  }

  const revealTargets = document.querySelectorAll(
    ".page-heading, .inventory-section, .product-form-section, .billing-products, .billing-cart, .dashboard-card, .sales-history-section, .receipt-section"
  );
  revealTargets.forEach((element, index) => {
    element.dataset.reveal = "";
    element.style.transitionDelay = reduceMotion ? "0ms" : Math.min(index % 4, 3) * 65 + "ms";
  });

  if ("IntersectionObserver" in window && !reduceMotion) {
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: .08 });
    revealTargets.forEach(element => observer.observe(element));
  } else {
    revealTargets.forEach(element => element.classList.add("is-visible"));
  }

  let toastTimer;
  const announce = message => {
    if (!message) return;
    let toast = document.querySelector(".playground-toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.className = "playground-toast";
      toast.setAttribute("role", "status");
      toast.setAttribute("aria-live", "polite");
      document.body.appendChild(toast);
    }
    toast.classList.remove("is-leaving");
    toast.textContent = message;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      toast.classList.add("is-leaving");
      window.setTimeout(() => toast.remove(), reduceMotion ? 0 : 320);
    }, 2600);
  };

  // Give existing status regions a consistent, accessible toast treatment.
  const statusIds = ["form-message", "billing-message", "dashboard-message", "sales-message"];
  statusIds.forEach(id => {
    const region = document.getElementById(id);
    if (!region) return;
    const observer = new MutationObserver(() => {
      const message = region.textContent.trim();
      if (message) announce(message);
    });
    observer.observe(region, { childList: true, characterData: true, subtree: true });
  });

  // Keep tab state accessible and animate panel changes without touching app logic.
  document.querySelectorAll(".nav-tab").forEach(tab => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".nav-tab").forEach(item => {
        item.classList.toggle("active", item === tab);
        item.setAttribute("aria-selected", item === tab ? "true" : "false");
      });
    });
  });
})();
