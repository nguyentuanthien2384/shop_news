import { existsSync } from 'node:fs';
import { chromium, defineConfig } from '@playwright/test';

// Tách khỏi npm test vì mỗi lần chạy sẽ tạo giao dịch ở cổng sandbox chính thức.
export default defineConfig({
    testMatch: ['vnpay.spec.mjs', 'zalopay.spec.mjs', 'sepay.spec.mjs'],
    timeout: 90000,
    retries: 0,
    outputDir: '../../.sandbox/gateway-results',
    preserveOutput: 'never',
    reporter: 'list',
    use: {
        baseURL: 'http://localhost:8000',
        channel: existsSync(chromium.executablePath()) ? 'chromium' : 'chrome',
        launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH },
        trace: 'off', screenshot: 'off', video: 'off',
    },
});
