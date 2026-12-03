import { ref } from "vue";

import { API } from "@/api/client";
import { userMessage } from "@/api/errors";
import type { Task } from "@/api/resources";
import { useSessionStore } from "@/stores/session";
import { useToastStore } from "@/stores/toast";

/** Görev tamamlama/iptal; kapanmış görev değiştirilemez (sunucu 409 döner). */
export function useTaskActions(onChange: () => void | Promise<void>) {
  const session = useSessionStore();
  const toast = useToastStore();
  const busy = ref(false);

  async function run(task: Task, action: "complete" | "cancel") {
    busy.value = true;
    try {
      await session.http.post(`${API}/tasks/${task.id}/${action}`);
      toast.show(action === "complete" ? "Görev tamamlandı." : "Görev iptal edildi.", "success");
      await onChange();
    } catch (e) {
      toast.show(userMessage(e), "error", 8000);
    } finally {
      busy.value = false;
    }
  }

  return { busy, complete: (t: Task) => run(t, "complete"), cancel: (t: Task) => run(t, "cancel") };
}
