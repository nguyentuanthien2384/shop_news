import { defineConfig } from '@playwright/test';
import { existsSync } from 'node:fs';

const python = process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python';
const baseURL = 'http://127.0.0.1:8029';

export default defineConfig({
    testDir: './frontend/tests',
    workers: 1,
    reporter: 'list',
    use: {
        baseURL, screenshot: 'only-on-failure',
        launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH },
    },
    webServer: {
        command: `${existsSync(python) ? python : 'python'} -m frontend.testserver`,
        url: baseURL,
        reuseExistingServer: false, timeout: 120000,
        stderr: 'pipe', env: { PYTHONUTF8: '1' },
    },
    projects: [
        { name: 'Desktop', use: { viewport: { width: 1366, height: 860 } } },
        { name: 'Mobile', use: { viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true } },
    ],
});
