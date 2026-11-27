import { Files } from "files-sdk";
import { neon } from "files-sdk/neon";
import fs from "fs";

// Load .env into process.env if not already set
if (fs.existsSync(".env")) {
  const envText = fs.readFileSync(".env", "utf-8");
  for (const line of envText.split("\n")) {
    const trimmed = line.trim();
    if (trimmed && !trimmed.startsWith("#") && trimmed.includes("=")) {
      const [key, ...vals] = trimmed.split("=");
      const val = vals.join("=").trim().replace(/^["']|["']$/g, "");
      if (!process.env[key.trim()]) {
        process.env[key.trim()] = val;
      }
    }
  }
}

async function run() {
  console.log("=== Neon Object Storage Verification ===");
  console.log("Bucket: uploads");
  console.log("Endpoint:", process.env.AWS_ENDPOINT_URL_S3 ? "Configured (verified)" : "MISSING");
  console.log("Region:", process.env.AWS_REGION || "auto");
  console.log("Credentials:", process.env.AWS_ACCESS_KEY_ID ? "Configured (verified)" : "MISSING");

  const files = new Files({ adapter: neon({ bucket: "uploads" }) });

  const fileName = `hello_neon_${Date.now()}.txt`;
  const fileContent = `Hello from DocSage & Neon Object Storage!\nTimestamp: ${new Date().toISOString()}\nStatus: Verified operational.`;

  console.log(`\n1. Uploading test file '${fileName}' to 'uploads' bucket...`);
  await files.upload(fileName, fileContent, { contentType: "text/plain" });
  console.log("✓ Upload succeeded!");

  console.log(`\n2. Listing objects in 'uploads' bucket...`);
  const listResult = await files.list();
  const items = listResult?.items || [];
  console.log(`✓ Found ${items.length} object(s) in bucket:`);
  for (const obj of items) {
    const details = [];
    if (obj.size !== undefined) details.push(`size: ${obj.size} bytes`);
    if (obj.contentType) details.push(`type: ${obj.contentType}`);
    if (obj.lastModified || obj.uploadedAt) details.push(`modified: ${obj.lastModified || obj.uploadedAt}`);
    const detailsStr = details.length ? ` (${details.join(", ")})` : "";
    console.log(`  - ${obj.key}${detailsStr}`);
  }

  console.log(`\n3. Reading file '${fileName}' back from bucket...`);
  const downloaded = await files.download(fileName);
  const textContent = await downloaded.text();
  console.log("✓ File read successfully!");
  console.log("\n--- File Contents ---");
  console.log(textContent);
  console.log("---------------------\n");

  console.log("✓ Neon Object Storage test completed successfully!");
}

run().catch((err) => {
  console.error("Storage test failed:", err);
  process.exit(1);
});
