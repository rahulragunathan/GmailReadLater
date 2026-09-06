import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, test, expect, vi } from "vitest";

// message-frame.js is a classic IIFE script (no ES exports); load it by
// executing its source in the jsdom global scope, which attaches
// sizeMessageFrame / initMessageFrame to window. Same pattern as
// random-nav.test.js. Path resolves from the repo root (vitest's cwd).
const SRC = readFileSync(
  resolve(process.cwd(), "static/js/message-frame.js"),
  "utf8",
);

function loadModule() {
  new Function(SRC)();
}

// The production cap, asserted literally rather than read back from the
// module: comparing the result against the implementation's own constant
// passes at any cap, including the 2,000,000px this value replaced.
const CAP = 50000;
// Must exceed the module's THROTTLE_MS.
const THROTTLE = 150;

// A stand-in for an <iframe> whose inner document we control. jsdom has no
// layout engine, so scrollHeight is whatever we model it as — these tests
// cover wiring and arithmetic, never real pixel geometry.
//
// It models one real behaviour that matters: a tall iframe element gives its
// inner document a tall viewport, so body.scrollHeight never reports less than
// the element's own height. That is the ratchet the production code resets
// height to 0 to escape, and a fake with a fixed scrollHeight cannot show it.
function fakeFrame({ bodyHeight = 0, docHeight = 0, readyState = "complete" } = {}) {
  const frame = {
    style: {},
    listeners: {},
    addEventListener(type, fn) {
      (this.listeners[type] = this.listeners[type] || []).push(fn);
    },
    fire(type) {
      (this.listeners[type] || []).forEach((fn) => fn());
    },
  };
  const content = { body: bodyHeight, root: docHeight };
  const viewport = () => parseInt(frame.style.height, 10) || 0;
  let reads = 0;
  frame.contentDocument = {
    readyState,
    body: {
      get scrollHeight() {
        reads += 1;
        return Math.max(content.body, viewport());
      },
    },
    documentElement: {
      get scrollHeight() {
        return Math.max(content.root, viewport());
      },
    },
  };
  frame.measurements = () => reads;
  frame.resetMeasurements = () => {
    reads = 0;
  };
  frame.setContentHeight = (px) => {
    content.body = px;
    content.root = px;
  };
  // Grow only the root box — a late image inside an absolutely positioned
  // container does this without changing the body's observed box.
  frame.setRootHeight = (px) => {
    content.root = px;
  };
  return frame;
}

// Models a real ResizeObserver closely enough to catch the mutations that a
// call-spy cannot: it refuses to deliver after disconnect(), and it delivers
// only for targets it is actually observing.
class FakeResizeObserver {
  constructor(cb) {
    this.cb = cb;
    this.observed = [];
    this.disconnected = false;
    FakeResizeObserver.instances.push(this);
  }
  observe(el) {
    this.observed.push(el);
  }
  disconnect() {
    this.disconnected = true;
    this.observed = [];
  }
  deliver(target) {
    if (this.disconnected) return false;
    if (target && !this.observed.includes(target)) return false;
    this.cb([{ target }], this);
    return true;
  }
  static live() {
    return FakeResizeObserver.instances.filter((o) => !o.disconnected);
  }
}

function useObserver() {
  global.ResizeObserver = FakeResizeObserver;
  window.ResizeObserver = FakeResizeObserver;
}

beforeEach(() => {
  FakeResizeObserver.instances = [];
  document.body.innerHTML = "";
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  delete global.ResizeObserver;
  delete window.ResizeObserver;
});

