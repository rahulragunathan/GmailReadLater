# UI Mockups

This document shows what each page of the Gmail Read Later App looks like.

## Common chrome

Every page shares a navigation bar and a footer. The per-page mockups below
draw only the navigation bar, and omit the controls that depend on
deployment.

- **Navigation bar**: the app name on the left, then Media Archive and Read
  Later. With the auth gate on (`ALLOWED_USER_EMAIL` set, so on Cloud Run and
  not in local development), two more controls follow: **Sign Out** and
  **Sign Out All Devices**.
- **Footer**: a single muted line, `Gmail Read Later v<version>`, reporting
  `__version__` from `config.py`.

---

## Page 1: Home - Browse Options

```text
┌─────────────────────────────────────────────────────────────┐
│  Gmail Read Later                                    Home    │
└─────────────────────────────────────────────────────────────┘

  Gmail Email Manager
  Choose how you want to browse your emails

  ┌────────────────────────┐  ┌────────────────────────┐
  │                        │  │                        │
  │   📁                   │  │   🔖                   │
  │                        │  │                        │
  │ Browse Media Archive   │  │ Browse Read Later      │
  │                        │  │                        │
  │ Navigate through your  │  │ View all emails you've │
  │ organized email        │  │ marked to read later   │
  │ hierarchy by topic     │  │                        │
  │ and source             │  │                        │
  │                        │  │                        │
  └────────────────────────┘  └────────────────────────┘
```

**Features:**

- Two large navigation cards
- Click Media Archive for hierarchical navigation
- Click Read Later for flat email list
- Clean, simple design

---

## Page 2: Hierarchical Navigation - Media Archive

```text
┌─────────────────────────────────────────────────────────────┐
│  Gmail Read Later                                    Home    │
└─────────────────────────────────────────────────────────────┘

  Home › Media Archive › Environment

  Environment                    ┌─────────┬─────────┬──────────┐
                                 │Sort: ▼  │Group    │Select    │
                                 └─────────┴─────────┴──────────┘

  Folders
  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
  │              │  │              │  │              │
  │   📁         │  │   📁         │  │   📁         │
  │              │  │              │  │              │
  │ Inside       │  │ Grist        │  │ Yale Climate │
  │ Climate News │  │              │  │ Connections  │
  │ 15 emails    │  │ 8 emails     │  │ 12 emails    │
  └──────────────┘  └──────────────┘  └──────────────┘

  Emails at this level
  ┌─────────────────────────────────────────────────────────┐
  │ 🔵 Climate Report 2025                 Dec 26, 2024    │
  │ news@environment.org                                    │
  │ New findings on climate change impact...               │
  └─────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────┐
  │ Weekly Environmental Digest             Dec 24, 2024    │
  │ weekly@ecoworld.com                                     │
  │ This week's top environmental stories...               │
  └─────────────────────────────────────────────────────────┘
```

**Features:**

- Breadcrumb navigation (clickable at each level)
- Sub-folders displayed first with email counts
- Emails at current level shown below
- Sort/group/select controls
- Unread indicator (🔵) for unread emails
- Bold subject lines for unread emails
- Click folders to navigate deeper

---

## Page 3: Email List with Controls

```text
┌─────────────────────────────────────────────────────────────┐
│  Gmail Read Later                                    Home    │
└─────────────────────────────────────────────────────────────┘

  ← Back to groups

  Read Later                              ┌──────────────┐
  12 emails                               │ 🎲 Random    │
                                          └──────────────┘

  ┌──────────────────────────────────────────────────────────┐
  │ Sort by: [Date ▼]  ↕   │ Group by Sender │  Select     │
  └──────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────┐
  │ Select All  │  Deselect All  │              3 selected  │
  └─────────────────────────────────────────────────────────┘

  ☐ ┌────────────────────────────────────────────────────────┐
    │ 🔵 The Future of AI in 2025          Dec 26, 2024     │
    │ news@techcrunch.com                                    │
    │ Explore how artificial intelligence is transforming... │
    └────────────────────────────────────────────────────────┘

  ☑ ┌────────────────────────────────────────────────────────┐
    │ New JavaScript Framework Released    Dec 25, 2024     │
    │ weekly@devupdates.com                                  │
    │ A revolutionary new framework promises to change...    │
    └────────────────────────────────────────────────────────┘

  ☑ ┌────────────────────────────────────────────────────────┐
    │ 🔵 Cloud Computing Trends            Dec 24, 2024     │
    │ insights@cloudnews.io                                  │
    │ Industry leaders share their predictions for cloud...  │
    └────────────────────────────────────────────────────────┘

  ☑ ┌────────────────────────────────────────────────────────┐
    │ Security Best Practices              Dec 23, 2024     │
    │ security@techworld.com                                 │
    │ Learn the latest security techniques to protect...     │
    └────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────┐
  │ 3 selected  │ Mark as Read │ Mark as Unread │ Add to    │
  │             │ Read Later │ Remove from Read Later │Delete│
  └─────────────────────────────────────────────────────────┘
                    (Fixed at bottom of screen)
```

