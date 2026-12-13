(() => {
    const form = document.querySelector("[data-add-record-form]");
    if (!form) {
        return;
    }

    const createdPopup = document.getElementById("record-created-popup");
    if (createdPopup && createdPopup.dataset.showOnLoad === "true") {
        createdPopup.hidden = false;
        window.setTimeout(() => {
            createdPopup.hidden = true;
        }, 2000);

        const url = new URL(window.location.href);
        url.searchParams.delete("created");
        window.history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
    }

    const quantityInput = form.querySelector('input[name="quantity"]');
    if (quantityInput) {
        form.querySelectorAll("[data-quantity-value]").forEach((button) => {
            button.addEventListener("click", () => {
                quantityInput.value = button.dataset.quantityValue;
            });
        });
    }

    const nameInput = form.querySelector('input[name="name"]');
    const uppercaseCheckbox = form.querySelector('input[name="upper_case"]');
    const dialog = document.getElementById("duplicate-name-dialog");
    if (!nameInput || !uppercaseCheckbox || !dialog) {
        return;
    }

    const uppercaseName = () => {
        if (!uppercaseCheckbox.checked) {
            return;
        }
        const value = nameInput.value;
        const upper = value.toUpperCase();
        if (value === upper) {
            return;
        }
        const start = value.slice(0, nameInput.selectionStart).toUpperCase().length;
        const end = value.slice(0, nameInput.selectionEnd).toUpperCase().length;
        const direction = nameInput.selectionDirection;
        nameInput.value = upper;
        nameInput.setSelectionRange(start, end, direction);
    };

    nameInput.addEventListener("input", (event) => {
        if (!event.isComposing) {
            uppercaseName();
        }
    });
    nameInput.addEventListener("compositionend", uppercaseName);
    uppercaseCheckbox.addEventListener("change", uppercaseName);

    const openDialog = () => {
        if (!dialog.open) {
            dialog.showModal();
        }
    };

    if (dialog.dataset.openOnLoad === "true") {
        openDialog();
    }

    let requestNumber = 0;
    nameInput.addEventListener("blur", async () => {
        const name = nameInput.value.trim();
        const currentRequest = ++requestNumber;
        if (!name) {
            return;
        }

        try {
            const response = await window.fetch(
                `${nameInput.dataset.nameCheckUrl}?name=${encodeURIComponent(name)}`,
                { headers: { Accept: "application/json" } }
            );
            if (!response.ok) {
                return;
            }
            const result = await response.json();
            if (currentRequest !== requestNumber || name !== nameInput.value.trim()) {
                return;
            }
            if (result.exists) {
                openDialog();
            }
        } catch {
            // The server checks names again when the form is submitted.
        }
    });
})();