import { useState } from "react";
import { Copy, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PostCard as PostCardType } from "@/types/chat";
import { toast } from "sonner";

interface Props {
  post: PostCardType;
}

export function PostCard({ post }: Props) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(post.content);
    setCopied(true);
    toast.success("Post copied to clipboard");
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="mt-3 rounded-lg border border-border bg-card shadow-sm overflow-hidden">
      <div className="flex items-center justify-between px-4 py-2 border-b border-border bg-surface">
        <span className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
          LinkedIn Post Draft
        </span>
        <Button
          size="sm"
          variant="ghost"
          onClick={handleCopy}
          className="h-7 gap-1.5 text-xs"
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      <div className="px-4 py-3 whitespace-pre-wrap text-sm leading-relaxed text-card-foreground">
        {post.content}
      </div>
      <div className="px-4 py-2 border-t border-border bg-surface text-xs text-muted-foreground">
        {post.content.length} characters
      </div>
    </div>
  );
}
