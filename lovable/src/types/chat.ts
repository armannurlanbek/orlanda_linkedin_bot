export type Role = "user" | "assistant";

export interface PostCard {
  id: string;
  content: string;
}

export interface Message {
  id: string;
  role: Role;
  mode?: "chat" | "draft" | "edit";
  content: string;
  posts?: PostCard[];
  traceSteps?: string[];
  createdAt: number;
}

export interface Chat {
  id: string;
  title: string;
  messages: Message[];
  createdAt: number;
}
