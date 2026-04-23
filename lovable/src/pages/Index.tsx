import { useEffect, useMemo, useState } from "react";
import { ChatSidebar } from "@/components/chat/ChatSidebar";
import { ChatThread } from "@/components/chat/ChatThread";
import { Composer } from "@/components/chat/Composer";
import { Chat, Message } from "@/types/chat";
import { sendMessage } from "@/lib/chatApi";
import { toast } from "sonner";

const newChat = (): Chat => ({
  id: crypto.randomUUID(),
  title: "New chat",
  messages: [],
  createdAt: Date.now(),
});

const CHATS_STORAGE_KEY = "roman_rag_chats_v1";
const ACTIVE_CHAT_STORAGE_KEY = "roman_rag_active_chat_v1";

const loadStoredChats = (): Chat[] => {
  try {
    const raw = localStorage.getItem(CHATS_STORAGE_KEY);
    if (!raw) return [newChat()];
    const parsed = JSON.parse(raw) as Chat[];
    if (!Array.isArray(parsed) || parsed.length === 0) return [newChat()];
    return parsed;
  } catch {
    return [newChat()];
  }
};

const Index = () => {
  const [chats, setChats] = useState<Chat[]>(loadStoredChats);
  const [activeId, setActiveId] = useState<string | null>(() => {
    const storedActive = localStorage.getItem(ACTIVE_CHAT_STORAGE_KEY);
    return storedActive || null;
  });
  const [isThinking, setIsThinking] = useState(false);

  const activeChat = useMemo(
    () => chats.find((c) => c.id === activeId) ?? null,
    [chats, activeId],
  );

  useEffect(() => {
    localStorage.setItem(CHATS_STORAGE_KEY, JSON.stringify(chats));
  }, [chats]);

  useEffect(() => {
    if (activeId && chats.some((c) => c.id === activeId)) {
      localStorage.setItem(ACTIVE_CHAT_STORAGE_KEY, activeId);
      return;
    }
    const fallback = chats[0]?.id ?? null;
    setActiveId(fallback);
    if (fallback) {
      localStorage.setItem(ACTIVE_CHAT_STORAGE_KEY, fallback);
    } else {
      localStorage.removeItem(ACTIVE_CHAT_STORAGE_KEY);
    }
  }, [activeId, chats]);

  const handleNew = () => {
    const c = newChat();
    setChats((prev) => [c, ...prev]);
    setActiveId(c.id);
  };

  const handleSelect = (id: string) => setActiveId(id);

  const handleRename = (id: string, title: string) => {
    setChats((prev) => prev.map((c) => (c.id === id ? { ...c, title } : c)));
  };

  const handleDelete = (id: string) => {
    setChats((prev) => {
      const next = prev.filter((c) => c.id !== id);
      if (activeId === id) {
        setActiveId(next[0]?.id ?? null);
      }
      return next;
    });
  };

  const handleSend = async (text: string) => {
    if (!activeChat) return;
    const chatId = activeChat.id;

    const userMsg: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      createdAt: Date.now(),
    };

    const isFirstMessage = activeChat.messages.length === 0;
    setChats((prev) =>
      prev.map((c) =>
        c.id === chatId
          ? {
              ...c,
              messages: [...c.messages, userMsg],
              title: isFirstMessage ? text.slice(0, 40) : c.title,
            }
          : c,
      ),
    );

    setIsThinking(true);
    try {
      const history = activeChat.messages;
      const reply = await sendMessage(chatId, text, history);
      const assistantMsg: Message = {
        id: crypto.randomUUID(),
        role: "assistant",
        mode: reply.mode,
        content: reply.content,
        posts: reply.posts,
        traceSteps: reply.traceSteps,
        createdAt: Date.now(),
      };
      setChats((prev) =>
        prev.map((c) =>
          c.id === chatId ? { ...c, messages: [...c.messages, assistantMsg] } : c,
        ),
      );
    } catch (err) {
      toast.error("Failed to get a response. Try again.");
    } finally {
      setIsThinking(false);
    }
  };

  return (
    <div className="flex h-screen w-full overflow-hidden bg-background">
      <ChatSidebar
        chats={chats}
        activeId={activeId}
        onSelect={handleSelect}
        onNew={handleNew}
        onRename={handleRename}
        onDelete={handleDelete}
      />

      <main className="flex flex-1 flex-col min-w-0">
        <header className="flex h-14 items-center border-b border-border bg-background px-6 shrink-0">
          <h1 className="text-sm font-semibold text-foreground truncate">
            {activeChat?.title ?? "LinkedIn Post Studio"}
          </h1>
        </header>

        <ChatThread chat={activeChat} isThinking={isThinking} />

        {activeChat && <Composer onSend={handleSend} disabled={isThinking} />}
      </main>
    </div>
  );
};

export default Index;
