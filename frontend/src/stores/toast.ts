import { defineStore } from "pinia";
import { ref } from "vue";

export interface Toast {
  id: number;
  kind: "info" | "success" | "error";
  message: string;
}

export const useToastStore = defineStore("toast", () => {
  const items = ref<Toast[]>([]);
  let next = 1;

  function show(message: string, kind: Toast["kind"] = "info", timeout = 5000) {
    const id = next++;
    items.value.push({ id, kind, message });
    if (timeout > 0) setTimeout(() => dismiss(id), timeout);
  }

  function dismiss(id: number) {
    items.value = items.value.filter((t) => t.id !== id);
  }

  return { items, show, dismiss };
});
