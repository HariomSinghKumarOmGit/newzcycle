/**
 * Resolve WORKER_URL for cloud API routes, ignoring loopback URLs when running on Vercel.
 */
export function getCloudWorkerUrl(): string {
  const raw = process.env.WORKER_URL?.trim().replace(/\/+$/, "") || "";
  if (!raw) return "";
  if (process.env.VERCEL === "1" && /^https?:\/\/(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?$/i.test(raw)) {
    return "";
  }
  return raw;
}
