/**
 * Message Management JavaScript Module
 *
 * This module provides shared functionality for email list views including:
 * - Multi-select mode with checkboxes
 * - Bulk operations (mark read/unread, add/remove labels, delete)
 * - Random email selection
 * - Selection state management
 * - Bulk action bar UI
 * - Client-side sorting and grouping
 * - Session-based preference persistence
 *
 * Usage:
 *   Call initializeMessageManagement(options) with configuration options:
 *   - readLaterLabel: The name of the Read Later label (for bulk operations)
 *   - messageIds: Array of message IDs (for random selection)
 */

// Consolidated global state
const AppState = {
    // Selection state
    selectMode: false,
    selectedMessages: new Set(),

    // Sorting/grouping/filtering state
    currentSort: 'date',
    currentOrder: 'desc',
    groupedBySender: false,
    filteredSenders: [],  // Empty array means show all
    allSenders: []        // List of all unique senders in current view
};

/**
 * Get folder-specific storage key based on current URL path
 * @returns {string} Storage key for current folder
 */
function getPrefsKey() {
    const path = window.location.pathname;
    return 'emailListPrefs_' + encodeURIComponent(path);
}

/**
 * Initialize message management functionality
 * @param {Object} options - Configuration options
 * @param {string} options.readLaterLabel - Read Later label name
 * @param {Array<string>} options.messageIds - Array of message IDs for random selection
 */
function initializeMessageManagement(options = {}) {
    const { readLaterLabel = 'Read Later', messageIds = [] } = options;

    // Check if we need to refresh due to a deleted message (bfcache workaround)
    if (sessionStorage.getItem('messageDeleted')) {
        sessionStorage.removeItem('messageDeleted');
        window.location.reload();
        return;
    }

    // Initialize random email button
    initializeRandomEmail(messageIds);

    // Initialize selection mode toggle
    initializeSelectionMode();

    // Initialize select all/deselect all
    initializeSelectAllButtons();

    // Initialize checkbox change handlers
    initializeCheckboxHandlers();

    // Initialize bulk action buttons
    initializeBulkActions(readLaterLabel);

    // Initialize sender group toggles if they exist
    initializeSenderGroups();

    // Initialize sorting and grouping controls
    initializeSortingAndGrouping();

    // Initialize sender filter
    initializeSenderFilter();

    // Initialize navigation context capture for next/prev in message view
    initializeNavigationContext();
}

/**
 * Initialize random email button functionality
 * @param {Array<string>} messageIds - Array of message IDs
 */
function initializeRandomEmail(messageIds) {
    const randomEmailBtn = document.getElementById('randomEmail');
    if (randomEmailBtn) {
        randomEmailBtn.addEventListener('click', function() {
            // Only select from visible (non-filtered) cards
            const messageCards = document.querySelectorAll('.message-card:not(.filtered-out)');
            if (messageCards.length > 0) {
                showLoading('Opening random email...');
                const randomIndex = Math.floor(Math.random() * messageCards.length);
                const randomMessageId = messageCards[randomIndex].dataset.messageId;
                window.location.href = `/message/${randomMessageId}`;
            } else if (messageIds.length > 0) {
                // Fallback to provided message IDs
                showLoading('Opening random email...');
                const randomIndex = Math.floor(Math.random() * messageIds.length);
                const randomMessageId = messageIds[randomIndex];
                window.location.href = `/message/${randomMessageId}`;
            }
        });
    }
}

/**
 * Initialize selection mode toggle functionality
 */
function initializeSelectionMode() {
    const toggleSelectBtn = document.getElementById('toggleSelect');
    if (toggleSelectBtn) {
        toggleSelectBtn.addEventListener('click', function() {
            AppState.selectMode = !AppState.selectMode;
            this.classList.toggle('active', AppState.selectMode);

            const checkboxes = document.querySelectorAll('.message-checkbox');
            const selectionControls = document.getElementById('selectionControls');

            checkboxes.forEach(cb => cb.classList.toggle('hidden', !AppState.selectMode));
            if (selectionControls) {
                selectionControls.classList.toggle('hidden', !AppState.selectMode);
            }

            if (!AppState.selectMode) {
                AppState.selectedMessages.clear();
                checkboxes.forEach(cb => cb.checked = false);
                updateBulkActionBar();
            }
        });
    }
}

