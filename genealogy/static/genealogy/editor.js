"use strict";

document.querySelectorAll("[data-dismiss]").forEach(button => {
    button.addEventListener("click", () => button.parentElement.remove());
});

const filters = document.querySelector(".filters");
if (filters) {
    filters.addEventListener("change", event => {
        if (!event.target.matches("select")) return;
        if (event.target.name === "family") filters.elements.depth.value = "";
        filters.requestSubmit();
    });
    filters.elements.q.addEventListener("search", event => {
        if (!event.target.value) filters.requestSubmit();
    });
}

const card = document.getElementById("preview");
if (card) {
    const father = document.getElementById("id_father");
    const family = document.getElementById("id_family");
    const confirmation = document.querySelector(".root-confirm");
    const updateConfirmation = () => {
        if (confirmation) confirmation.hidden = father.value === confirmation.dataset.original;
    };
    updateConfirmation();
    let controller;
    father.addEventListener("change", async () => {
        updateConfirmation();
        controller?.abort();
        controller = new AbortController();
        const {signal} = controller;
        const url = new URL(card.dataset.url, window.location.origin);
        url.searchParams.set("father", father.value);
        url.searchParams.set("family", family.value);
        url.searchParams.set("person_id", card.dataset.person);
        card.setAttribute("aria-busy", "true");
        try {
            const response = await fetch(url, {signal});
            if (!response.ok) throw new Error();
            const data = await response.json();
            // Only server-rendered Django markup, with autoescaping enabled.
            if (!signal.aborted) card.innerHTML = data.html;
        } catch {
            if (!signal.aborted) card.textContent = "تعذّر تحديث الجيل وسلسلة الآباء. أعد اختيار الأب.";
        } finally {
            if (!signal.aborted) card.removeAttribute("aria-busy");
        }
    });
}
