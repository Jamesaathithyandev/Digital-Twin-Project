import '@testing-library/jest-dom';

// Ensure jsdom realm uses Node's native globalThis AbortController and AbortSignal for native fetch compatibility
if (typeof globalThis.AbortController !== 'undefined') {
  window.AbortController = globalThis.AbortController;
  window.AbortSignal = globalThis.AbortSignal;
}