/**
 * Initialize select all and deselect all button functionality
 */
function initializeSelectAllButtons() {
    const selectAllBtn = document.getElementById('selectAll');
    if (selectAllBtn) {
        selectAllBtn.addEventListener('click', function() {
            const checkboxes = document.querySelectorAll('.message-checkbox');
            checkboxes.forEach(cb => {
                cb.checked = true;
                AppState.selectedMessages.add(cb.dataset.messageId);
            });
            updateBulkActionBar();
        });
    }

    const deselectAllBtn = document.getElementById('deselectAll');
    if (deselectAllBtn) {
        deselectAllBtn.addEventListener('click', function() {
            const checkboxes = document.querySelectorAll('.message-checkbox');
            checkboxes.forEach(cb => {
                cb.checked = false;
            });
            AppState.selectedMessages.clear();
            updateBulkActionBar();
        });
    }
}

/**
 * Initialize checkbox change event handlers
 */
function initializeCheckboxHandlers() {
    document.addEventListener('change', function(e) {
        if (e.target.classList.contains('message-checkbox')) {
            const messageId = e.target.dataset.messageId;
            if (e.target.checked) {
                AppState.selectedMessages.add(messageId);
            } else {
                AppState.selectedMessages.delete(messageId);
            }
            updateBulkActionBar();
        }
    });
}

/**
 * Update bulk action bar visibility and selection count
 */
function updateBulkActionBar() {
    const bulkActions = document.getElementById('bulkActions');
    const count = AppState.selectedMessages.size;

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

/**
 * Initialize bulk action button handlers
 * @param {string} readLaterLabel - The Read Later label name
 */
function initializeBulkActions(readLaterLabel) {
    document.querySelectorAll('.bulk-btn').forEach(btn => {
        btn.addEventListener('click', async function() {
            const action = this.dataset.action;
            const messageIds = Array.from(AppState.selectedMessages);

            if (messageIds.length === 0) return;

            // Confirm delete action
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

                const response = await fetch(endpoint, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify(body)
                });

                const result = await response.json();

                if (result.success && result.data && result.data.summary) {
                    const summary = result.data.summary;
                    // Only show alert if there were failures
                    if (summary.failed > 0) {
                        hideLoading();
                        alert(`${summary.succeeded} succeeded, ${summary.failed} failed`);
                    }

                    // Reload page to show updated state
                    if (summary.succeeded > 0) {
                        showLoading('Refreshing...');
                        window.location.reload();
                    } else {
                        hideLoading();
                    }
                } else if (!result.success) {
                    hideLoading();
                    alert('Error: ' + (result.error || 'Unknown error'));
                } else {
                    hideLoading();
                }
            } catch (error) {
                hideLoading();
                alert('Error: ' + error.message);
            }
        });
    });
}

/**
 * Initialize sender group toggle functionality
 */
function initializeSenderGroups() {
    const senderGroupHeaders = document.querySelectorAll('.sender-group-header');
    if (senderGroupHeaders.length > 0) {
        senderGroupHeaders.forEach(header => {
            header.addEventListener('click', function(e) {
                // Don't toggle if clicking on a checkbox or button
                if (e.target.classList.contains('message-checkbox') ||
                    e.target.classList.contains('sender-group-toggle')) {
                    return;
                }

                const content = this.nextElementSibling;
                const toggle = this.querySelector('.sender-group-toggle');

                content.classList.toggle('collapsed');
                toggle.textContent = content.classList.contains('collapsed') ? '+' : '−';
            });

            // Also handle clicking directly on the toggle button
            const toggleBtn = header.querySelector('.sender-group-toggle');
            if (toggleBtn) {
                toggleBtn.addEventListener('click', function(e) {
                    e.stopPropagation(); // Prevent header click from also firing
                    const content = header.nextElementSibling;
                    content.classList.toggle('collapsed');
                    this.textContent = content.classList.contains('collapsed') ? '+' : '−';
                });
            }
        });
    }
}

