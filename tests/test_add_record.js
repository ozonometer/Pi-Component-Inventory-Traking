const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const script = fs.readFileSync(path.join(__dirname, "..", "static", "add_record.js"), "utf8");

function initializeAddRecord({ fetch, openOnLoad = false, createdOnLoad = false, href } = {}) {
    const nameHandlers = {};
    const checkboxHandlers = {};
    const formHandlers = {};
    let nativeSubmissionCount = 0;
    let lastSubmissionPromise = Promise.resolve();
    const quantityButtons = Array.from({ length: 8 }, (_, index) => {
        const handlers = {};
        return {
            dataset: { quantityValue: String(index + 1) },
            addEventListener(event, handler) {
                handlers[event] = handler;
            },
            click() {
                handlers.click();
            },
        };
    });
    const quantityInput = { value: "0" };
    let modalOpenCount = 0;
    const nameInput = {
        value: "2N2222 & AC/DC",
        dataset: { nameCheckUrl: "/inventory/transistors/name-exists" },
        selectionStart: 0,
        selectionEnd: 0,
        selectionDirection: "none",
        addEventListener(event, handler) {
            nameHandlers[event] = handler;
        },
        setSelectionRange(start, end, direction) {
            this.selectionStart = start;
            this.selectionEnd = end;
            this.selectionDirection = direction;
        },
    };
    const uppercaseCheckbox = {
        checked: true,
        addEventListener(event, handler) {
            checkboxHandlers[event] = handler;
        },
    };
    const form = {
        querySelector(selector) {
            if (selector === 'input[name="name"]') return nameInput;
            if (selector === 'input[name="upper_case"]') return uppercaseCheckbox;
            if (selector === 'input[name="quantity"]') return quantityInput;
            assert.fail(`Unexpected selector: ${selector}`);
        },
        querySelectorAll(selector) {
            assert.strictEqual(selector, "[data-quantity-value]");
            return quantityButtons;
        },
        addEventListener(event, handler) {
            formHandlers[event] = handler;
        },
        requestSubmit(submitter) {
            dispatchSubmit(submitter);
        },
        submit() {
            nativeSubmissionCount += 1;
        },
    };
    const dispatchSubmit = (submitter) => {
        let prevented = false;
        lastSubmissionPromise = Promise.resolve(formHandlers.submit({
            submitter,
            preventDefault() { prevented = true; },
        })).then(() => {
            if (!prevented) {
                nativeSubmissionCount += 1;
            }
            return prevented;
        });
        return lastSubmissionPromise;
    };
    const dialog = {
        dataset: { openOnLoad: String(openOnLoad) },
        open: false,
        addEventListener(event, handler) {
            if (event === "close") this.closeHandler = handler;
        },
        showModal() {
            this.open = true;
            modalOpenCount += 1;
        },
        close() {
            this.open = false;
            if (this.closeHandler) this.closeHandler();
        },
    };
    const createdPopup = {
        dataset: { showOnLoad: String(createdOnLoad) },
        hidden: true,
    };
    const document = {
        querySelector(selector) {
            assert.strictEqual(selector, "[data-add-record-form]");
            return form;
        },
        getElementById(id) {
            if (id === "duplicate-name-dialog") return dialog;
            if (id === "record-created-popup") return createdPopup;
            assert.fail(`Unexpected element ID: ${id}`);
        },
    };

    let timeoutDelay;
    let timeoutCallback;
    let replacedUrl;
    vm.runInNewContext(script, {
        document,
        window: {
            fetch,
            location: { href: href || "http://localhost/inventory/diodes" },
            history: { replaceState: (_state, _title, url) => { replacedUrl = url; } },
            setTimeout: (callback, delay) => {
                timeoutCallback = callback;
                timeoutDelay = delay;
            },
        },
        URL,
        encodeURIComponent,
    });

    return {
        blur() {
            return nameHandlers.blur();
        },
        input(event = {}) { return nameHandlers.input(event); },
        compositionEnd() { return nameHandlers.compositionend(); },
        changeUppercase() { return checkboxHandlers.change(); },
        dialog,
        createdPopup,
        get timeoutDelay() { return timeoutDelay; },
        get replacedUrl() { return replacedUrl; },
        hideCreatedPopup() { timeoutCallback(); },
        submit(submitter = { name: "add" }) { return dispatchSubmit(submitter); },
        closeDialog() { dialog.close(); },
        get lastSubmissionPromise() { return lastSubmissionPromise; },
        get nativeSubmissionCount() { return nativeSubmissionCount; },
        get modalOpenCount() {
            return modalOpenCount;
        },
        nameInput,
        uppercaseCheckbox,
        quantityInput,
        quantityButtons,
    };
}

