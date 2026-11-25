import React, { useState, useEffect } from "react";
import { SSEStream } from "./SSEStream";
import { ToolCallCard } from "../shared/components/ToolCallCard";
import { useChat } from "./useChat";

export const ChatFeature = () => {
  const { messages, sendMessage, isLoading, error } = useChat();
  const [sse, setSSE] = useState<SSEStream | null>(null);

  useEffect(() => {
    const evtSource = new EventSource("/api/chat/stream");
    setSSE(evtSource);

    evtSource.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.type === "text") {
        addMessage("assistant", data.delta);
      } else if (data.type === "tool_call") {
        addToolCall(data.tool);
      } else if (data.type === "tool_result") {
        addToolResult(data.tool, data.result);
      } else if (data.type === "done") {
        evtSource.close();
      }
    };

    evtSource.onerror = (error) => {
      console.error("SSE error:", error);
      evtSource.close();
    };
  }, []);

  const addMessage = (role: "user" | "assistant", content: string) => {
    sendMessage({ role, content });
  };

  const addToolCall = (tool: { id: string; name: string; args: Record<string, any>; }) => {
    sendMessage({
      role: "assistant",
      content: "",
      toolCalls: [{ id: tool.id, name: tool.name, args: tool.args, status: "pending" }],
    });
  };

  const addToolResult = (tool: { id: string; name: string; args: Record<string, any>; result: any; }) => {
    sendMessage({
      role: "assistant",
      content: "",
      toolCalls: [
        {
          id: tool.id,
          name: tool.name,
          args: tool.args,
          status: tool.result ? "completed" : "error",
          output: tool.result,
        },
      ],
    });
  };

  return (
    <div className="chat-feature min-h-screen bg-background text-foreground">
      <div className="chat-header padding border-b border-card-border">
        <h2 className="font-serif text-xl">Seyal AI Chat</h2>
        <button
          onClick={() => sendMessage({ role: "user", content: "Hello" })}
          className="btn-accent ml-auto"
        >
          Send
        </button>
      </div>

      <div className="chat-messages h-96 overflow-y-auto padding border border-card-rounded-lg space-y-2">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`message ${msg.role === "assistant" ? "bg-card" : "bg-primary/10"} rounded-lg padding`}
          >
            <p className="text-sm">{msg.content}</p>
            {msg.toolCalls && msg.toolCalls.length > 0 && (
              <ToolCallCard toolCalls={msg.toolCalls} />
            )}
          </div>
        ))}
      </div>

      <div className="chat-input padding border-t border-card-border">
        <input
          placeholder="Type a message..."
          onKeyDown={(e) => e.key === "Enter" && sendMessage({ role: "user", content: e.target.value })}
          value=""
          className="input-field bg-card border border-card-rounded-lg padding-focus"/>
        />
        <button
          onClick={() => sendMessage({ role: "user", content: "Hello" })}
          className="btn-accent">
          Send
        </button>
      </div>
    </div>
  );
};

