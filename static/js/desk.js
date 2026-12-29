(() => {
    const scenes = ["Inventory", "Billing", "Dashboard", "Sales history"];
    const studio = document.querySelector(".studio");
    let index = 0;
    studio?.querySelector(".turn-sheet").addEventListener("click", () => {
        index = (index + 1) % scenes.length;
        document.body.dataset.tab = scenes[index].split(" ")[0].toLowerCase();
        studio.querySelector(".studio-label span:last-child").textContent = "0" + (index + 1) + " / 04";
        const caption = studio.querySelector(".studio-caption");
        caption.querySelector("strong").textContent = "0" + (index + 1);
        caption.lastChild.textContent = " " + scenes[index];
        const art = studio.querySelector(".desk-art");
        art.classList.remove("replay");
        void art.getBoundingClientRect();
        art.classList.add("replay");
    });
    // Refresh session state when returning from the back/forward cache.
    window.addEventListener("pageshow", event => {
        if (event.persisted) window.location.reload();
    });
})();
