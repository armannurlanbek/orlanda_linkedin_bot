
# LinkedIn Post AI Chat — Frontend

A professional, LinkedIn-inspired chat interface for drafting LinkedIn posts with an AI assistant. Frontend-only (you'll wire it to your LangChain backend).

## Layout
- **Fixed left sidebar** — chat list, "New chat" button at top, each item has rename + delete (hover/menu).
- **Main column** — chat header (current chat title), scrollable messages area in the middle, **fixed composer pinned at the bottom** (ChatGPT-style, doesn't move when scrolling).
- Sidebar and composer stay put; only the message thread scrolls.

## Chat experience
- User messages: right-aligned, light bubble.
- AI replies: left-aligned, render markdown.
- **Generated LinkedIn posts** appear as **dedicated post cards** within the AI reply: white card, subtle border, character count, "Copy" button. Easy to grab and paste into LinkedIn.
- Auto-scroll to latest message; "thinking" indicator while waiting on response.
- Composer: multiline textarea, Enter to send / Shift+Enter for newline, Send button.

## Chat management
- Create new chat (resets thread).
- Rename chat inline (double-click or menu).
- Delete chat with confirmation.
- Active chat highlighted in sidebar.
- Chats + messages held in local React state with a clean data shape ready to swap for your DB-backed API.

## Visual style — Light, LinkedIn-inspired
- White background, light grey surfaces (`#F3F2EF` feel), LinkedIn blue accent (`#0A66C2`) for primary actions and active states.
- Inter / system sans-serif, clear hierarchy, generous spacing, subtle borders — professional and uncluttered.
- All colors via design tokens in `index.css` + `tailwind.config.ts` so it's themeable.

## Backend integration hooks
- A single `sendMessage(chatId, message)` function stubbed with a mock response, clearly marked for you to replace with your LangChain endpoint call.
- Message + chat types exported so your backend payloads slot in cleanly.

## Out of scope (per your direction)
- No auth, no database, no edge functions — purely the frontend you'll plug into your Cursor/LangChain project.