// ============================================================================
// Sorting and Grouping Functions
// ============================================================================

/**
 * Load sort/group/filter preferences from session storage (folder-specific)
 * @returns {Object} Preferences object with sort, order, groupBy, and filteredSenders properties
 */
function loadPrefs() {
    try {
        const saved = sessionStorage.getItem(getPrefsKey());
        if (saved) return JSON.parse(saved);
    } catch (e) {}
    return { sort: 'date', order: 'desc', groupBy: 'none', filteredSenders: [] };
}

/**
 * Save sort/group/filter preferences to session storage (folder-specific)
 */
function savePrefs() {
    try {
        sessionStorage.setItem(getPrefsKey(), JSON.stringify({
            sort: AppState.currentSort,
            order: AppState.currentOrder,
            groupBy: AppState.groupedBySender ? 'sender' : 'none',
            filteredSenders: AppState.filteredSenders
        }));
    } catch (e) {}
}

/**
 * Initialize sorting and grouping controls
 */
function initializeSortingAndGrouping() {
    // Load saved preferences
    const savedPrefs = loadPrefs();
    AppState.currentSort = savedPrefs.sort;
    AppState.currentOrder = savedPrefs.order;
    AppState.groupedBySender = savedPrefs.groupBy === 'sender';
    AppState.filteredSenders = savedPrefs.filteredSenders || [];

    // Initialize sort dropdown
    const sortBySelect = document.getElementById('sortBy');
    if (sortBySelect) {
        sortBySelect.value = AppState.currentSort;
        sortBySelect.addEventListener('change', function() {
            AppState.currentSort = this.value;
            savePrefs();
            sortMessages();
        });
    }

    // Initialize order toggle button
    const toggleOrderBtn = document.getElementById('toggleOrder');
    if (toggleOrderBtn) {
        toggleOrderBtn.textContent = AppState.currentOrder === 'desc' ? '↓' : '↑';
        toggleOrderBtn.addEventListener('click', function() {
            AppState.currentOrder = AppState.currentOrder === 'desc' ? 'asc' : 'desc';
            this.textContent = AppState.currentOrder === 'desc' ? '↓' : '↑';
            savePrefs();
            sortMessages();
        });
    }

    // Initialize group by sender button
    const groupBySenderBtn = document.getElementById('groupBySender');
    if (groupBySenderBtn) {
        if (AppState.groupedBySender) {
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
            AppState.groupedBySender = !AppState.groupedBySender;
            this.classList.toggle('active', AppState.groupedBySender);
            savePrefs();

            if (AppState.groupedBySender) {
                groupMessagesBySender();
            } else {
                ungroupMessages();
            }

            // Reapply filter after grouping/ungrouping
            applyFilter();
        });
    } else if (sortBySelect) {
        // No group button but has sort controls - apply initial sort
        setTimeout(function() {
            sortMessages();
            applyFilter();
        }, 0);
    }
}

/**
 * Sort messages in the message list
 * Handles both grouped and ungrouped modes
 */
