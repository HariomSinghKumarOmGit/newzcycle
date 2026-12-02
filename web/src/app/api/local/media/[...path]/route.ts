import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

const WORKER_BASE = (process.env.WORKER_URL || "http://127.0.0.1:8000").trim().replace(/\/+$/, "");

export async function GET(
  _req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const { path } = await context.params;
  const rel = path.map(encodeURIComponent).join("/");
  const upstream = await fetch(`${WORKER_BASE}/local/media/${rel}`, { cache: "no-store" });
  if (!upstream.ok || !upstream.body) {
    return NextResponse.json({ error: "Media not found" }, { status: upstream.status });
  }
  const contentType = upstream.headers.get("content-type") || "application/octet-stream";
  return new NextResponse(upstream.body, {
    status: 200,
    headers: {
      "Content-Type": contentType,
      "Cache-Control": "no-store",
    },
  });
}
