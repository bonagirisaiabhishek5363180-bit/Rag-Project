import { test, expect } from '@playwright/test';
import fs from 'fs';
import path from 'path';

test.describe('Full-Stack Auth & Profile Lifecycle E2E', () => {
  const timestamp = Date.now();
  const testEmail = `user_${timestamp}@example.com`;
  const testPassword = 'SecurePassword123!';

  // Create temporary test images
  const tmpDir = path.resolve('tests', '__tmp__');
  if (!fs.existsSync(tmpDir)) {
    fs.mkdirSync(tmpDir, { recursive: true });
  }

  // 1x1 valid PNG
  const validPngPath = path.join(tmpDir, 'valid_avatar.png');
  const pngHeader = Buffer.from([
    0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
    0x49, 0x48, 0x44, 0x52, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
    0x08, 0x06, 0x00, 0x00, 0x00, 0x1f, 0x15, 0xc4, 0x89, 0x00, 0x00, 0x00,
    0x0a, 0x49, 0x44, 0x41, 0x54, 0x78, 0x9c, 0x63, 0x00, 0x01, 0x00, 0x00,
    0x05, 0x00, 0x01, 0x0d, 0x0a, 0x2d, 0xb4, 0x00, 0x00, 0x00, 0x00, 0x49,
    0x45, 0x4e, 0x44, 0xae, 0x42, 0x60, 0x82,
  ]);
  fs.writeFileSync(validPngPath, pngHeader);

  // 3 MB oversized file
  const oversizedPath = path.join(tmpDir, 'oversized.png');
  fs.writeFileSync(oversizedPath, Buffer.alloc(3 * 1024 * 1024 + 100));

  test('Complete authentication, profile update, avatar persistence across reloads, and route guard verification', async ({
    page,
  }) => {
    // 1. Verify wrong password on login returns standard error banner
    await page.goto('/login');
    await page.fill('#login-email', 'nonexistent@example.com');
    await page.fill('#login-password', 'WrongPassword123!');
    await page.click('button[type="submit"]');

    const errorBanner = page.locator('.error-banner');
    await expect(errorBanner).toBeVisible();
    await expect(errorBanner).toContainText(/invalid email or password/i);

    // 2. Sign up with fresh credentials
    await page.goto('/signup');
    await page.fill('#signup-email', testEmail);
    await page.fill('#signup-password', testPassword);
    await page.fill('#signup-confirm-password', testPassword);
    await page.click('button[type="submit"]');

    // 3. Lands on protected Dashboard
    await page.waitForURL('/dashboard');
    await expect(page.locator('h1')).toContainText(/welcome back/i);

    // 4. Navigate to Profile page
    await page.goto('/profile');
    await page.waitForURL('/profile');
    await expect(page.locator('#profile-email')).toHaveValue(testEmail);

    // 5. Test oversized avatar rejection (3 MB)
    const fileChooserPromise = page.waitForEvent('filechooser');
    await page.click('button:has-text("Select picture...")');
    const fileChooser = await fileChooserPromise;
    await fileChooser.setFiles(oversizedPath);

    await expect(page.locator('.error-banner')).toContainText(/avatar file is too large/i);

    // 6. Upload valid avatar
    const validFileChooserPromise = page.waitForEvent('filechooser');
    await page.click('button:has-text("Select picture...")');
    const validFileChooser = await validFileChooserPromise;
    await validFileChooser.setFiles(validPngPath);

    // Click Upload & Save
    await page.click('button:has-text("Upload & Save")');
    await expect(page.locator('.success-banner')).toContainText(/profile picture uploaded and updated successfully/i);

    // 7. Edit text fields (display name & bio)
    await page.fill('#profile-display-name', 'Alex Rivers');
    await page.fill('#profile-bio', 'Senior Systems Engineer working with Neon Postgres.');
    await page.click('button:has-text("Save Profile")');
    await expect(page.locator('.success-banner')).toContainText(/profile information saved successfully/i);

    // 8. RELOAD THE PAGE: Verify text and avatar still persist after full page refresh
    await page.reload();
    await expect(page.locator('#profile-display-name')).toHaveValue('Alex Rivers');
    await expect(page.locator('#profile-bio')).toHaveValue('Senior Systems Engineer working with Neon Postgres.');
    const avatarImg = page.locator('.avatar-preview-img');
    await expect(avatarImg).toBeVisible();
    const avatarSrc = await avatarImg.getAttribute('src');
    expect(avatarSrc).toBeTruthy();
    expect(avatarSrc).toContain('avatars/');

    // 9. Log out
    await page.click('button:has-text("Log out")');
    await page.waitForURL('/login');

    // 10. Route guard: Visiting /profile directly must redirect to /login
    await page.goto('/profile');
    await page.waitForURL('/login');

    // 11. Log in again with credentials
    await page.fill('#login-email', testEmail);
    await page.fill('#login-password', testPassword);
    await page.click('button[type="submit"]');

    // Returns directly to requested /profile destination via targetDestination
    await page.waitForURL('/profile');
    await expect(page.locator('#profile-display-name')).toHaveValue('Alex Rivers');
    await expect(page.locator('.avatar-preview-img')).toBeVisible();
  });
});
