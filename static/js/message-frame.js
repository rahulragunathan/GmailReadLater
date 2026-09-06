// Sizes the sandboxed email iframe (#messageBody) to its content height.
//
// The email body renders in <iframe sandbox="allow-same-origin ..."> with no
// allow-scripts, so no email JS runs, but the parent — being same-origin — can
// read the inner document to measure it. That is the only reason
// allow-same-origin is present; removing it silently breaks this file.
(function () {
    "use strict";

    // The frame is sized from content an email author controls, so the
    // measurement is untrusted input. Without a ceiling, body{height:1e7px}
    // makes the parent page ten million pixels tall and pushes the app's own
    // chrome off screen. 50k px is roughly a 60-screen newsletter — longer
    // than anything real, short enough that hitting the cap degrades to an
    // inner scrollbar rather than an unusable page.
    var MAX_HEIGHT = 50000;

    // Re-measure at most this often while content keeps changing. One pass per
    // animation frame still lets a CSS height animation — @keyframes needs no
    // script — force a synchronous layout at 60-120Hz forever. Legitimate late
    // growth (an image, a webfont) tolerates this latency easily.
    var THROTTLE_MS = 150;

    // Per-frame state: the live observer, a generation counter, and any
    // pending timer. Keyed weakly so a discarded frame takes its state with it.
    var frames = new WeakMap();

    // Reading contentDocument throws if the document is unreadable — a
    // cross-origin frame, or one torn down mid-navigation. Both callers treat
    // that the same way, so the guard lives here once.
    function readDocument(frame) {
        try {
            return frame.contentDocument || null;
        } catch (e) {
            return null;
        }
    }

    function measure(doc) {
        // documentElement can overflow past body (margins, absolutely
        // positioned content), so body.scrollHeight alone under-sizes the
        // frame and clips the email.
        var body = doc.body ? doc.body.scrollHeight : 0;
        var root = doc.documentElement ? doc.documentElement.scrollHeight : 0;
        return Math.max(body, root);
    }

    function teardown(frame) {
        var state = frames.get(frame);
        if (!state) {
            return;
        }
        // Bump the generation first: a timer already in flight checks it and
        // becomes a no-op, so a stale closure cannot write a height measured
        // against the previous document.
        state.generation += 1;
        if (state.observer) {
            state.observer.disconnect();
        }
        if (state.timer !== null && typeof clearTimeout === "function") {
            clearTimeout(state.timer);
        }
        frames.delete(frame);
    }

    function sizeMessageFrame(frame) {
        // Tear down unconditionally, before reading the new document. Doing it
        // afterwards leaked the old observer whenever the new document turned
        // out to be unreadable and we returned early.
        teardown(frame);

        // An unreadable document leaves the CSS min-height in place; a height
        // bug is cosmetic, never a security issue.
        var doc = readDocument(frame);
        if (!doc || !doc.body) {
            return;
        }

        var state = { observer: null, timer: null, generation: 0, applied: null };
        frames.set(frame, state);
        var generation = state.generation;

        var apply = function () {
            if (frames.get(frame) !== state || state.generation !== generation) {
                return; // superseded by a later sizeMessageFrame call
            }
            // Reset first. A tall frame gives its document a tall viewport, so
            // measuring without resetting reads the previous height straight
            // back and the frame can only ever grow.
            frame.style.height = "0px";
            var next = Math.min(measure(doc), MAX_HEIGHT);
            if (next === state.applied) {
                frame.style.height = state.applied + "px";
                return;
            }
            state.applied = next;
            frame.style.height = next + "px";
        };
        apply();

        if (typeof ResizeObserver !== "function") {
            return;
        }
        state.observer = new ResizeObserver(function () {
            if (state.timer !== null) {
                return; // a measurement is already pending
            }
            state.timer = setTimeout(function () {
                state.timer = null;
                apply();
            }, THROTTLE_MS);
        });
        state.observer.observe(doc.body);
        // documentElement too: a late image in an absolutely positioned
        // container grows the document without changing the body's box.
        if (doc.documentElement) {
            state.observer.observe(doc.documentElement);
        }
    }

    function initMessageFrame(frame) {
        if (!frame) {
            return;
        }
        // srcdoc may have finished parsing before this script ran, in which
        // case no further load event is coming.
        var doc = readDocument(frame);
        if (doc && doc.readyState === "complete") {
            sizeMessageFrame(frame);
        }
        frame.addEventListener("load", function () {
            sizeMessageFrame(frame);
        });
    }

    window.sizeMessageFrame = sizeMessageFrame;
    window.initMessageFrame = initMessageFrame;

    function boot() {
        initMessageFrame(document.getElementById("messageBody"));
    }
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", boot);
    } else {
        boot();
    }
})();
