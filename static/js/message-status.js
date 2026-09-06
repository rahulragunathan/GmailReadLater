/**
 * Read/Read-Later status for the message page.
 *
 * Owns the two toggle buttons and the auto-mark-as-read timer. Extracted from
 * the inline script in templates/message.html so this logic can be tested:
 * a failed status lookup used to leave the buttons reading "Loading..." and
 * still arm the auto-mark timer off a default `is_read: false`, which sent a
 * real write to Gmail on the strength of a lookup that had failed (KI-04).
 *
 * The rule here: never act on a status we did not actually receive.
 */
(function () {
  "use strict";

  var AUTO_MARK_DELAY_MS = 3000;

  var messageId = null;
  var onAutoMark = null;
  var autoMarkTimeout = null;

  // null means "not known" — distinct from a real answer. Nothing reads it
  // until a load has succeeded.
  var messageStatus = null;

  function el(id) {
    return document.getElementById(id);
  }

  function applyStatus(status) {
    var readBtn = el("toggleReadBtn");
    var readBtnText = el("readBtnText");
    var readLaterBtn = el("toggleReadLaterBtn");
    var readLaterBtnText = el("readLaterBtnText");

    if (status.is_read) {
      readBtnText.textContent = "Mark as Unread";
      readBtn.classList.remove("btn-read");
      readBtn.classList.add("btn-unread");
    } else {
      readBtnText.textContent = "Mark as Read";
      readBtn.classList.remove("btn-unread");
      readBtn.classList.add("btn-read");
    }
    readBtn.disabled = false;

    if (status.has_read_later) {
      readLaterBtnText.textContent = "Remove from Read Later";
      readLaterBtn.classList.remove("btn-add-label");
      readLaterBtn.classList.add("btn-remove");
    } else {
      readLaterBtnText.textContent = "Add to Read Later";
      readLaterBtn.classList.remove("btn-remove");
      readLaterBtn.classList.add("btn-add-label");
    }
    readLaterBtn.disabled = false;
  }

  /**
   * Disable both toggles and say why.
   *
   * Disabling matters most on a REFRESH: by then the buttons are enabled and
   * carry the pre-action state, so a relabel alone would leave a clickable
   * control that sends the wrong toggle.
   */
  function showStatusUnavailable() {
    var readBtn = el("toggleReadBtn");
    var readLaterBtn = el("toggleReadLaterBtn");

    el("readBtnText").textContent = "Status unavailable";
    el("readLaterBtnText").textContent = "Status unavailable";
    readBtn.disabled = true;
    readLaterBtn.disabled = true;
  }

  /**
   * Fetch the current status and update the buttons.
   *
   * @returns {Promise<boolean>} true when a real status was applied.
   */
  async function loadMessageStatus() {
    try {
      var response = await fetch("/api/message/" + messageId + "/status");
      var result = await response.json();

      if (!result.success) {
        console.error("Error loading status:", result.error);
        messageStatus = null;
        showStatusUnavailable();
        return false;
      }

      messageStatus = {
        is_read: result.data.is_read,
        has_read_later: result.data.has_read_later,
      };
      applyStatus(messageStatus);
      return true;
    } catch (error) {
      console.error("Error loading message status:", error);
      messageStatus = null;
      showStatusUnavailable();
      return false;
    }
  }

  function cancelAutoMark() {
    if (autoMarkTimeout) {
      clearTimeout(autoMarkTimeout);
      autoMarkTimeout = null;
    }
  }

  /**
   * Load the status, then arm auto-mark-as-read only if the load succeeded
   * AND reported the message unread.
   *
   * @returns {Promise<boolean>} whether a real status was loaded.
   */
  async function initMessageStatus(options) {
    messageId = options.messageId;
    onAutoMark = options.onAutoMark || null;

    var loaded = await loadMessageStatus();
    if (loaded && !messageStatus.is_read && onAutoMark) {
      autoMarkTimeout = setTimeout(function () {
        autoMarkTimeout = null;
        onAutoMark();
      }, AUTO_MARK_DELAY_MS);
    }
    return loaded;
  }

  function getMessageStatus() {
    return messageStatus;
  }

  window.initMessageStatus = initMessageStatus;
  window.refreshMessageStatus = loadMessageStatus;
  window.cancelAutoMarkAsRead = cancelAutoMark;
  window.getMessageStatus = getMessageStatus;
})();
