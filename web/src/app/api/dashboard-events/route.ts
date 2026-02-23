import { NextRequest, NextResponse } from "next/server";

type DashboardEventBody = {
  event?: string;
  payload?: Record<string, unknown>;
};

export async function POST(request: NextRequest) {
  let body: DashboardEventBody = {};
  try {
    body = (await request.json()) as DashboardEventBody;
  } catch {
    body = {};
  }

  const event = body.event ?? "unknown_event";
  const payload = body.payload ?? {};
  const timestamp = new Date().toISOString();

  // Server-side console output appears in Next.js dev terminal.
  console.log(`[dashboard-event] ${timestamp} ${event} ${JSON.stringify(payload)}`);

  return NextResponse.json({ ok: true });
}
