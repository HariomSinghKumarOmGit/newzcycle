import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

const WORKER_BASE = (process.env.WORKER_URL || "http://127.0.0.1:8000").trim().replace(/\/+$/, "");

export async function GET() {
  try {
    const res = await fetch(`${WORKER_BASE}/local/outputs`, { cache: "no-store" });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json(
      { ok: false, error: err instanceof Error ? err.message : "Local worker unreachable on port 8000" },
      { status: 502 }
    );
  }
}

export async function POST(req: NextRequest) {
  try {
    const body = await req.json().catch(() => ({}));
    const res = await fetch(`${WORKER_BASE}/local/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json(
      { ok: false, error: err instanceof Error ? err.message : "Local worker generation failed" },
      { status: 502 }
    );
  }
}