**Features:**

- Sorting dropdown with order toggle
- Group by sender button
- Select mode toggle (shows/hides checkboxes)
- Select all / Deselect all buttons
- Selection counter
- Checkboxes appear when select mode enabled
- Fixed bottom action bar (appears when items selected)
- Bulk actions: mark read/unread, add/remove label, delete
- Visual read/unread indicators
- Random button for discovery

---

## Page 4: Grouped by Sender View

```text
┌─────────────────────────────────────────────────────────────┐
│  Gmail Read Later                                    Home    │
└─────────────────────────────────────────────────────────────┘

  ← Back to groups

  Tech Newsletters                        ┌──────────────┐
  25 emails                               │ 🎲 Random    │
                                          └──────────────┘

  ┌──────────────────────────────────────────────────────────┐
  │ Sort by: [Date ▼]  ↕   │ Group by Sender ✓ │  Select   │
  └──────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────┐
  │ news@techcrunch.com              8 emails            −  │
  ├─────────────────────────────────────────────────────────┤
  │ ┌─────────────────────────────────────────────────────┐ │
  │ │ 🔵 The Future of AI         Dec 26, 2024           │ │
  │ │ Explore how artificial intelligence...             │ │
  │ └─────────────────────────────────────────────────────┘ │
  │ ┌─────────────────────────────────────────────────────┐ │
  │ │ Tech Trends 2025            Dec 24, 2024           │ │
  │ │ What to expect in technology this year...          │ │
  │ └─────────────────────────────────────────────────────┘ │
  └─────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────┐
  │ weekly@devupdates.com            5 emails            −  │
  ├─────────────────────────────────────────────────────────┤
  │ ┌─────────────────────────────────────────────────────┐ │
  │ │ New JavaScript Framework    Dec 25, 2024           │ │
  │ │ A revolutionary new framework promises...          │ │
  │ └─────────────────────────────────────────────────────┘ │
  │ ┌─────────────────────────────────────────────────────┐ │
  │ │ 🔵 Weekly Dev Digest        Dec 22, 2024           │ │
  │ │ This week's top development news...                │ │
  │ └─────────────────────────────────────────────────────┘ │
  └─────────────────────────────────────────────────────────┘

  ┌─────────────────────────────────────────────────────────┐
  │ insights@cloudnews.io            3 emails            +  │
  └─────────────────────────────────────────────────────────┘
                         (Collapsed group)
```

**Features:**

- Emails grouped by sender
- Collapsible sender sections (expanded by default)
- Toggle button (− to collapse, + to expand)
- Email count per sender
- All other features still available
- Click anywhere on header to expand/collapse

---

## Page 5: Message View - Full Email

```text
┌─────────────────────────────────────────────────────────────┐
│  Gmail Read Later                                    Home    │
└─────────────────────────────────────────────────────────────┘

  ← Back to list

  The Future of AI in 2025

  From: news@techcrunch.com
  Date: Tuesday, December 26, 2024 at 9:30 AM


  ┌──────────────┐  ┌────────────────────────────┐  ┌──────────┐
  │ 👁️ Mark as   │  │ 🗂️ Remove from Read Later │  │ 🗑️ Delete│
  │   Unread     │  │                            │  │          │
  └──────────────┘  └────────────────────────────┘  └──────────┘
       (Blue)              (Orange)                    (Red)


  ┌─────────────────────────────────────────────────────────┐
  │                                                         │
  │  [Full HTML email content displayed here]              │
  │                                                         │
  │  Including:                                             │
  │  - Formatted text                                       │
  │  - Images                                               │
  │  - Links                                                │
  │  - Tables                                               │
  │  - Original styling from sender                         │
  │                                                         │
  │  Lorem ipsum dolor sit amet, consectetur adipiscing    │
  │  elit. Artificial intelligence continues to evolve...   │
  │                                                         │
  │  [IMAGE: AI Trends Chart]                              │
  │                                                         │
  │  Key takeaways:                                         │
  │  • Machine learning advances                            │
  │  • Natural language processing                          │
  │  • Computer vision improvements                         │
  │                                                         │
  └─────────────────────────────────────────────────────────┘
```