describe("sizeMessageFrame", () => {
  test("sizes the frame from the taller of body and documentElement", () => {
    loadModule();
    // documentElement overflows past body: body.scrollHeight alone would
    // under-size the frame and clip the email.
    const frame = fakeFrame({ bodyHeight: 300, docHeight: 780 });
    window.sizeMessageFrame(frame);
    expect(frame.style.height).toBe("780px");
  });

  test("clamps a hostile height to exactly the cap", () => {
    loadModule();
    // An email controls its own content, so body{height:10000000px} would
    // otherwise make the parent page ten million pixels tall.
    const frame = fakeFrame({ bodyHeight: 10000000, docHeight: 10000000 });
    window.sizeMessageFrame(frame);
    expect(frame.style.height).toBe(`${CAP}px`);
  });

  test("applies a height one pixel under the cap unchanged", () => {
    loadModule();
    const frame = fakeFrame({ bodyHeight: CAP - 1, docHeight: CAP - 1 });
    window.sizeMessageFrame(frame);
    expect(frame.style.height).toBe(`${CAP - 1}px`);
  });

  test("clamps a height one pixel over the cap", () => {
    loadModule();
    const frame = fakeFrame({ bodyHeight: CAP + 1, docHeight: CAP + 1 });
    window.sizeMessageFrame(frame);
    expect(frame.style.height).toBe(`${CAP}px`);
  });

  test("resets height before measuring so the frame can shrink back", () => {
    loadModule();
    const frame = fakeFrame({ bodyHeight: 500, docHeight: 500 });
    // A previous, larger measurement is still on the element. Measuring
    // without resetting reads the inflated viewport back and the frame can
    // only ever grow.
    frame.style.height = "9000px";
    window.sizeMessageFrame(frame);
    expect(frame.style.height).toBe("500px");
  });

  test("re-sizes when a late image grows the body", () => {
    useObserver();
    loadModule();
    const frame = fakeFrame({ bodyHeight: 300, docHeight: 300 });
    window.sizeMessageFrame(frame);

    frame.setContentHeight(900);
    expect(
      FakeResizeObserver.instances[0].deliver(frame.contentDocument.body),
    ).toBe(true);
    vi.advanceTimersByTime(THROTTLE);
    expect(frame.style.height).toBe("900px");
  });

  test("re-sizes when growth is on the root box only", () => {
    useObserver();
    loadModule();
    const frame = fakeFrame({ bodyHeight: 300, docHeight: 300 });
    window.sizeMessageFrame(frame);

    // Only documentElement grows. Observing the body alone would leave the
    // frame short with an inner scrollbar.
    frame.setRootHeight(1200);
    expect(
      FakeResizeObserver.instances[0].deliver(
        frame.contentDocument.documentElement,
      ),
    ).toBe(true);
    vi.advanceTimersByTime(THROTTLE);
    expect(frame.style.height).toBe("1200px");
  });

  test("throttles a sustained burst to one measurement per interval", () => {
    useObserver();
    loadModule();
    const frame = fakeFrame({ bodyHeight: 400, docHeight: 400 });
    window.sizeMessageFrame(frame);

    // CSS alone can animate the body height — @keyframes needs no script —
    // firing the observer every frame. Without throttling, each callback
    // forces its own synchronous layout and the tab locks up.
    frame.resetMeasurements();
    const observer = FakeResizeObserver.instances[0];
    // Spread the burst across simulated time, the way an animation actually
    // fires. Delivering all 50 synchronously would pass even with no throttle
    // at all, because no timer gets a chance to run in between.
    for (let i = 0; i < 50; i += 1) {
      observer.deliver(frame.contentDocument.body);
      vi.advanceTimersByTime(10);
    }
    // 500ms of continuous change, throttled at 150ms: a handful of passes,
    // not fifty.
    expect(frame.measurements()).toBeLessThanOrEqual(5);
    expect(frame.measurements()).toBeGreaterThan(0);
  });

  test("stops the old observer delivering after a re-init", () => {
    useObserver();
    loadModule();
    const frame = fakeFrame({ bodyHeight: 300, docHeight: 300 });
    window.sizeMessageFrame(frame);
    const first = FakeResizeObserver.instances[0];

    window.sizeMessageFrame(frame);
    expect(FakeResizeObserver.live()).toHaveLength(1);
    // The old observer must be inert, not merely flagged: delivering through
    // it must not reach the module.
    expect(first.deliver(frame.contentDocument.body)).toBe(false);
  });

  test("a timer pending from a superseded init cannot write a height", () => {
    useObserver();
    loadModule();
    const frame = fakeFrame({ bodyHeight: 300, docHeight: 300 });
    window.sizeMessageFrame(frame);

    // Schedule a measurement, then re-init before it fires.
    FakeResizeObserver.instances[0].deliver(frame.contentDocument.body);
    frame.setContentHeight(4000);
    window.sizeMessageFrame(frame);
    const afterReinit = frame.style.height;

    // No pending timer may survive the re-init. Asserting only the height
    // passes even without clearTimeout(), because the generation guard makes
    // the stale callback a no-op — the timer still fires, it just does
    // nothing, and the leak goes unnoticed.
    expect(vi.getTimerCount()).toBe(0);

    vi.advanceTimersByTime(THROTTLE * 2);
    expect(frame.style.height).toBe(afterReinit);
  });

  test("is inert when the frame document cannot be read", () => {
    loadModule();
    const frame = {
      style: {},
      get contentDocument() {
        throw new Error("SecurityError: cross-origin");
      },
      addEventListener() {},
    };
    expect(() => window.sizeMessageFrame(frame)).not.toThrow();
  });

  test("is inert when the document has no body yet", () => {
    loadModule();
    const frame = { style: {}, contentDocument: {}, addEventListener() {} };
    expect(() => window.sizeMessageFrame(frame)).not.toThrow();
    expect(frame.style.height).toBeUndefined();
  });

  test("disconnects the old observer even when the new document is unreadable", () => {
    useObserver();
    loadModule();
    const frame = fakeFrame({ bodyHeight: 300, docHeight: 300 });
    window.sizeMessageFrame(frame);
    const first = FakeResizeObserver.instances[0];

    // Navigation left the frame without a readable document. Returning early
    // without tearing down leaks the observer and its document reference.
    frame.contentDocument = {};
    window.sizeMessageFrame(frame);
    expect(first.disconnected).toBe(true);
  });
});

