const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const script = fs.readFileSync(path.join(__dirname, "..", "static", "layout.js"), "utf8");

function initializeLayout(savedWidth, storageUnavailable = false) {
    const classes = new Set();
    const attributes = {};
    let clickHandler;
    let readyHandler;
    let storedWidth = savedWidth;
    const button = {
        textContent: "",
        addEventListener(event, handler) {
            assert.strictEqual(event, "click");
            clickHandler = handler;
        },
        setAttribute(name, value) {
            attributes[name] = value;
        },
    };
    const document = {
        documentElement: {
            classList: {
                add(name) {
                    classes.add(name);
                },
                contains(name) {
                    return classes.has(name);
                },
                toggle(name, enabled) {
                    if (enabled) {
                        classes.add(name);
                    } else {
                        classes.delete(name);
                    }
                },
            },
        },
        readyState: "loading",
        addEventListener(event, handler) {
            assert.strictEqual(event, "DOMContentLoaded");
            readyHandler = handler;
        },
        getElementById(id) {
            assert.strictEqual(id, "width-toggle");
            return button;
        },
    };
    const localStorage = {
        getItem() {
            if (storageUnavailable) {
                throw new Error("Storage is unavailable");
            }
            return storedWidth;
        },
        setItem(key, value) {
            if (storageUnavailable) {
                throw new Error("Storage is unavailable");
            }
            storedWidth = value;
        },
    };

    vm.runInNewContext(script, { document, window: { localStorage } });
    readyHandler();

    return {
        attributes,
        button,
        click() {
            clickHandler();
        },
        classes,
        storedWidth: () => storedWidth,
    };
}

const restored = initializeLayout("auto");
assert(restored.classes.has("full-width"));
assert.strictEqual(restored.attributes["aria-pressed"], "true");
assert.strictEqual(restored.button.textContent, "Full Screen");
restored.click();
assert(!restored.classes.has("full-width"));
assert.strictEqual(restored.button.textContent, "Compact");
assert.strictEqual(restored.storedWidth(), "1200");

const defaultWidth = initializeLayout("1200");
assert(!defaultWidth.classes.has("full-width"));
assert.strictEqual(defaultWidth.button.textContent, "Compact");
defaultWidth.click();
assert(defaultWidth.classes.has("full-width"));
assert.strictEqual(defaultWidth.button.textContent, "Full Screen");
assert.strictEqual(defaultWidth.storedWidth(), "auto");

const unavailableStorage = initializeLayout(null, true);
assert(!unavailableStorage.classes.has("full-width"));
unavailableStorage.click();
assert(unavailableStorage.classes.has("full-width"));
assert.strictEqual(unavailableStorage.attributes["aria-pressed"], "true");

console.log("Layout preference tests passed.");