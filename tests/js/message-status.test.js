import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, test, expect, vi } from "vitest";

// message-status.js is a classic IIFE script (no ES exports); load it by
// executing its source in the jsdom global scope, which attaches
// initMessageStatus / refreshMessageStatus to window. Same pattern as
// message-frame.test.js. Path resolves from the repo root (vitest's cwd).
const SRC = readFileSync(
  resolve(process.cwd(), "static/js/message-status.js"),
  "utf8",
);

function loadModule() {
  new Function(SRC)();
}

// The two toggles as message.html server-renders them: disabled, reading
// "Loading...". That starting state is what the failure path must preserve.
function renderButtons() {
  document.body.innerHTML = `
    <button id="toggleReadBtn" class="btn btn-toggle" disabled>
      <span id="readBtnText">Loading...</span>
    </button>
    <button id="toggleReadLaterBtn" class="btn btn-toggle" disabled>
      <span id="readLaterBtnText">Loading...</span>
    </button>
  `;
}

function okResponse(data) {
  return { json: async () => ({ success: true, data }) };
}

function apiErrorResponse() {
  // What api_handler returns for a Gmail failure after KI-01/KI-04: a 502
  // carrying success:false, NOT a rejected fetch.
  return { json: async () => ({ success: false, error: "Gmail API error occurred" }) };
}

const readBtn = () => document.getElementById("toggleReadBtn");
const readLaterBtn = () => document.getElementById("toggleReadLaterBtn");
const readText = () => document.getElementById("readBtnText").textContent;
const readLaterText = () =>
  document.getElementById("readLaterBtnText").textContent;

beforeEach(() => {
  renderButtons();
  vi.restoreAllMocks();
  loadModule();
});

describe("successful status load", () => {
  test("applies is_read and has_read_later to the button labels", async () => {
    global.fetch = vi.fn(async () =>
      okResponse({ is_read: true, has_read_later: true }),
    );
    await window.initMessageStatus({ messageId: "m1", onAutoMark: vi.fn() });

    expect(readText()).toBe("Mark as Unread");
    expect(readLaterText()).toBe("Remove from Read Later");
    expect(readBtn().disabled).toBe(false);
    expect(readLaterBtn().disabled).toBe(false);
  });

  test("arms auto-mark when the message is unread", async () => {
    vi.useFakeTimers();
    const onAutoMark = vi.fn();
    global.fetch = vi.fn(async () =>
      okResponse({ is_read: false, has_read_later: false }),
    );

    await window.initMessageStatus({ messageId: "m1", onAutoMark });
    await vi.advanceTimersByTimeAsync(3000);

    expect(onAutoMark).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });

  test("does not arm auto-mark when the message is already read", async () => {
    vi.useFakeTimers();
    const onAutoMark = vi.fn();
    global.fetch = vi.fn(async () =>
      okResponse({ is_read: true, has_read_later: false }),
    );

    await window.initMessageStatus({ messageId: "m1", onAutoMark });
    await vi.advanceTimersByTimeAsync(3000);

    expect(onAutoMark).not.toHaveBeenCalled();
    vi.useRealTimers();
  });
});

describe("failed status load", () => {
  // KI-04 / finding F-03. The old inline code defaulted messageStatus to
  // {is_read: false} and returned early on failure, so a failed lookup
  // silently scheduled a real mark-as-read write against Gmail.
  test("does not arm auto-mark when the status call fails", async () => {
    vi.useFakeTimers();
    const onAutoMark = vi.fn();
    global.fetch = vi.fn(async () => apiErrorResponse());

    await window.initMessageStatus({ messageId: "m1", onAutoMark });
    await vi.advanceTimersByTimeAsync(3000);

    expect(onAutoMark).not.toHaveBeenCalled();
    vi.useRealTimers();
  });

  test("does not arm auto-mark when the fetch itself rejects", async () => {
    vi.useFakeTimers();
    const onAutoMark = vi.fn();
    global.fetch = vi.fn(async () => {
      throw new Error("offline");
    });

    await window.initMessageStatus({ messageId: "m1", onAutoMark });
    await vi.advanceTimersByTimeAsync(3000);

    expect(onAutoMark).not.toHaveBeenCalled();
    vi.useRealTimers();
  });

  test("says the status is unavailable and leaves both buttons disabled", async () => {
    global.fetch = vi.fn(async () => apiErrorResponse());

    await window.initMessageStatus({ messageId: "m1", onAutoMark: vi.fn() });

    expect(readText()).toBe("Status unavailable");
    expect(readLaterText()).toBe("Status unavailable");
    expect(readBtn().disabled).toBe(true);
    expect(readLaterBtn().disabled).toBe(true);
  });
});

describe("failed refresh after a successful load", () => {
  // Finding F-04. The buttons are enabled by now, so a failed refresh that
  // only relabels them leaves a live control carrying stale state: the next
  // click sends the wrong toggle.
  test("disables both buttons again", async () => {
    global.fetch = vi
      .fn()
      .mockImplementationOnce(async () =>
        okResponse({ is_read: false, has_read_later: false }),
      )
      .mockImplementationOnce(async () => apiErrorResponse());

    await window.initMessageStatus({ messageId: "m1", onAutoMark: vi.fn() });
    expect(readBtn().disabled).toBe(false);

    await window.refreshMessageStatus();

    expect(readBtn().disabled).toBe(true);
    expect(readLaterBtn().disabled).toBe(true);
    expect(readText()).toBe("Status unavailable");
  });
});

describe("reported state", () => {
  test("refreshMessageStatus resolves false on failure and true on success", async () => {
    global.fetch = vi
      .fn()
      .mockImplementationOnce(async () => apiErrorResponse())
      .mockImplementationOnce(async () =>
        okResponse({ is_read: true, has_read_later: false }),
      );

    expect(await window.initMessageStatus({ messageId: "m1" })).toBe(false);
    expect(await window.refreshMessageStatus()).toBe(true);
  });

  test("requests the status endpoint for the given message id", async () => {
    global.fetch = vi.fn(async () =>
      okResponse({ is_read: true, has_read_later: false }),
    );
    await window.initMessageStatus({ messageId: "abc123" });
    expect(global.fetch).toHaveBeenCalledWith("/api/message/abc123/status");
  });
});