describe("initMessageFrame", () => {
  test("sizes immediately when the srcdoc document is already complete", () => {
    loadModule();
    const frame = fakeFrame({ bodyHeight: 420, docHeight: 420 });
    window.initMessageFrame(frame);
    expect(frame.style.height).toBe("420px");
  });

  test("does not size early when the document is still loading", () => {
    loadModule();
    const frame = fakeFrame({
      bodyHeight: 420,
      docHeight: 420,
      readyState: "loading",
    });
    window.initMessageFrame(frame);
    expect(frame.style.height).toBeUndefined();
  });

  test("re-sizes on every load event", () => {
    loadModule();
    const frame = fakeFrame({
      bodyHeight: 100,
      docHeight: 100,
      readyState: "loading",
    });
    window.initMessageFrame(frame);

    frame.setContentHeight(640);
    frame.fire("load");
    expect(frame.style.height).toBe("640px");
  });

  test("is a no-op when the frame is absent", () => {
    loadModule();
    expect(() => window.initMessageFrame(null)).not.toThrow();
  });
});

describe("bootstrap", () => {
  // Without these, deleting boot() and its DOMContentLoaded wiring passes
  // every other test in this file while the iframe is never initialized in
  // production. The route test only proves the <script> tag is present.
  function installFrame({ readyState = "complete", height = 512 } = {}) {
    const el = document.createElement("iframe");
    el.id = "messageBody";
    document.body.appendChild(el);
    Object.defineProperty(el, "contentDocument", {
      configurable: true,
      value: {
        readyState,
        body: { scrollHeight: height },
        documentElement: { scrollHeight: height },
      },
    });
    return el;
  }

  test("sizes #messageBody on load without any explicit call", () => {
    const el = installFrame({ readyState: "complete", height: 512 });
    loadModule();
    expect(el.style.height).toBe("512px");
  });

  test("initializes #messageBody once the iframe fires load", () => {
    const el = installFrame({ readyState: "loading", height: 333 });
    loadModule();
    // Still loading, so nothing yet — but the load listener must be wired.
    expect(el.style.height).toBe("");
    el.dispatchEvent(new window.Event("load"));
    expect(el.style.height).toBe("333px");
  });

  test("defers bootstrap until DOMContentLoaded when the page is loading", () => {
    // The outer document is still parsing, so #messageBody may not exist yet.
    // Without this the DOMContentLoaded registration can be deleted and every
    // other test still passes, because they all run against a ready document.
    const readyState = vi
      .spyOn(document, "readyState", "get")
      .mockReturnValue("loading");
    try {
      loadModule();
      const el = installFrame({ readyState: "complete", height: 777 });
      document.dispatchEvent(new window.Event("DOMContentLoaded"));
      expect(el.style.height).toBe("777px");
    } finally {
      readyState.mockRestore();
    }
  });
});
