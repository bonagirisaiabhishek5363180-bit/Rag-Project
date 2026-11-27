import { createAuthClient } from "@neon/auth";

const authUrl =
  import.meta.env.VITE_NEON_AUTH_URL ||
  "https://ep-billowing-lake-bbctbsih.neonauth.c-15.us-east-1.aws.neon.tech/neondb/auth";

export const neonAuth = createAuthClient(authUrl);
