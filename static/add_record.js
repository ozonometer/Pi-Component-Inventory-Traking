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

    let requestNumber = 0;
    let checkRequest = null;
    let warnedName = "";
    let authorizedName = "";
    let checkingSubmit = false;
    let pendingSubmission = null;
    let retryScheduled = false;
    let submissionRetryNumber = 0;

    const invalidateNameCheck = () => {
        requestNumber += 1;
        checkRequest = null;
        warnedName = "";
        authorizedName = "";
        pendingSubmission = null;
        retryScheduled = false;
        submissionRetryNumber += 1;
    };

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
        invalidateNameCheck();
    };

    nameInput.addEventListener("input", (event) => {
        invalidateNameCheck();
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

    const checkDuplicateName = (name) => {
        if (checkRequest && checkRequest.name === name) {
            return checkRequest.promise;
        }

        const currentRequest = ++requestNumber;
        const promise = (async () => {
            try {
                const response = await window.fetch(
                    `${nameInput.dataset.nameCheckUrl}?name=${encodeURIComponent(name)}`,
                    { headers: { Accept: "application/json" } }
                );
                if (!response.ok) {
                    return null;
                }
                const result = await response.json();
                if (currentRequest !== requestNumber || name !== nameInput.value.trim()) {
                    return null;
                }
                return result.exists === true;
            } catch {
                return null;
            }
        })();
        checkRequest = { name, promise };
        return promise;
    };

    const requestSubmission = (name, submitter) => {
        authorizedName = name;
        if (typeof form.requestSubmit === "function") {
            if (submitter) {
                form.requestSubmit(submitter);
            } else {
                form.requestSubmit();
            }
        } else {
            form.submit();
        }
    };

    const scheduleSubmission = (name, submitter) => {
        if (retryScheduled) {
            return;
        }
        retryScheduled = true;
        const retryNumber = ++submissionRetryNumber;
        window.setTimeout(() => {
            if (retryNumber !== submissionRetryNumber) {
                return;
            }
            retryScheduled = false;
            if (name !== nameInput.value.trim()) {
                return;
            }
            requestSubmission(name, submitter);
        }, 0);
    };

    dialog.addEventListener("close", () => {
        const submission = pendingSubmission;
        pendingSubmission = null;
        if (!submission || submission.name !== nameInput.value.trim()) {
            return;
        }
        requestSubmission(submission.name, submission.submitter);
    });

    if (dialog.dataset.openOnLoad === "true") {
        openDialog();
    }

    nameInput.addEventListener("blur", async () => {
        const name = nameInput.value.trim();
        if (!name || warnedName === name) {
            return;
        }

        if (await checkDuplicateName(name)) {
            warnedName = name;
            openDialog();
        }
    });

    form.addEventListener("submit", async (event) => {
        const name = nameInput.value.trim();
        if (authorizedName === name) {
            authorizedName = "";
            return;
        }
        if (retryScheduled) {
            event.preventDefault();
            return;
        }
        if (!name || warnedName === name) {
            if (dialog.open && warnedName === name) {
                event.preventDefault();
                pendingSubmission = { name, submitter: event.submitter || null };
            }
            return;
        }

        event.preventDefault();
        if (checkingSubmit) {
            return;
        }
        checkingSubmit = true;
        try {
            const duplicate = await checkDuplicateName(name);
            if (name !== nameInput.value.trim()) {
                return;
            }
            if (duplicate) {
                warnedName = name;
                pendingSubmission = { name, submitter: event.submitter || null };
                openDialog();
                return;
            }
            scheduleSubmission(name, event.submitter || null);
        } finally {
            checkingSubmit = false;
        }
    });
})();