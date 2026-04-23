import { useEffect, useRef } from "react";
import { Chat } from "@/types/chat";
import { MessageBubble } from "./MessageBubble";
import { Sparkles } from "lucide-react";

interface Props {
  chat: Chat | null;
  isThinking: boolean;
}

export function ChatThread({ chat, isThinking }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chat?.messages.length, isThinking]);

  if (!chat) {
    return (
      <div className="flex flex-1 items-center justify-center px-6">
        <div className="text-center max-w-md">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-accent">
            <Sparkles className="h-6 w-6 text-primary" />
          </div>
          <h2 className="text-lg font-semibold text-foreground">Start a new chat</h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Create a chat from the sidebar to start drafting LinkedIn posts.
          </p>
        </div>
      </div>
    );
  }

  if (chat.messages.length === 0) {
    return (
      <div className="flex flex-1 items-center justify-center px-6">
        <div className="text-center max-w-md">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-accent">
            <Sparkles className="h-6 w-6 text-primary" />
          </div>
          <h2 className="text-lg font-semibold text-foreground">
            What post should we craft today?
          </h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Describe the topic, audience, or angle. The AI will draft a post you can copy
            straight to LinkedIn.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-3xl px-4 py-6 space-y-5">
        {chat.messages.map((m) => (
          <MessageBubble key={m.id} message={m} />
        ))}
        {isThinking && (
          <div className="flex justify-start">
            <div className="flex items-center gap-1.5 text-sm text-muted-foreground">
              <span className="h-2 w-2 rounded-full bg-muted-foreground/50 animate-pulse" />
              <span
                className="h-2 w-2 rounded-full bg-muted-foreground/50 animate-pulse"
                style={{ animationDelay: "150ms" }}
              />
              <span
                className="h-2 w-2 rounded-full bg-muted-foreground/50 animate-pulse"
                style={{ animationDelay: "300ms" }}
              />
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