**Features:**

- Dynamic toggle buttons based on current state
- If unread: "Mark as Read" button (auto-marks after 3 seconds)
- If read: "Mark as Unread" button
- If has Read Later label: "Remove from Read Later"
- If no Read Later label: "Add to Read Later"
- Delete button (confirmation required)
- Full HTML rendering with original email styling
- Responsive images
- Auto-mark as read after 3-second delay

---

## Bulk Action Bar (Detail View)

```text
┌─────────────────────────────────────────────────────────────┐
│                    FIXED AT BOTTOM OF SCREEN                 │
│                                                              │
│  5 selected                                                  │
│                                                              │
│  [👁️ Mark as Read] [👁️ Mark as Unread]                      │
│  [🔖 Add to Read Later] [🔖 Remove from Read Later]          │
│  [🗑️ Delete]                                                 │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

**Features:**

- Fixed position at bottom of screen
- Slides up when emails are selected
- Hides when no selection
- Shows count of selected items
- Icon + text buttons for all bulk actions
- Confirmation dialog for delete
- Success/failure summary after operation
- Refreshes page after successful operation

---

## Color Scheme

**Primary Colors:**

- **Blue (#4285f4)**: Primary actions, links, branding, unread indicator
- **Green (#34a853)**: Mark as Read, success states
- **Orange (#f9ab00)**: Remove from Read Later
- **Red (#ea4335)**: Delete, danger states
- **Gray (#5f6368)**: Secondary text, read emails

**UI Elements:**

- White cards with subtle shadows
- Light gray background (#f5f5f5)
- Smooth hover transitions
- Clean, modern design inspired by Google Material Design
- Read emails: lighter gray text, normal weight
- Unread emails: bold subject, blue indicator dot

---

## Responsive Design

The app is fully responsive:

**Desktop (1200px+):**

- Multi-column folder/email grids
- Side-by-side controls
- Full navigation visible

**Tablet (768px - 1199px):**

- 2-column grids
- Stacked controls
- Full functionality preserved

**Mobile (< 768px):**

- Single column layout
- Stacked controls
- Full-width buttons
- Touch-optimized bulk action bar

---

## User Flow

### Media Archive Flow

1. **Home** → Click "Browse Media Archive"
2. **Hierarchy root** → See top-level folders
3. **Navigate folders** → Click to go deeper
4. **View emails** → At any level
5. **Multi-select** → Enable select mode
6. **Bulk actions** → Perform operations
7. **Read email** → Click to view
8. **Breadcrumbs** → Navigate back to any level

### Read Later Flow

1. **Home** → Click "Browse Read Later"
2. **Email list** → See all Read Later emails
3. **Sort/Group** → Organize as needed
4. **Multi-select** → Select multiple
5. **Bulk actions** → Manage emails
6. **Read email** → Auto-marks as read after 3s

---

## Interactive Elements

**Hover Effects:**

- Cards lift/slide on hover
- Buttons darken on hover
- Links change opacity
- Controls highlight on hover

**Click Feedback:**

- Confirmation dialogs for destructive actions
- Success/failure alerts with summaries
- Loading states on buttons
- Smooth transitions

**Navigation:**

- Browser back button works
- Breadcrumb navigation
- Persistent navigation bar
- Deep linking to specific labels

**State Management:**

- Read/unread visual indicators
- Selection state preserved
- Sort/group preferences kept in sessionStorage, per label
- Toggle button states

---

## Accessibility Features

- Semantic HTML structure
- Keyboard navigation support
- Clear visual indicators
- Confirmation for destructive actions
- Status feedback for operations
- Responsive touch targets (mobile)
- High contrast text
- Clear focus states

---

## Performance Features

- TTL caching of labels, message summaries, and message bodies
- Batched Gmail reads: many messages per HTTP round-trip
- Lazy loading of the message list on scroll
- Bulk label changes in one `batchModify` call
- Client-side sorting, grouping, and filtering, with no round-trip
- In-place DOM updates after bulk actions, instead of a page reload
