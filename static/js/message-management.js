/**
 * Message Management JavaScript Module
 *
 * This module provides shared functionality for email list views using the
 * IIFE (Immediately Invoked Function Expression) module pattern to encapsulate
 * all internal state and prevent global namespace pollution.
 *
 * Features:
 *   - Multi-select mode with checkboxes
 *   - Bulk operations (mark read/unread, add/remove labels, delete)
 *   - Random email selection
 *   - Selection state management
 *   - Bulk action bar UI
 *   - Client-side sorting and grouping
 *   - Sender filtering
 *   - Session-based preference persistence
 *   - Navigation context for prev/next email navigation
 *
 * Security:
 *   - CSRF token included in all API requests via X-CSRFToken header
 *   - XSS prevention via escapeHtml() for user-generated content
 *
 * Architecture:
 *   All internal state and functions are encapsulated in the MessageManager
 *   closure. Only the public API is exposed:
 *   - MessageManager.initialize(options) - Initialize all functionality
 *   - MessageManager.callApi(url, options) - Make CSRF-protected API calls
 *   - MessageManager.getCSRFToken() - Get CSRF token from meta tag
 *
 *   Global function aliases are provided for template compatibility:
 *   - initializeMessageManagement(options)
 *   - callApi(url, options)
 *   - getCSRFToken()
 *
 * Usage:
 *   Call initializeMessageManagement(options) with configuration options:
 *   - readLaterLabel: The name of the Read Later label (for bulk operations)
 *   - messageIds: Array of message IDs (for random selection)
 *
 * Example:
 *   initializeMessageManagement({
 *       readLaterLabel: 'Read Later',
 *       messageIds: ['msg1', 'msg2', 'msg3']
 *   });
 */

