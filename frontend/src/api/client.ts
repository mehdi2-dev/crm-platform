import { useSessionStore } from "@/stores/session";

/** Oturuma bağlı HTTP istemcisi; bileşen ve store'lardan kullanılır. */
export function useApi() {
  return useSessionStore().http;
}

export const API = "/api/v1";
