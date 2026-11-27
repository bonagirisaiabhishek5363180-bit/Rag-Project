import { createAuthClient } from "@neon/auth";

// Use our backend proxy for all Neon Auth SDK calls so they work
// in both dev (port 5173, Vite proxy) and production (port 8000).
// The backend at /api/neon-auth/* forwards every request to Neon.
const authUrl =
  import.meta.env.VITE_NEON_AUTH_PROXY_URL ||
  `${window.location.origin}/api/neon-auth`;

export const neonAuth = createAuthClient(authUrl);
