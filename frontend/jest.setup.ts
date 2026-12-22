import "@testing-library/jest-dom";

// jsdom implements neither Element.scrollTo nor ResizeObserver. Both exist in
// every browser the app targets, so stub them here rather than guarding the
// components against an environment that only ever occurs under test.
if (typeof Element !== "undefined" && !Element.prototype.scrollTo) {
  Element.prototype.scrollTo = function scrollTo() {};
}

if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}
