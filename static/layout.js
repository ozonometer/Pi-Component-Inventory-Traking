(() => {
    const root = document.documentElement;
    const storageKey = "pi-inventory-layout-width";

    try {
        if (window.localStorage.getItem(storageKey) === "auto") {
            root.classList.add("full-width");
        }
    } catch {}

    const initializeToggle = () => {
        const button = document.getElementById("width-toggle");
        if (!button) {
            return;
        }

        const setWidth = (useAutoWidth, persist) => {
            root.classList.toggle("full-width", useAutoWidth);
            button.setAttribute("aria-pressed", String(useAutoWidth));
            button.textContent = useAutoWidth ? "Compact" : "Full Screen";

            if (persist) {
                try {
                    window.localStorage.setItem(storageKey, useAutoWidth ? "auto" : "1200");
                } catch {}
            }
        };

        setWidth(root.classList.contains("full-width"), false);
        button.addEventListener("click", () => {
            setWidth(!root.classList.contains("full-width"), true);
        });
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initializeToggle, { once: true });
    } else {
        initializeToggle();
    }
})();