"use client";
import { useEffect, useState } from "react";
import type { ExecutionEvent, Task } from "@/types/nexus";
import { api } from "@/services/api";

export function useExecution(id: string | null) {
  const [snapshot, setSnapshot] = useState<{ id: string; events: ExecutionEvent[]; task?: Task }>();
  useEffect(() => {
    if (!id) return;
    const events: ExecutionEvent[] = [];
    let active = true;
    const refresh = () => api<Task>("/tasks/" + id).then(task => {
      if (active) setSnapshot({ id, task, events: [...events] });
    }).catch(() => undefined);
    const stream = new EventSource("/api/tasks/" + id + "/stream");
    stream.onmessage = event => {
      const current = JSON.parse(event.data) as ExecutionEvent;
      if (!events.some(item => item.id === current.id)) events.push(current);
      setSnapshot(previous => ({ id, events: [...events], task: previous?.id === id ? previous.task : undefined }));
      if (["plan", "approval", "approval_decided", "tool_failed", "completed", "failed", "cancelled", "running"].includes(current.kind)) {
        void refresh();
      }
    };
    stream.addEventListener("end", () => { stream.close(); void refresh(); });
    stream.onerror = () => { void refresh(); };
    void refresh();
    return () => { active = false; stream.close(); };
  }, [id]);
  return snapshot?.id === id ? snapshot : { events: [], task: undefined };
}
