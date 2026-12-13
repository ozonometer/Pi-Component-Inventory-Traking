const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const script = fs.readFileSync(path.join(__dirname, "..", "static", "add_record.js"), "utf8");

function initializeAddRecord({ fetch, openOnLoad = false } = {}) {
    const nameHandlers = {};
    const checkboxHandlers = {};
    const quantityButtons = Array.from({ length: 6 }, (_, index) => {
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
    };
    const dialog = {
        dataset: { openOnLoad: String(openOnLoad) },
        open: false,
        showModal() {
            this.open = true;
            modalOpenCount += 1;
        },
    };
    const document = {
        querySelector(selector) {
            assert.strictEqual(selector, "[data-add-record-form]");
            return form;
        },
        getElementById(id) {
            assert.strictEqual(id, "duplicate-name-dialog");
            return dialog;
        },
    };

    vm.runInNewContext(script, {
        document,
        window: { fetch },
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
    assert.strictEqual(shortcuts.quantityButtons.length, 6);
    shortcuts.quantityButtons.forEach((button, index) => {
        button.click();
        assert.strictEqual(shortcuts.quantityInput.value, String(index + 1));
    });
    shortcuts.quantityInput.value = "17";
    assert.strictEqual(shortcuts.quantityInput.value, "17");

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

    const failed = initializeAddRecord({
        fetch: async () => {
            throw new Error("Network unavailable");
        },
    });
    await failed.blur();
    assert.strictEqual(failed.dialog.open, false);

    const serverDuplicate = initializeAddRecord({ openOnLoad: true });
    assert.strictEqual(serverDuplicate.dialog.open, true);
    assert.strictEqual(serverDuplicate.modalOpenCount, 1);

    console.log("Add-record dialog interaction tests passed.");
}

runTests().catch((error) => {
    console.error(error);
    process.exitCode = 1;
});