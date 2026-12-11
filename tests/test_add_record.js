const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const script = fs.readFileSync(path.join(__dirname, "..", "static", "add_record.js"), "utf8");

function initializeAddRecord({ fetch, openOnLoad = false } = {}) {
    let blurHandler;
    let modalOpenCount = 0;
    const nameInput = {
        value: "2N2222 & AC/DC",
        dataset: { nameCheckUrl: "/inventory/transistors/name-exists" },
        addEventListener(event, handler) {
            assert.strictEqual(event, "blur");
            blurHandler = handler;
        },
    };
    const form = {
        querySelector(selector) {
            assert.strictEqual(selector, 'input[name="name"]');
            return nameInput;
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
            return blurHandler();
        },
        dialog,
        get modalOpenCount() {
            return modalOpenCount;
        },
        nameInput,
    };
}

async function runTests() {
    let requestedUrl;
    const duplicate = initializeAddRecord({
        fetch: async (url) => {
            requestedUrl = url;
            return { ok: true, json: async () => ({ exists: true }) };
        },
    });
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