function sortMessages() {
    const messageList = document.getElementById('messageList');
    if (!messageList) return;

    // Check if currently grouped
    const groups = messageList.querySelectorAll('.sender-group');
    if (groups.length > 0) {
        // Grouped mode - different sorting behavior
        if (AppState.currentSort === 'sender') {
            // Sort groups by sender name
            const groupsArray = Array.from(groups);
            groupsArray.sort((a, b) => {
                const aName = a.querySelector('.sender-group-name').textContent.toLowerCase();
                const bName = b.querySelector('.sender-group-name').textContent.toLowerCase();
                const comparison = aName.localeCompare(bName);
                return AppState.currentOrder === 'desc' ? -comparison : comparison;
            });
            groupsArray.forEach(group => messageList.appendChild(group));
        } else {
            // Sort within each group by date or subject
            groups.forEach(group => {
                const content = group.querySelector('.sender-group-content');
                const messages = Array.from(content.querySelectorAll('.message-card'));

                messages.sort((a, b) => {
                    let aVal, bVal;
                    let isNumeric = false;

                    if (AppState.currentSort === 'subject') {
                        aVal = a.querySelector('.message-subject').textContent;
                        bVal = b.querySelector('.message-subject').textContent;
                    } else { // date
                        aVal = parseInt(a.dataset.timestamp || '0', 10);
                        bVal = parseInt(b.dataset.timestamp || '0', 10);
                        isNumeric = true;
                    }

                    let comparison;
                    if (isNumeric) {
                        comparison = aVal - bVal;
                    } else {
                        comparison = aVal.localeCompare(bVal);
                    }
                    return AppState.currentOrder === 'desc' ? -comparison : comparison;
                });

                messages.forEach(msg => content.appendChild(msg));
            });
        }
        return;
    }

    // Not grouped - standard sorting
    const messages = Array.from(messageList.children);

    messages.sort((a, b) => {
        let aVal, bVal;
        let isNumeric = false;

        if (AppState.currentSort === 'sender') {
            aVal = a.querySelector('.message-sender').textContent;
            bVal = b.querySelector('.message-sender').textContent;
        } else if (AppState.currentSort === 'subject') {
            aVal = a.querySelector('.message-subject').textContent;
            bVal = b.querySelector('.message-subject').textContent;
        } else { // date - use timestamp for correct sorting
            aVal = parseInt(a.dataset.timestamp || '0', 10);
            bVal = parseInt(b.dataset.timestamp || '0', 10);
            isNumeric = true;
        }

        let comparison;
        if (isNumeric) {
            comparison = aVal - bVal;
        } else {
            comparison = aVal.localeCompare(bVal);
        }
        return AppState.currentOrder === 'desc' ? -comparison : comparison;
    });

    messages.forEach(msg => messageList.appendChild(msg));
}

/**
 * Get sender info from a message card element using data attributes.
 * Falls back to parsing if data attributes are not available.
 * @param {HTMLElement} card - Message card element
 * @returns {Object} Object with sender, name, and email properties
 */
