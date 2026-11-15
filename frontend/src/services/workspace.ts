const KEY = "stocklens.workspace";
let memory: string | null = null;

function fresh(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join("");
}

/**
 * An anonymous identity for this browser. It owns the watchlist and the paper portfolios, so they survive
 * reloads without an account. It is a label, not a secret: anyone who knows it can read that workspace.
 * Browser storage can be blocked, in which case the id lasts only until the page is closed.
 */
export function getWorkspaceId(): string {
  if (memory) return memory;
  try {
    const saved = localStorage.getItem(KEY);
    if (saved && /^[A-Za-z0-9-]{16,64}$/.test(saved)) return (memory = saved);
    memory = fresh();
    localStorage.setItem(KEY, memory);
  } catch {
    memory = memory ?? fresh();
  }
  return memory;
}
