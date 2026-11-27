import { createAuthClient } from "@neon/auth";
import fs from "fs";
import { execSync } from "child_process";

// Load .env manually without external dependencies
let authUrl = process.env.NEON_AUTH_BASE_URL;
if (!authUrl && fs.existsSync(".env")) {
  const envText = fs.readFileSync(".env", "utf-8");
  const match = envText.match(/^NEON_AUTH_BASE_URL=(.+)$/m);
  if (match) {
    authUrl = match[1].trim();
  }
}
if (!authUrl) {
  console.error("NEON_AUTH_BASE_URL is not set in environment or .env!");
  process.exit(1);
}

console.log("Using Neon Auth Base URL:", authUrl);

const client = createAuthClient(authUrl);

async function run() {
  const timestamp = Date.now();
  const testEmail = `neontest_${timestamp}@example.com`;
  const testPassword = `SecureNeonPass_${timestamp}!`;
  const testName = `Neon Tester ${timestamp}`;

  console.log(`\n1. Signing up real user via Neon Auth SDK: ${testEmail}...`);
  
  const signUpRes = await client.signUp.email(
    {
      email: testEmail,
      password: testPassword,
      name: testName,
    },
    {
      headers: {
        Origin: "http://localhost:5173",
      },
    }
  );

  if (signUpRes.error) {
    console.error("Sign up failed with error:", signUpRes.error);
    process.exit(1);
  }

  console.log("Sign up succeeded!");
  console.log("User ID:", signUpRes.data?.user?.id);
  console.log("User Email:", signUpRes.data?.user?.email);
  console.log("User Name:", signUpRes.data?.user?.name);
  console.log("Email Verified:", signUpRes.data?.user?.emailVerified);
  console.log("Created At:", signUpRes.data?.user?.createdAt);

  console.log("\n2. Signing in and reading session back via client.signIn.email...");
  const signInRes = await client.signIn.email(
    {
      email: testEmail,
      password: testPassword,
    },
    {
      headers: {
        Origin: "http://localhost:5173",
      },
    }
  );

  if (signInRes.error) {
    console.error("Sign in failed with error:", signInRes.error);
    process.exit(1);
  }

  console.log("Sign in succeeded!");
  console.log("Session User ID:", signInRes.data?.user?.id);
  console.log("Session User Email:", signInRes.data?.user?.email);
  console.log("Session Token:", signInRes.data?.session?.token ? "Present (Verified)" : "None");
  console.log("Session Expires At:", signInRes.data?.session?.expiresAt);

  console.log("\n3. Verifying Neon Auth SQL Database Table (neon_auth.user)...");
  try {
    const dbOutput = execSync("python -m scripts.verify_neon_auth_db", { encoding: "utf-8" });
    console.log(dbOutput);
  } catch (dbErr) {
    console.warn("Could not query DB directly:", dbErr.message);
  }
}

run().catch(err => {
  console.error("Execution error:", err);
  process.exit(1);
});
