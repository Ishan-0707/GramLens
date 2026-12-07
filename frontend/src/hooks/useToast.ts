import * as React from "react";

export type ToastVariant = "default" | "success" | "warning" | "destructive";

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  variant?: ToastVariant;
}

type ToastListener = (toasts: ToastMessage[]) => void;

const listeners = new Set<ToastListener>();
let memoryToasts: ToastMessage[] = [];

function notifyListeners() {
  for (const listener of listeners) {
    listener([...memoryToasts]);
  }
}

export function toast(input: Omit<ToastMessage, "id">): string {
  const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  memoryToasts = [...memoryToasts, { ...input, id }].slice(-4);
  notifyListeners();
  window.setTimeout(() => dismissToast(id), 4500);
  return id;
}

export function dismissToast(id: string): void {
  memoryToasts = memoryToasts.filter((item) => item.id !== id);
  notifyListeners();
}

export function useToast() {
  const [toasts, setToasts] = React.useState<ToastMessage[]>(memoryToasts);

  React.useEffect(() => {
    listeners.add(setToasts);
    return () => {
      listeners.delete(setToasts);
    };
  }, []);

  return { toasts, toast, dismiss: dismissToast };
}