async function runTests() {
    const shortcuts = initializeAddRecord();
    assert.strictEqual(shortcuts.quantityButtons.length, 8);
    shortcuts.quantityButtons.forEach((button, index) => {
        button.click();
        assert.strictEqual(shortcuts.quantityInput.value, String(index + 1));
    });
    shortcuts.quantityInput.value = "17";
    assert.strictEqual(shortcuts.quantityInput.value, "17");

    const created = initializeAddRecord({
        createdOnLoad: true,
        href: "http://localhost/inventory/diodes?add=1&created=1&q=rectifier#records",
    });
    assert.strictEqual(created.createdPopup.hidden, false);
    assert.strictEqual(created.timeoutDelay, 2000);
    assert.strictEqual(created.replacedUrl, "/inventory/diodes?add=1&q=rectifier#records");
    created.hideCreatedPopup();
    assert.strictEqual(created.createdPopup.hidden, true);

    const noCreatedPopup = initializeAddRecord();
    assert.strictEqual(noCreatedPopup.createdPopup.hidden, true);
    assert.strictEqual(noCreatedPopup.timeoutDelay, undefined);
    assert.strictEqual(noCreatedPopup.replacedUrl, undefined);

    const typing = initializeAddRecord();
    typing.nameInput.value = "aßcd";
    typing.nameInput.selectionStart = 2;
    typing.nameInput.selectionEnd = 3;
    typing.nameInput.selectionDirection = "backward";
    typing.input();
    assert.strictEqual(typing.nameInput.value, "ASSCD");
    assert.strictEqual(typing.nameInput.selectionStart, 3);
    assert.strictEqual(typing.nameInput.selectionEnd, 4);
    assert.strictEqual(typing.nameInput.selectionDirection, "backward");

    typing.uppercaseCheckbox.checked = false;
    typing.nameInput.value = "mixed Case!";
    typing.input();
    assert.strictEqual(typing.nameInput.value, "mixed Case!");
    typing.uppercaseCheckbox.checked = true;
    typing.changeUppercase();
    assert.strictEqual(typing.nameInput.value, "MIXED CASE!");

    typing.nameInput.value = "abc";
    typing.input({ isComposing: true });
    assert.strictEqual(typing.nameInput.value, "abc");
    typing.compositionEnd();
    assert.strictEqual(typing.nameInput.value, "ABC");

    let requestedUrl;
    const duplicate = initializeAddRecord({
        fetch: async (url) => {
            requestedUrl = url;
            return { ok: true, json: async () => ({ exists: true }) };
        },
    });
    duplicate.nameInput.value = "2n2222 & ac/dc";
    duplicate.input();
    await duplicate.blur();
    assert.strictEqual(
        requestedUrl,
        "/inventory/transistors/name-exists?name=2N2222%20%26%20AC%2FDC"
    );
    assert.strictEqual(duplicate.dialog.open, true);
    assert.strictEqual(duplicate.modalOpenCount, 1);
    duplicate.closeDialog();
    await duplicate.blur();
    assert.strictEqual(duplicate.modalOpenCount, 1);
    await duplicate.submit();
    assert.strictEqual(duplicate.nativeSubmissionCount, 1);

    let directRequestCount = 0;
    const directDuplicate = initializeAddRecord({
        fetch: async () => {
            directRequestCount += 1;
            return { ok: true, json: async () => ({ exists: true }) };
        },
    });
    const blockedSubmit = await directDuplicate.submit();
    assert.strictEqual(blockedSubmit, true);
    assert.strictEqual(directDuplicate.dialog.open, true);
    assert.strictEqual(directDuplicate.nativeSubmissionCount, 0);
    directDuplicate.closeDialog();
    await directDuplicate.lastSubmissionPromise;
    assert.strictEqual(directRequestCount, 1);
    assert.strictEqual(directDuplicate.nativeSubmissionCount, 1);

    const available = initializeAddRecord({
        fetch: async () => ({ ok: true, json: async () => ({ exists: false }) }),
    });
    assert.strictEqual(await available.submit(), true);
    await available.lastSubmissionPromise;
    assert.strictEqual(available.dialog.open, false);
    assert.strictEqual(available.nativeSubmissionCount, 1);

    let resolveResponse;
    const stale = initializeAddRecord({
        fetch: () => new Promise((resolve) => {
            resolveResponse = resolve;
        }),
    });
    const staleRequest = stale.blur();
    stale.nameInput.value = "A different name";
    resolveResponse({ ok: true, json: async () => ({ exists: true }) });
    await staleRequest;
    assert.strictEqual(stale.dialog.open, false);

    let resolveSubmitResponse;
    const changedDuringSubmit = initializeAddRecord({
        fetch: () => new Promise((resolve) => {
            resolveSubmitResponse = resolve;
        }),
    });
    const staleSubmit = changedDuringSubmit.submit();
    changedDuringSubmit.nameInput.value = "A different name";
    changedDuringSubmit.input();
    resolveSubmitResponse({ ok: true, json: async () => ({ exists: true }) });
    assert.strictEqual(await staleSubmit, true);
    assert.strictEqual(changedDuringSubmit.dialog.open, false);
    assert.strictEqual(changedDuringSubmit.nativeSubmissionCount, 0);

    const failed = initializeAddRecord({
        fetch: async () => {
            throw new Error("Network unavailable");
        },
    });
    await failed.blur();
    assert.strictEqual(failed.dialog.open, false);
    await failed.submit();
    await failed.lastSubmissionPromise;
    assert.strictEqual(failed.nativeSubmissionCount, 1);

    const serverDuplicate = initializeAddRecord({ openOnLoad: true });
    assert.strictEqual(serverDuplicate.dialog.open, true);
    assert.strictEqual(serverDuplicate.modalOpenCount, 1);

    console.log("Add-record dialog interaction tests passed.");
}

runTests().catch((error) => {
    console.error(error);
    process.exitCode = 1;
});