// IIFE Module Pattern - encapsulates all internal state and functions
const MessageManager = (function() {
    'use strict';

    // ========================================================================
    // Private State
    // ========================================================================

    const state = {
        // Selection state
        selectMode: false,
        selectedMessages: new Set(),

        // Current view context (set in initialize)
        currentLabel: '',
        readLaterLabel: 'Read Later',

        // Header totals (whole label, not just loaded cards) + lazy loading
        totalEmails: 0,
        totalUnread: 0,
        loadingMore: false,

        // Sorting/grouping/filtering state
        currentSort: 'date',
        currentOrder: 'desc',
        groupedBySender: false,
        filteredSenders: [],  // Empty array means show all
        allSenders: []        // List of all unique senders in current view
    };

    // ========================================================================
    // Utility Functions
    // ========================================================================

    /**
     * Get CSRF token from meta tag
     * @returns {string} CSRF token value
     */
    function getCSRFToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute('content') : '';
    }

    /**
     * Make an API call with CSRF token and standardized error handling
     * @param {string} url - API endpoint URL
     * @param {Object} options - Fetch options (method, body, etc.)
     * @returns {Promise<Object>} Response data
     * @throws {Error} If the request fails or returns an error response
     */
    async function callApi(url, options = {}) {
        const defaultOptions = {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCSRFToken()
            }
        };

        const mergedOptions = {
            ...defaultOptions,
            ...options,
            headers: {
                ...defaultOptions.headers,
                ...(options.headers || {})
            }
        };

        if (options.body && typeof options.body === 'object') {
            mergedOptions.body = JSON.stringify(options.body);
        }

        try {
            const response = await fetch(url, mergedOptions);
            const data = await response.json();

            if (!data.success) {
                throw new Error(data.error || 'API request failed');
            }

            return data;
        } catch (error) {
            console.error(`API error for ${url}:`, error);
            throw error;
        }
    }

    /**
     * Get folder-specific storage key based on current URL path
     * @returns {string} Storage key for current folder
     */
    function getPrefsKey() {
        const path = window.location.pathname;
        return 'emailListPrefs_' + encodeURIComponent(path);
    }

    /**
     * Escape HTML to prevent XSS
     * @param {string} text - Text to escape
     * @returns {string} Escaped text
     */
    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    // ========================================================================
    // Preference Management
    // ========================================================================

    /**
     * Load sort/group/filter preferences from session storage (folder-specific)
     * @returns {Object} Preferences object
     */
    function loadPrefs() {
        try {
            const saved = sessionStorage.getItem(getPrefsKey());
            if (saved) return JSON.parse(saved);
        } catch (e) {
            console.warn('Failed to load preferences:', e);
        }
        return { sort: 'date', order: 'desc', groupBy: 'none', filteredSenders: [] };
    }

    /**
     * Save sort/group/filter preferences to session storage (folder-specific)
     */
    function savePrefs() {
        try {
            sessionStorage.setItem(getPrefsKey(), JSON.stringify({
                sort: state.currentSort,
                order: state.currentOrder,
                groupBy: state.groupedBySender ? 'sender' : 'none',
                filteredSenders: state.filteredSenders
            }));
        } catch (e) {
            console.warn('Failed to save preferences:', e);
        }
    }

    // ========================================================================
    // Selection Mode Functions
    // ========================================================================

    function initializeRandomEmail(messageIds) {
        const randomEmailBtn = document.getElementById('randomEmail');
        if (randomEmailBtn) {
            randomEmailBtn.addEventListener('click', function() {
                const messageCards = document.querySelectorAll('.message-card:not(.filtered-out)');
                if (messageCards.length > 0) {
                    showLoading('Opening random email...');
                    const randomIndex = Math.floor(Math.random() * messageCards.length);
                    const randomMessageId = messageCards[randomIndex].dataset.messageId;
                    // Save context so the message page's Back link returns to
                    // this folder, matching the card/subject-link open paths
                    saveNavigationContext(randomMessageId);
                    window.location.href = `/message/${randomMessageId}`;
                } else if (messageIds.length > 0) {
                    showLoading('Opening random email...');
                    const randomIndex = Math.floor(Math.random() * messageIds.length);
                    const randomMessageId = messageIds[randomIndex];
                    saveNavigationContext(randomMessageId);
                    window.location.href = `/message/${randomMessageId}`;
                }
            });
        }
    }

    function initializeSelectionMode() {
        const toggleSelectBtn = document.getElementById('toggleSelect');
        if (toggleSelectBtn) {
            toggleSelectBtn.addEventListener('click', function() {
                state.selectMode = !state.selectMode;
                this.classList.toggle('active', state.selectMode);

                const checkboxes = document.querySelectorAll('.message-checkbox');
                const selectionControls = document.getElementById('selectionControls');

                checkboxes.forEach(cb => cb.classList.toggle('hidden', !state.selectMode));
                if (selectionControls) {
                    selectionControls.classList.toggle('hidden', !state.selectMode);
                }

                if (!state.selectMode) {
                    clearSelection();
                }
            });
        }
    }

    function initializeSelectAllButtons() {
        const selectAllBtn = document.getElementById('selectAll');
        if (selectAllBtn) {
            selectAllBtn.addEventListener('click', function() {
                const checkboxes = document.querySelectorAll('.message-checkbox');
                checkboxes.forEach(cb => {
                    cb.checked = true;
                    state.selectedMessages.add(cb.dataset.messageId);
                });
                updateBulkActionBar();
            });
        }

        const deselectAllBtn = document.getElementById('deselectAll');
        if (deselectAllBtn) {
            deselectAllBtn.addEventListener('click', clearSelection);
        }
    }

    function initializeCheckboxHandlers() {
        document.addEventListener('change', function(e) {
            if (e.target.classList.contains('message-checkbox')) {
                const messageId = e.target.dataset.messageId;
                if (e.target.checked) {
                    state.selectedMessages.add(messageId);
                } else {
                    state.selectedMessages.delete(messageId);
                }
                updateBulkActionBar();
            }
        });
    }

    function updateBulkActionBar() {
        const bulkActions = document.getElementById('bulkActions');
        const count = state.selectedMessages.size;

        if (bulkActions) {
            if (count > 0) {
                bulkActions.classList.remove('hidden');
                const countSpans = document.querySelectorAll('.bulk-selection-count');
                countSpans.forEach(span => {
                    span.textContent = `${count} selected`;
                });
            } else {
                bulkActions.classList.add('hidden');
            }
        }

        const selectionCount = document.getElementById('selectionCount');
        if (selectionCount) {
            selectionCount.textContent = `${count} selected`;
        }
    }

    function initializeBulkActions(readLaterLabel) {
        document.querySelectorAll('.bulk-btn').forEach(btn => {
            btn.addEventListener('click', async function() {
                const action = this.dataset.action;
                const messageIds = Array.from(state.selectedMessages);

                if (messageIds.length === 0) return;

                if (action === 'delete') {
                    if (!confirm(`Are you sure you want to delete ${messageIds.length} email(s)?`)) {
                        return;
                    }
                }

                try {
                    showLoading(`Processing ${messageIds.length} email(s)...`);

                    let endpoint = '';
                    let body = { message_ids: messageIds };

                    switch(action) {
                        case 'mark-read':
                            endpoint = '/api/bulk/mark-read';
                            break;
                        case 'mark-unread':
                            endpoint = '/api/bulk/mark-unread';
                            break;
                        case 'add-read-later':
                            endpoint = '/api/bulk/add-label';
                            body.label = readLaterLabel;
                            break;
                        case 'remove-read-later':
                            endpoint = '/api/bulk/remove-label';
                            body.label = readLaterLabel;
                            break;
                        case 'delete':
                            endpoint = '/api/bulk/delete';
                            break;
                    }

                    const result = await callApi(endpoint, { body });

                    if (result.data && result.data.summary) {
                        const summary = result.data.summary;
                        if (summary.failed > 0) {
                            alert(`${summary.succeeded} succeeded, ${summary.failed} failed`);
                        }

                        if (summary.succeeded > 0) {
                            applyBulkResultToDom(action, result.data.results);
                            clearSelection();
                        }
                    }
                    hideLoading();
                } catch (error) {
                    hideLoading();
                    alert('Error: ' + error.message);
                }
            });
        });
    }

    /**
     * Update message cards in place after a bulk operation succeeds,
     * instead of reloading the whole page.
     * @param {string} action - Bulk action name (mark-read, delete, ...)
     * @param {Object} results - Map of message ID to success boolean
     */
    function applyBulkResultToDom(action, results) {
        Object.entries(results || {}).forEach(([messageId, ok]) => {
            if (!ok) return;
            const card = document.querySelector(
                `.message-card[data-message-id="${CSS.escape(messageId)}"]`
            );
            if (!card) return;

            const wasUnread = card.classList.contains('unread');
            const removesFromThisView =
                action === 'delete' ||
                (action === 'remove-read-later' &&
                 state.currentLabel === state.readLaterLabel);

            if (removesFromThisView) {
                card.remove();
                state.totalEmails -= 1;
                if (wasUnread) state.totalUnread -= 1;
            } else if (action === 'mark-read') {
                if (wasUnread) state.totalUnread -= 1;
                card.classList.remove('unread');
                card.classList.add('read');
                const dot = card.querySelector('.unread-indicator');
                if (dot) dot.remove();
            } else if (action === 'mark-unread') {
                if (!wasUnread) state.totalUnread += 1;
                card.classList.remove('read');
                card.classList.add('unread');
                if (!card.querySelector('.unread-indicator')) {
                    const dot = document.createElement('span');
                    dot.className = 'unread-indicator';
                    const header = card.querySelector('.message-header');
                    if (header) header.prepend(dot);
                }
            }
            // add-read-later has no visual marker in list views
        });
        updateVisibleCount();
        renderEmailsHeader();
    }

    /**
     * Rewrite the "N Emails (M Unread)" heading from state totals. Totals
     * cover the whole label (server-provided), not just loaded cards, so
     * they survive lazy loading; bulk operations adjust them by delta.
     */
    function renderEmailsHeader() {
        const header = document.getElementById('emailsHeader');
        if (!header) return;
        const total = Math.max(0, state.totalEmails);
        const unread = Math.max(0, state.totalUnread);
        let text = `${total} Email${total !== 1 ? 's' : ''}`;
        if (unread > 0) {
            text += ` (${unread} Unread)`;
        }
        header.textContent = text;
    }

    /**
     * Lazily load further pages of the current folder as the user scrolls
     * (the server renders only the first MESSAGES_PER_PAGE cards).
     */
    function initializeInfiniteScroll() {
        const sentinel = document.getElementById('loadMoreSentinel');
        if (!sentinel || typeof IntersectionObserver === 'undefined') return;

        const observer = new IntersectionObserver(async function(entries) {
            if (!entries.some(e => e.isIntersecting) || state.loadingMore) {
                return;
            }
            state.loadingMore = true;
            try {
                const labelPath = (sentinel.dataset.labelPath || '')
                    .split('/').map(encodeURIComponent).join('/');
                const offset = parseInt(sentinel.dataset.nextOffset, 10) || 0;
                const result = await callApi(
                    `/api/hierarchy/${labelPath}/messages?offset=${offset}`,
                    { method: 'GET' }
                );
                appendMessageCards(result.data.html);
                sentinel.dataset.nextOffset = result.data.next_offset;
                if (!result.data.has_more) {
                    observer.disconnect();
                    sentinel.remove();
                }
            } catch (error) {
                console.error('Failed to load more messages:', error);
                observer.disconnect();
                sentinel.textContent = 'Could not load more — refresh to retry.';
            } finally {
                state.loadingMore = false;
            }
        }, { rootMargin: '400px' });

        observer.observe(sentinel);
    }

    /** Append a rendered chunk of cards, preserving view state. */
    function appendMessageCards(html) {
        const messageList = document.getElementById('messageList');
        if (!messageList || !html) return;

        if (state.groupedBySender) ungroupMessages();

        const staging = document.createElement('div');
        staging.innerHTML = html;
        Array.from(staging.querySelectorAll('.message-card')).forEach(card => {
            const checkbox = card.querySelector('.message-checkbox');
            if (checkbox) checkbox.classList.toggle('hidden', !state.selectMode);
            messageList.appendChild(card);
        });

        if (state.groupedBySender) groupMessagesBySender();
        sortMessages();
        refreshSenderFilter();
        applyFilter();
    }

    /** Rebuild the sender-filter dropdown after new cards arrive. */
    function refreshSenderFilter() {
        const container = document.getElementById('senderFilterContainer');
        if (!container) return;
        const dropdown = container.querySelector('.sender-filter-dropdown');
        if (dropdown) dropdown.remove();
        container.style.display = '';
        initializeSenderFilter();
    }

    /**
     * Make the whole message card open the email, not just the subject
     * link. In selection mode a card click toggles the checkbox instead,
     * so bulk-selecting can't accidentally navigate away.
     */
    function initializeCardNavigation() {
        document.addEventListener('click', function(e) {
            const card = e.target.closest('.message-card');
            if (!card) return;

            // Real links and the checkbox keep their native behavior
            if (e.target.closest('a') ||
                e.target.classList.contains('message-checkbox')) {
                return;
            }

            const messageId = card.dataset.messageId;
            if (!messageId) return;

            if (state.selectMode) {
                const checkbox = card.querySelector('.message-checkbox');
                if (checkbox) {
                    checkbox.checked = !checkbox.checked;
                    checkbox.dispatchEvent(new Event('change', { bubbles: true }));
                }
                return;
            }

            if (typeof showLoading === 'function') {
                showLoading('Loading...');
            }
            // Same context save the subject-link path performs, so the
            // message page's Back link points at this folder, not home
            saveNavigationContext(messageId);
            window.location.href = `/message/${encodeURIComponent(messageId)}`;
        });
    }

    /** Clear all selection checkboxes and hide the bulk action bar. */
    function clearSelection() {
        state.selectedMessages.clear();
        document.querySelectorAll('.message-checkbox').forEach(cb => {
            cb.checked = false;
        });
        updateBulkActionBar();
    }

    function initializeSenderGroups() {
        const senderGroupHeaders = document.querySelectorAll('.sender-group-header');
        if (senderGroupHeaders.length > 0) {
            senderGroupHeaders.forEach(header => {
                header.addEventListener('click', function(e) {
                    if (e.target.classList.contains('message-checkbox') ||
                        e.target.classList.contains('sender-group-toggle')) {
                        return;
                    }

                    const content = this.nextElementSibling;
                    const toggle = this.querySelector('.sender-group-toggle');

                    content.classList.toggle('collapsed');
                    toggle.textContent = content.classList.contains('collapsed') ? '+' : '−';
                });

                const toggleBtn = header.querySelector('.sender-group-toggle');
                if (toggleBtn) {
                    toggleBtn.addEventListener('click', function(e) {
                        e.stopPropagation();
                        const content = header.nextElementSibling;
                        content.classList.toggle('collapsed');
                        this.textContent = content.classList.contains('collapsed') ? '+' : '−';
                    });
                }
            });
        }
    }

    // ========================================================================
    // Sorting Functions
    // ========================================================================

    function extractSortValue(element, sortType, isGroup = false) {
        if (isGroup) {
            return element.querySelector('.sender-group-name')?.textContent?.toLowerCase() || '';
        }

        if (sortType === 'sender') {
            return element.querySelector('.message-sender')?.textContent || '';
        } else if (sortType === 'subject') {
            return element.querySelector('.message-subject')?.textContent || '';
        } else {
            return parseInt(element.dataset.timestamp || '0', 10);
        }
    }

    function compareSortValues(a, b, order) {
        const isNumeric = typeof a === 'number' && typeof b === 'number';
        const comparison = isNumeric ? a - b : String(a).localeCompare(String(b));
        return order === 'desc' ? -comparison : comparison;
    }

    function sortElementsByValue(elements, order) {
        elements.sort((a, b) => compareSortValues(a.value, b.value, order));
    }

    function sortMessages() {
        const messageList = document.getElementById('messageList');
        if (!messageList) return;

        const sortType = state.currentSort;
        const sortOrder = state.currentOrder;

        const groups = messageList.querySelectorAll('.sender-group');
        if (groups.length > 0) {
            if (sortType === 'sender') {
                const groupsWithValues = Array.from(groups).map(group => ({
                    element: group,
                    value: extractSortValue(group, sortType, true)
                }));
                sortElementsByValue(groupsWithValues, sortOrder);
                groupsWithValues.forEach(item => messageList.appendChild(item.element));
            } else {
                groups.forEach(group => {
                    const content = group.querySelector('.sender-group-content');
                    const messagesWithValues = Array.from(
                        content.querySelectorAll('.message-card')
                    ).map(msg => ({
                        element: msg,
                        value: extractSortValue(msg, sortType)
                    }));

                    sortElementsByValue(messagesWithValues, sortOrder);
                    messagesWithValues.forEach(item => content.appendChild(item.element));
                });
            }
            return;
        }

        const messagesWithValues = Array.from(messageList.children).map(msg => ({
            element: msg,
            value: extractSortValue(msg, sortType)
        }));

        sortElementsByValue(messagesWithValues, sortOrder);
        messagesWithValues.forEach(item => messageList.appendChild(item.element));
    }

    function initializeSortingAndGrouping() {
        const savedPrefs = loadPrefs();
        state.currentSort = savedPrefs.sort;
        state.currentOrder = savedPrefs.order;
        state.groupedBySender = savedPrefs.groupBy === 'sender';
        state.filteredSenders = savedPrefs.filteredSenders || [];

        const sortBySelect = document.getElementById('sortBy');
        if (sortBySelect) {
            sortBySelect.value = state.currentSort;
            sortBySelect.addEventListener('change', function() {
                state.currentSort = this.value;
                savePrefs();
                sortMessages();
            });
        }

        const toggleOrderBtn = document.getElementById('toggleOrder');
        if (toggleOrderBtn) {
            toggleOrderBtn.textContent = state.currentOrder === 'desc' ? '↓' : '↑';
            toggleOrderBtn.addEventListener('click', function() {
                state.currentOrder = state.currentOrder === 'desc' ? 'asc' : 'desc';
                this.textContent = state.currentOrder === 'desc' ? '↓' : '↑';
                savePrefs();
                sortMessages();
            });
        }

        const groupBySenderBtn = document.getElementById('groupBySender');
        if (groupBySenderBtn) {
            if (state.groupedBySender) {
                groupBySenderBtn.classList.add('active');
                setTimeout(function() {
                    groupMessagesBySender();
                    sortMessages();
                    applyFilter();
                }, 0);
            } else if (sortBySelect) {
                setTimeout(function() {
                    sortMessages();
                    applyFilter();
                }, 0);
            }

            groupBySenderBtn.addEventListener('click', function() {
                state.groupedBySender = !state.groupedBySender;
                this.classList.toggle('active', state.groupedBySender);
                savePrefs();

                if (state.groupedBySender) {
                    groupMessagesBySender();
                } else {
                    ungroupMessages();
                }

                applyFilter();
            });
        } else if (sortBySelect) {
            setTimeout(function() {
                sortMessages();
                applyFilter();
            }, 0);
        }
    }

    // ========================================================================
    // Grouping Functions
    // ========================================================================

    function getSenderInfo(card) {
        const sender = card.dataset.sender || card.querySelector('.message-sender')?.textContent || '';
        const name = card.dataset.senderName || '';
        const email = card.dataset.senderEmail || '';

        if (name || email) {
            return { sender, name, email };
        }

        const match = sender.match(/^(.+?)\s*<([^>]+)>$/);
        if (match) {
            return { sender, name: match[1].trim().replace(/^["']|["']$/g, ''), email: match[2].trim() };
        }
        if (sender.includes('@')) {
            return { sender, name: '', email: sender.trim() };
        }
        return { sender, name: sender.trim(), email: '' };
    }

    /**
     * Canonical grouping/filter key for a sender: the display name alone,
     * so the same sender under multiple addresses forms one group. Falls
     * back to email, then the raw sender string, when there's no name.
     */
    function senderGroupKey(info) {
        return (info.name || info.email || info.sender || '').trim();
    }

    function groupMessagesBySender() {
        const messageList = document.getElementById('messageList');
        if (!messageList) return;

        const messages = Array.from(messageList.children);
        const grouped = {};
        const groupEmails = {};

        messages.forEach(msg => {
            const info = getSenderInfo(msg);
            const key = senderGroupKey(info);
            if (!grouped[key]) {
                grouped[key] = [];
                groupEmails[key] = new Set();
            }
            grouped[key].push(msg);
            if (info.email) groupEmails[key].add(info.email);
        });

        messageList.innerHTML = '';

        Object.keys(grouped).sort((a, b) =>
            a.toLowerCase().localeCompare(b.toLowerCase())
        ).forEach(sender => {
            const group = document.createElement('div');
            group.className = 'sender-group';

            const displayName = sender;
            // Only show an email when the whole group shares one address
            const emails = Array.from(groupEmails[sender]);
            const emailHtml = emails.length === 1
                ? `<span class="sender-group-email">${escapeHtml(emails[0])}</span>`
                : '';

            const header = document.createElement('div');
            header.className = 'sender-group-header';
            header.innerHTML = `
                <div class="sender-group-info">
                    <span class="sender-group-name">${escapeHtml(displayName)}</span>
                    ${emailHtml}
                </div>
                <span class="sender-group-count">${grouped[sender].length} emails</span>
                <button class="sender-group-toggle">−</button>
            `;

            const content = document.createElement('div');
            content.className = 'sender-group-content';
            grouped[sender].forEach(msg => content.appendChild(msg));

            group.appendChild(header);
            group.appendChild(content);
            messageList.appendChild(group);

            header.addEventListener('click', function() {
                content.classList.toggle('collapsed');
                const toggle = header.querySelector('.sender-group-toggle');
                toggle.textContent = content.classList.contains('collapsed') ? '+' : '−';
            });
        });
    }

    function ungroupMessages() {
        const messageList = document.getElementById('messageList');
        if (!messageList) return;

        const groups = Array.from(messageList.querySelectorAll('.sender-group'));
        const messages = [];

        groups.forEach(group => {
            const groupMessages = Array.from(group.querySelectorAll('.message-card'));
            messages.push(...groupMessages);
        });

        messageList.innerHTML = '';
        messages.forEach(msg => messageList.appendChild(msg));
    }

    // ========================================================================
    // Filter Functions
    // ========================================================================

    function buildSenderList() {
        const messageList = document.getElementById('messageList');
        if (!messageList) return [];

        const senderData = {};
        const messageCards = messageList.querySelectorAll('.message-card');

        messageCards.forEach(card => {
            const info = getSenderInfo(card);
            const key = senderGroupKey(info);
            if (key) {
                if (!senderData[key]) {
                    senderData[key] = { count: 0, emails: new Set() };
                }
                senderData[key].count++;
                if (info.email) senderData[key].emails.add(info.email);
            }
        });

        return Object.keys(senderData)
            .map(key => {
                const { count, emails } = senderData[key];
                return {
                    sender: key,
                    displayName: key,
                    email: emails.size === 1 ? Array.from(emails)[0] : '',
                    count: count
                };
            })
            .sort((a, b) => a.displayName.toLowerCase().localeCompare(b.displayName.toLowerCase()));
    }

    function senderMatchesFilter(sender, filterList) {
        if (filterList.length === 0) return true;
        const normalizedSender = sender.normalize('NFC');
        return filterList.some(s => s.normalize('NFC') === normalizedSender);
    }

    function updateFilteredSenders() {
        const checkboxes = document.querySelectorAll('.sender-filter-checkbox');
        const allChecked = Array.from(checkboxes).every(cb => cb.checked);
        const noneChecked = Array.from(checkboxes).every(cb => !cb.checked);

        if (allChecked || noneChecked) {
            state.filteredSenders = [];
        } else {
            state.filteredSenders = Array.from(checkboxes)
                .filter(cb => cb.checked)
                .map(cb => cb.dataset.sender);
        }
    }

    function updateFilterButtonText() {
        const btnText = document.getElementById('filterBtnText');
        if (!btnText) return;

        if (state.filteredSenders.length === 0) {
            btnText.textContent = 'Filter by Sender';
        } else {
            btnText.textContent = `Filtered (${state.filteredSenders.length})`;
        }

        const btn = document.getElementById('senderFilterBtn');
        if (btn) {
            btn.classList.toggle('active', state.filteredSenders.length > 0);
        }
    }

    function applyFilter() {
        const messageList = document.getElementById('messageList');
        if (!messageList) return;

        const groups = messageList.querySelectorAll('.sender-group');

        if (groups.length > 0) {
            groups.forEach(group => {
                const content = group.querySelector('.sender-group-content');
                const messages = content.querySelectorAll('.message-card');
                let visibleCount = 0;

                messages.forEach(card => {
                    const key = senderGroupKey(getSenderInfo(card));
                    const shouldShow = senderMatchesFilter(key, state.filteredSenders);
                    card.classList.toggle('filtered-out', !shouldShow);
                    if (shouldShow) visibleCount++;
                });

                group.classList.toggle('filtered-out', visibleCount === 0);
            });
        } else {
            const messages = messageList.querySelectorAll('.message-card');
            messages.forEach(card => {
                const key = senderGroupKey(getSenderInfo(card));
                const shouldShow = senderMatchesFilter(key, state.filteredSenders);
                card.classList.toggle('filtered-out', !shouldShow);
            });
        }

        updateVisibleCount();
    }

    function updateVisibleCount() {
        const countEl = document.querySelector('.emails-section h2');
        if (!countEl) return;

        const totalMessages = document.querySelectorAll('.message-card').length;
        const visibleMessages = document.querySelectorAll('.message-card:not(.filtered-out)').length;

        if (state.filteredSenders.length > 0 && visibleMessages !== totalMessages) {
            countEl.textContent = `${visibleMessages} of ${totalMessages} Emails (Filtered)`;
        }
    }

    function initializeSenderFilter() {
        const filterContainer = document.getElementById('senderFilterContainer');
        if (!filterContainer) return;

        state.allSenders = buildSenderList();

        if (state.allSenders.length === 0) {
            filterContainer.style.display = 'none';
            return;
        }

        const dropdown = document.createElement('div');
        dropdown.className = 'sender-filter-dropdown';
        dropdown.innerHTML = `
            <button class="sender-filter-btn" id="senderFilterBtn">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"></polygon>
                </svg>
                <span id="filterBtnText">Filter by Sender</span>
            </button>
            <div class="sender-filter-menu hidden" id="senderFilterMenu">
                <div class="sender-filter-actions">
                    <button class="filter-action-btn" id="filterSelectAll">Select All</button>
                    <button class="filter-action-btn" id="filterDeselectAll">Deselect All</button>
                </div>
                <div class="sender-filter-list" id="senderFilterList"></div>
            </div>
        `;

        filterContainer.appendChild(dropdown);

        const listContainer = document.getElementById('senderFilterList');
        state.allSenders.forEach(senderInfo => {
            const item = document.createElement('label');
            item.className = 'sender-filter-item';

            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.className = 'sender-filter-checkbox';
            checkbox.dataset.sender = senderInfo.sender;
            checkbox.checked = true;

            const nameSpan = document.createElement('span');
            nameSpan.className = 'sender-filter-name';
            nameSpan.textContent = senderInfo.displayName;

            const countSpan = document.createElement('span');
            countSpan.className = 'sender-filter-count';
            countSpan.textContent = `(${senderInfo.count})`;

            item.appendChild(checkbox);
            item.appendChild(nameSpan);
            item.appendChild(countSpan);
            listContainer.appendChild(item);
        });

        if (state.filteredSenders.length > 0) {
            const checkboxes = listContainer.querySelectorAll('.sender-filter-checkbox');
            checkboxes.forEach(cb => {
                const sender = cb.dataset.sender;
                cb.checked = senderMatchesFilter(sender, state.filteredSenders);
            });
            applyFilter();
            updateFilterButtonText();
        }

        const btn = document.getElementById('senderFilterBtn');
        const menu = document.getElementById('senderFilterMenu');

        btn.addEventListener('click', function(e) {
            e.stopPropagation();
            menu.classList.toggle('hidden');
        });

        document.addEventListener('click', function(e) {
            if (!dropdown.contains(e.target)) {
                menu.classList.add('hidden');
            }
        });

        listContainer.addEventListener('change', function(e) {
            if (e.target.classList.contains('sender-filter-checkbox')) {
                updateFilteredSenders();
                applyFilter();
                updateFilterButtonText();
                savePrefs();
            }
        });

        document.getElementById('filterSelectAll').addEventListener('click', function() {
            const checkboxes = listContainer.querySelectorAll('.sender-filter-checkbox');
            checkboxes.forEach(cb => cb.checked = true);
            updateFilteredSenders();
            applyFilter();
            updateFilterButtonText();
            savePrefs();
        });

        document.getElementById('filterDeselectAll').addEventListener('click', function() {
            const checkboxes = listContainer.querySelectorAll('.sender-filter-checkbox');
            checkboxes.forEach(cb => cb.checked = false);
            updateFilteredSenders();
            applyFilter();
            updateFilterButtonText();
            savePrefs();
        });
    }

    // ========================================================================
    // Navigation Context Functions
    // ========================================================================

    function getVisibleMessageIds() {
        const messageList = document.getElementById('messageList');
        if (!messageList) return [];

        const visibleCards = messageList.querySelectorAll('.message-card:not(.filtered-out)');
        return Array.from(visibleCards).map(card => card.dataset.messageId);
    }

    function saveNavigationContext(currentMessageId) {
        const messageIds = getVisibleMessageIds();
        const currentIndex = messageIds.indexOf(currentMessageId);

        if (currentIndex === -1) return;

        const headerEl = document.querySelector('.page-header h1');
        const labelName = headerEl ? headerEl.textContent.trim() : 'List';

        const context = {
            messageIds: messageIds,
            currentIndex: currentIndex,
            listUrl: window.location.href,
            labelName: labelName
        };

        sessionStorage.setItem('emailNavContext', JSON.stringify(context));
    }

    function initializeNavigationContext() {
        document.addEventListener('click', function(e) {
            const link = e.target.closest('a.message-subject');
            if (link) {
                const match = link.href.match(/\/message\/([^/]+)$/);
                if (match) {
                    saveNavigationContext(match[1]);
                }
            }
        });
    }

    // ========================================================================
    // Main Initialization
    // ========================================================================

    /**
     * Initialize message management functionality
     * @param {Object} options - Configuration options
     * @param {string} options.readLaterLabel - Read Later label name
     * @param {Array<string>} options.messageIds - Array of message IDs for random selection
     */
    function initialize(options = {}) {
        const {
            readLaterLabel = 'Read Later',
            currentLabel = '',
            messageIds = []
        } = options;
        state.readLaterLabel = readLaterLabel;
        state.currentLabel = currentLabel;

        // Check if we need to refresh due to a deleted message (bfcache workaround)
        if (sessionStorage.getItem('messageDeleted')) {
            sessionStorage.removeItem('messageDeleted');
            window.location.reload();
            return;
        }

        // Header totals cover the whole label (server-provided), not just
        // the cards rendered so far
        const emailsHeader = document.getElementById('emailsHeader');
        if (emailsHeader) {
            state.totalEmails = parseInt(emailsHeader.dataset.total, 10) || 0;
            state.totalUnread = parseInt(emailsHeader.dataset.unread, 10) || 0;
        }

        initializeRandomEmail(messageIds);
        initializeSelectionMode();
        initializeSelectAllButtons();
        initializeCheckboxHandlers();
        initializeCardNavigation();
        initializeInfiniteScroll();
        initializeBulkActions(readLaterLabel);
        initializeSenderGroups();
        initializeSortingAndGrouping();
        initializeSenderFilter();
        initializeNavigationContext();
    }

    // ========================================================================
    // Public API
    // ========================================================================

    return {
        initialize: initialize,
        callApi: callApi,
        getCSRFToken: getCSRFToken
    };

})();

// Global aliases for backwards compatibility with templates
function initializeMessageManagement(options) {
    MessageManager.initialize(options);
}

function callApi(url, options) {
    return MessageManager.callApi(url, options);
}

function getCSRFToken() {
    return MessageManager.getCSRFToken();
}
