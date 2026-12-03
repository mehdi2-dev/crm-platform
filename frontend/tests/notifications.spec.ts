import { describe, expect, it } from "vitest";

import { notificationLink } from "@/stores/notifications";

describe("notification links", () => {
  it("points each entity to its screen", () => {
    expect(notificationLink({ entity_type: "quote", entity_id: "q1" })).toBe("/quotes/q1");
    expect(notificationLink({ entity_type: "lead", entity_id: "l1" })).toBe("/leads/l1");
    expect(notificationLink({ entity_type: "report", entity_id: "r1" })).toBe("/reports");
    expect(notificationLink({ entity_type: "task", entity_id: "t1" })).toBe("/tasks");
    expect(notificationLink({ entity_type: "unknown", entity_id: "x" })).toBeNull();
    expect(notificationLink({ entity_type: "quote", entity_id: null })).toBeNull();
  });
});
