import { Message } from "@/types/chat";
import { PostCard } from "./PostCard";
import { cn } from "@/lib/utils";
import { Fragment } from "react";

interface Props {
  message: Message;
}

function renderLightMarkdown(text: string) {
  const pattern = /(\*\*[^*]+\*\*|__[^_]+__)/g;
  const parts = text.split(pattern);

  return parts.map((part, idx) => {
    const isAsteriskBold = part.startsWith("**") && part.endsWith("**") && part.length > 4;
    const isUnderscoreBold = part.startsWith("__") && part.endsWith("__") && part.length > 4;
    if (isAsteriskBold || isUnderscoreBold) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

export function MessageBubble({ message }: Props) {
  const isUser = message.role === "user";
  const normalizedContent = message.content.trim();
  const hasDuplicatePost =
    !isUser &&
    !!message.posts?.some((post) => post.content.trim() === normalizedContent);

  return (
    <div className={cn("flex w-full", isUser ? "justify-end" : "justify-start")}>
      <div className={cn("max-w-[80%]", isUser ? "items-end" : "items-start")}>
        {isUser ? (
          <div className="rounded-2xl bg-bubble-user text-bubble-user-foreground px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap">
            {message.content}
          </div>
        ) : (
          <div className="text-sm leading-relaxed text-foreground whitespace-pre-wrap">
            {message.mode && (
              <div className="mb-2 inline-block rounded border border-border/70 bg-muted/50 px-2 py-0.5 text-[10px] uppercase tracking-wide text-muted-foreground">
                {message.mode}
              </div>
            )}
            {!hasDuplicatePost && renderLightMarkdown(message.content)}
            {message.posts?.map((p) => (
              <PostCard key={p.id} post={p} />
            ))}
            {!!message.traceSteps?.length && (
              <div className="mt-3 rounded-md border border-border/70 bg-muted/40 px-3 py-2 text-xs text-muted-foreground whitespace-normal">
                <div className="mb-1 font-medium text-foreground">Process trace</div>
                {message.traceSteps.map((step, idx) => (
                  <div key={`${idx}-${step}`}>{`${idx + 1}. ${step}`}</div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
