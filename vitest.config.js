import { defineConfig } from "vitest/config";

// Client-side JS tests run in a jsdom DOM. message-management.js is a classic
// (non-module) IIFE script, so tests load it via readFileSync + new Function
// rather than import — see tests/js/README or the individual test files.
export default defineConfig({
  test: {
    environment: "jsdom",
    include: ["tests/js/**/*.test.js"],
  },
});
