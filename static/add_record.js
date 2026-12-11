(() => {
    const form = document.querySelector("[data-add-record-form]");
    if (!form) {
        return;
    }

    const nameInput = form.querySelector('input[name="name"]');
    const dialog = document.getElementById("duplicate-name-dialog");
    if (!nameInput || !dialog) {
        return;
    }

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