function getSenderInfo(card) {
    const sender = card.dataset.sender || card.querySelector('.message-sender')?.textContent || '';
    const name = card.dataset.senderName || '';
    const email = card.dataset.senderEmail || '';

    // If we have data attributes, use them directly
    if (name || email) {
        return { sender, name, email };
    }

    // Fallback: parse the sender string (for backwards compatibility)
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
 * Group messages by sender in the message list
 */
function groupMessagesBySender() {
    const messageList = document.getElementById('messageList');
    if (!messageList) return;

    const messages = Array.from(messageList.children);
    const grouped = {};
    const senderInfoMap = {};  // Store sender info for display

    messages.forEach(msg => {
        const info = getSenderInfo(msg);
        const sender = info.sender;
        if (!grouped[sender]) {
            grouped[sender] = [];
            senderInfoMap[sender] = info;
        }
        grouped[sender].push(msg);
    });

    messageList.innerHTML = '';

    Object.keys(grouped).sort().forEach(sender => {
        const group = document.createElement('div');
        group.className = 'sender-group';

        const info = senderInfoMap[sender];
        const displayName = info.name || sender;
        const emailHtml = info.email ? `<span class="sender-group-email">${info.email}</span>` : '';

        const header = document.createElement('div');
        header.className = 'sender-group-header';
        header.innerHTML = `
            <div class="sender-group-info">
                <span class="sender-group-name">${displayName}</span>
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

        // Toggle functionality
        header.addEventListener('click', function() {
            content.classList.toggle('collapsed');
            const toggle = header.querySelector('.sender-group-toggle');
            toggle.textContent = content.classList.contains('collapsed') ? '+' : '−';
        });
    });
}

/**
 * Ungroup messages back to a flat list
 */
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

// ============================================================================
// Sender Filter Functions
// ============================================================================

/**
 * Build list of unique senders from current message list
 * @returns {Array} Array of {sender, displayName, email, count} objects
 */
function buildSenderList() {
    const messageList = document.getElementById('messageList');
    if (!messageList) return [];

    const senderData = {};  // sender string -> {info, count}
    const messageCards = messageList.querySelectorAll('.message-card');

    messageCards.forEach(card => {
        const info = getSenderInfo(card);
        const sender = info.sender;
        if (sender) {
            if (!senderData[sender]) {
                senderData[sender] = { info, count: 0 };
            }
            senderData[sender].count++;
        }
    });

    return Object.keys(senderData)
        .map(sender => {
            const { info, count } = senderData[sender];
            return {
                sender: sender,
                displayName: info.name || sender,
                email: info.email,
                count: count
            };
        })
        .sort((a, b) => a.displayName.toLowerCase().localeCompare(b.displayName.toLowerCase()));
}

/**
 * Initialize sender filter dropdown and functionality
 */
function initializeSenderFilter() {
    const filterContainer = document.getElementById('senderFilterContainer');
    if (!filterContainer) return;

    // Build sender list from DOM
    AppState.allSenders = buildSenderList();

    if (AppState.allSenders.length === 0) {
        filterContainer.style.display = 'none';
        return;
    }

    // Create the dropdown UI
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

    // Populate sender list using DOM methods to avoid HTML encoding issues
    // with special characters like &, @, quotes, etc.
    const listContainer = document.getElementById('senderFilterList');
    AppState.allSenders.forEach(senderInfo => {
        const item = document.createElement('label');
        item.className = 'sender-filter-item';

        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.className = 'sender-filter-checkbox';
        checkbox.dataset.sender = senderInfo.sender; // Direct assignment avoids encoding issues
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

    // Restore saved filter state
    if (AppState.filteredSenders.length > 0) {
        const checkboxes = listContainer.querySelectorAll('.sender-filter-checkbox');
        checkboxes.forEach(cb => {
            const sender = cb.dataset.sender;
            // If filteredSenders is set, only those senders are shown (checked)
            // Use normalized comparison to handle Unicode differences
            cb.checked = senderMatchesFilter(sender, AppState.filteredSenders);
        });
        applyFilter();
        updateFilterButtonText();
    }

    // Toggle dropdown
    const btn = document.getElementById('senderFilterBtn');
    const menu = document.getElementById('senderFilterMenu');

    btn.addEventListener('click', function(e) {
        e.stopPropagation();
        menu.classList.toggle('hidden');
    });

    // Close dropdown when clicking outside
    document.addEventListener('click', function(e) {
        if (!dropdown.contains(e.target)) {
            menu.classList.add('hidden');
        }
    });

    // Handle checkbox changes
    listContainer.addEventListener('change', function(e) {
        if (e.target.classList.contains('sender-filter-checkbox')) {
            updateFilteredSenders();
            applyFilter();
            updateFilterButtonText();
            savePrefs();
        }
    });

    // Select All button
    document.getElementById('filterSelectAll').addEventListener('click', function() {
        const checkboxes = listContainer.querySelectorAll('.sender-filter-checkbox');
        checkboxes.forEach(cb => cb.checked = true);
        updateFilteredSenders();
        applyFilter();
        updateFilterButtonText();
        savePrefs();
    });

    // Deselect All button
    document.getElementById('filterDeselectAll').addEventListener('click', function() {
        const checkboxes = listContainer.querySelectorAll('.sender-filter-checkbox');
        checkboxes.forEach(cb => cb.checked = false);
        updateFilteredSenders();
        applyFilter();
        updateFilterButtonText();
        savePrefs();
    });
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

/**
 * Check if a sender matches any in the filtered list (handles Unicode normalization)
 * @param {string} sender - Sender to check
 * @param {Array<string>} filterList - List of filtered senders
 * @returns {boolean} True if sender is in the filter list
 */
function senderMatchesFilter(sender, filterList) {
    if (filterList.length === 0) return true;
    const normalizedSender = sender.normalize('NFC');
    return filterList.some(s => s.normalize('NFC') === normalizedSender);
}

/**
 * Update filteredSenders array based on checked checkboxes
 */
function updateFilteredSenders() {
    const checkboxes = document.querySelectorAll('.sender-filter-checkbox');
    const allChecked = Array.from(checkboxes).every(cb => cb.checked);
    const noneChecked = Array.from(checkboxes).every(cb => !cb.checked);

    if (allChecked || noneChecked) {
        // All or none selected means no filter (show all)
        AppState.filteredSenders = [];
    } else {
        // Only store checked senders
        AppState.filteredSenders = Array.from(checkboxes)
            .filter(cb => cb.checked)
            .map(cb => cb.dataset.sender);
    }
}

/**
 * Update filter button text to show active filter count
 */
function updateFilterButtonText() {
    const btnText = document.getElementById('filterBtnText');
    if (!btnText) return;

    if (AppState.filteredSenders.length === 0) {
        btnText.textContent = 'Filter by Sender';
    } else {
        btnText.textContent = `Filtered (${AppState.filteredSenders.length})`;
    }

    // Update button style to indicate active filter
    const btn = document.getElementById('senderFilterBtn');
    if (btn) {
        btn.classList.toggle('active', AppState.filteredSenders.length > 0);
    }
}

/**
 * Apply sender filter to message list
 */
function applyFilter() {
    const messageList = document.getElementById('messageList');
    if (!messageList) return;

    // Handle both grouped and ungrouped modes
    const groups = messageList.querySelectorAll('.sender-group');

    if (groups.length > 0) {
        // Grouped mode - filter within groups and hide empty groups
        groups.forEach(group => {
            const content = group.querySelector('.sender-group-content');
            const messages = content.querySelectorAll('.message-card');
            let visibleCount = 0;

            messages.forEach(card => {
                const sender = card.querySelector('.message-sender').textContent;
                const shouldShow = senderMatchesFilter(sender, AppState.filteredSenders);
                card.classList.toggle('filtered-out', !shouldShow);
                if (shouldShow) visibleCount++;
            });

            // Hide entire group if no visible messages
            group.classList.toggle('filtered-out', visibleCount === 0);
        });
    } else {
        // Ungrouped mode - filter individual messages
        const messages = messageList.querySelectorAll('.message-card');
        messages.forEach(card => {
            const sender = card.querySelector('.message-sender').textContent;
            const shouldShow = senderMatchesFilter(sender, AppState.filteredSenders);
            card.classList.toggle('filtered-out', !shouldShow);
        });
    }

    // Update visible count in header if exists
    updateVisibleCount();
}

/**
 * Update the visible email count display
 */
function updateVisibleCount() {
    const countEl = document.querySelector('.emails-section h2');
    if (!countEl) return;

    const totalMessages = document.querySelectorAll('.message-card').length;
    const visibleMessages = document.querySelectorAll('.message-card:not(.filtered-out)').length;

    if (AppState.filteredSenders.length > 0 && visibleMessages !== totalMessages) {
        countEl.textContent = `${visibleMessages} of ${totalMessages} Emails (Filtered)`;
    }
}

// ============================================================================
// Navigation Context Functions
// ============================================================================

/**
 * Get ordered list of visible message IDs (respects current sort/filter)
 * @returns {Array<string>} Array of message IDs in display order
 */
function getVisibleMessageIds() {
    const messageList = document.getElementById('messageList');
    if (!messageList) return [];

    // Get all visible message cards in DOM order (which reflects current sort)
    const visibleCards = messageList.querySelectorAll('.message-card:not(.filtered-out)');
    return Array.from(visibleCards).map(card => card.dataset.messageId);
}

/**
 * Save navigation context to sessionStorage
 * @param {string} currentMessageId - The message being navigated to
 */
function saveNavigationContext(currentMessageId) {
    const messageIds = getVisibleMessageIds();
    const currentIndex = messageIds.indexOf(currentMessageId);

    if (currentIndex === -1) return;

    // Get the folder/label name from the page header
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

/**
 * Initialize navigation context capture on message link clicks
 */
function initializeNavigationContext() {
    document.addEventListener('click', function(e) {
        const link = e.target.closest('a.message-subject');
        if (link) {
            // Extract message ID from the href (format: /message/{id})
            const match = link.href.match(/\/message\/([^/]+)$/);
            if (match) {
                saveNavigationContext(match[1]);
            }
        }
    });
}
