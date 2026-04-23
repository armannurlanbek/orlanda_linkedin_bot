import { Message, PostCard } from "@/types/chat";

export async function sendMessage(
  chatId: string,
  userMessage: string,
  history: Message[],
): Promise<{ mode: "chat" | "draft" | "edit"; content: string; posts?: PostCard[]; traceSteps?: string[] }> {
  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
  const apiToken = import.meta.env.VITE_API_TOKEN;

  const normalizedHistory = history.map((msg) => ({
    role: msg.role,
    content: msg.content,
  }));

  const response = await fetch(`${apiBaseUrl}/chat/generate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(apiToken ? { Authorization: `Bearer ${apiToken}` } : {}),
    },
    body: JSON.stringify({
      chatId,
      message: userMessage,
      history: normalizedHistory,
      language: null,
      postType: "general",
      mode: "auto",
    }),
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(`API request failed (${response.status}): ${text}`);
  }

  const data = (await response.json()) as {
    mode: "chat" | "draft" | "edit";
    content: string;
    posts?: PostCard[];
    traceSteps?: string[];
  };
  return data;
}
