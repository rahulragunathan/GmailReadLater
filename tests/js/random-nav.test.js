import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, test, expect } from "vitest";

// message-management.js is a classic IIFE script (no ES exports); load it by
// executing its source in the jsdom global scope, which attaches the public
// aliases (initializeMessageManagement, ...) to window. Path is resolved from
// the repo root (vitest's cwd).
const SRC = readFileSync(
  resolve(process.cwd(), "static/js/message-management.js"),
  "utf8",
);

function loadModule() {
  // In a browser the script's top-level `function` declarations become window
  // properties; inside new Function() they're local, so bind them explicitly
  // (in the same scope) to mirror the template's global calls.
  const bootstrap = `${SRC}
    ;window.initializeMessageManagement = initializeMessageManagement;
    window.callApi = callApi;
    window.getCSRFToken = getCSRFToken;`;
  new Function(bootstrap)();
}

beforeEach(() => {
  document.body.innerHTML = `
    <div class="page-header"><h1>Media Archive/Tech</h1></div>
    <div id="emailsHeader" data-total="2" data-unread="0"></div>
    <div id="messageList" class="message-list">
      <div class="message-card" data-message-id="m1"></div>
      <div class="message-card" data-message-id="m2"></div>
    </div>
    <button id="randomEmail">Random</button>
  `;
  sessionStorage.clear();
  // showLoading/hideLoading are globals defined in base.html; stub them here.
  window.showLoading = () => {};
  window.hideLoading = () => {};
  loadModule();
});

test("Random open saves nav context so Back returns to the folder", () => {
  window.initializeMessageManagement({ currentLabel: "Media Archive/Tech" });

  document.getElementById("randomEmail").click();

  const raw = sessionStorage.getItem("emailNavContext");
  expect(raw).toBeTruthy();
  const ctx = JSON.parse(raw);
  expect(ctx.messageIds).toEqual(["m1", "m2"]);
  // The opened (random) id is one of the visible cards, recorded at its index
  expect(["m1", "m2"]).toContain(ctx.messageIds[ctx.currentIndex]);
  expect(ctx.labelName).toBe("Media Archive/Tech");
});
