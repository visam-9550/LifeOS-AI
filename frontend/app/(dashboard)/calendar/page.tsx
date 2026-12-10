import type { Metadata } from "next";
import { CalendarWorkspace } from "@/components/calendar/calendar-workspace";

export const metadata: Metadata = { title: "Calendar · LifeOS AI" };

export default function CalendarPage() {
  return <CalendarWorkspace />;
}
