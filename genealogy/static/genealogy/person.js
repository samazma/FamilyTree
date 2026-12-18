"use strict";

function setupPicker(picker, family) {
    const key = picker.querySelector('input[type="hidden"]');
    const input = picker.querySelector(".picker-input");
    const clear = picker.querySelector(".picker-clear");
    const results = picker.querySelector(".picker-results");
    const role = picker.dataset.role;
    let timer;
    let request;
    let active = -1;

    function close() {
        clearTimeout(timer);
        request?.abort();
        active = -1;
        results.replaceChildren();
        results.hidden = true;
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
    }

    function updateKey(id) {
        if (key.value === String(id)) return;
        key.value = id;
        key.dispatchEvent(new Event("change", {bubbles: true}));
    }

    function choose(id, label) {
        close();
        input.value = label;
        clear.hidden = !label;
        input.setCustomValidity("");
        updateKey(id);
    }

    function open() {
        results.hidden = false;
        input.setAttribute("aria-expanded", "true");
    }

    function message(text) {
        const item = document.createElement("div");
        item.textContent = text;
        item.setAttribute("role", "status");
        results.replaceChildren(item);
        open();
    }

    async function search() {
        if (role === "father" && !family.value) {
            message("اختر العائلة أولًا لعرض آبائها.");
            return;
        }
        const url = new URL(picker.dataset.url, window.location.origin);
        url.searchParams.set("role", role);
        url.searchParams.set("q", key.value ? "" : input.value.trim());
        if (role === "father") url.searchParams.set("family_id", family.value);
        if (picker.dataset.personId) url.searchParams.set("person_id", picker.dataset.personId);
        request = new AbortController();
        const {signal} = request;
        try {
            const response = await fetch(url, {signal});
            if (!response.ok) throw new Error();
            const data = await response.json();
            if (signal.aborted) return;
            if (!data.results.length) {
                message("لا توجد نتائج مطابقة.");
                return;
            }
            for (const person of data.results) {
                const item = document.createElement("div");
                item.id = results.id + "_" + person.id;
                item.setAttribute("role", "option");
                item.textContent = person.label;
                item.addEventListener("click", () => choose(person.id, person.label));
                results.append(item);
            }
            open();
        } catch {
            if (!signal.aborted) message("تعذّر جلب الأسماء. أعد المحاولة.");
        }
    }

    function queueSearch() {
        close();
        timer = setTimeout(search, 120);
    }

    input.addEventListener("input", () => {
        updateKey("");
        clear.hidden = !input.value;
        input.setCustomValidity(input.value.trim() ? "اختر اسمًا من نتائج البحث أو امسح النص." : "");
        queueSearch();
    });
    input.addEventListener("focus", () => {
        if (key.value) input.select();
        queueSearch();
    });
    input.addEventListener("click", () => {
        if (results.hidden) queueSearch();
    });
    results.addEventListener("mousedown", event => event.preventDefault());
    input.addEventListener("blur", close);
    input.addEventListener("keydown", event => {
        const items = results.querySelectorAll('[role="option"]');
        if (event.key === "Escape") {
            close();
        } else if (event.key === "Enter" && items.length && !event.isComposing) {
            event.preventDefault();
            if (active >= 0) {
                items[active].click();
            } else if (items.length === 1 && !key.value && input.value.trim()) {
                items[0].click();
            } else if (!input.value.trim() || key.value) {
                close();
            }
        } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (!items.length) {
                queueSearch();
                return;
            }
            items[active]?.setAttribute("aria-selected", "false");
            active = event.key === "ArrowDown" ? (active + 1) % items.length
                : (active < 1 ? items.length : active) - 1;
            items[active].setAttribute("aria-selected", "true");
            input.setAttribute("aria-activedescendant", items[active].id);
            items[active].scrollIntoView({block: "nearest"});
        }
    });
    clear.addEventListener("click", () => choose("", ""));
    if (role === "father") family.addEventListener("change", () => choose("", ""));
}

function setupFamilyToggle(family, toggle) {
    let extra = (toggle.dataset.extraIds || "").split(",").filter(Boolean);
    toggle.addEventListener("change", async () => {
        if (!toggle.checked) {
            const reset = extra.includes(family.value);
            for (const option of [...family.options]) {
                if (extra.includes(option.value)) option.remove();
            }
            extra = [];
            if (reset) {
                family.value = "";
                family.dispatchEvent(new Event("change", {bubbles: true}));
            }
            return;
        }
        toggle.disabled = true;
        try {
            const response = await fetch(toggle.dataset.hiddenUrl);
            if (!response.ok) throw new Error();
            const data = await response.json();
            const current = new Set([...family.options].map(option => option.value));
            for (const item of data.results) {
                if (!current.has(String(item.id))) {
                    family.add(new Option(item.label, item.id));
                    extra.push(String(item.id));
                }
            }
        } catch {
            toggle.checked = false;
            window.alert("تعذّر جلب العائلات المخفية. حدّث الصفحة ثم أعد المحاولة.");
        } finally {
            toggle.disabled = false;
        }
    });
}

document.addEventListener("DOMContentLoaded", () => {
    const family = document.getElementById("id_family");
    const toggle = document.getElementById("id_show_hidden");
    if (family && toggle) setupFamilyToggle(family, toggle);
    document.querySelectorAll(".person-picker").forEach(picker => setupPicker(picker, family));

    const father = document.getElementById("id_father");
    const warning = document.getElementById("father-warning");
    const generation = document.getElementById("person-generation");
    if (father) {
        let request;
        father.addEventListener("change", async () => {
            if (warning) warning.hidden = Boolean(father.value);
            const confirmation = document.getElementById("id_confirm_root_father");
            if (confirmation) confirmation.checked = false;
            if (!generation?.dataset.previewUrl) return;
            request?.abort();
            const url = new URL(generation.dataset.previewUrl, window.location.origin);
            url.searchParams.set("father", father.value);
            url.searchParams.set("person_id", generation.dataset.personId);
            request = new AbortController();
            const {signal} = request;
            generation.value = "…";
            try {
                const response = await fetch(url, {signal});
                if (!response.ok) throw new Error();
                const result = await response.json();
                if (!signal.aborted) generation.value = result.generation ?? "غير محدد";
            } catch {
                if (!signal.aborted) generation.value = "تعذّر حساب الجيل";
            }
        });
    }

    for (const event of ["birth", "death"]) {
        const hijri = document.getElementById(`id_${event}_hijri`);
        const gregorian = document.getElementById(`id_${event}_year`);
        if (!hijri || !gregorian) continue;

        let original = gregorian.value;
        let request;
        gregorian.addEventListener("input", () => {
            request?.abort();
            original = gregorian.value;
            hijri.value = "";
            hijri.setCustomValidity("");
        });
        hijri.addEventListener("input", async () => {
            request?.abort();
            hijri.setCustomValidity("");
            const year = hijri.value.trim();
            if (!year) {
                gregorian.value = original;
                return;
            }
            gregorian.value = "";
            const url = new URL(hijri.dataset.convertUrl, window.location.origin);
            url.searchParams.set("year", year);
            request = new AbortController();
            try {
                const response = await fetch(url, {signal: request.signal});
                const result = await response.json();
                if (hijri.value.trim() !== year) return;
                if (response.ok) {
                    gregorian.value = result.year;
                } else if (result.error) {
                    hijri.setCustomValidity(result.error);
                }
            } catch {
                // The form also performs the conversion on the server when saved.
            }
        });
    }
});
