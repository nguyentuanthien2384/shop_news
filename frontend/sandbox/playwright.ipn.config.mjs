import { defineConfig } from '@playwright/test';
import sandbox from './playwright.config.mjs';

export default defineConfig({
    ...sandbox,
    testMatch: 'vnpay-ipn.spec.mjs',
    timeout: 150000,
    outputDir: '../../.sandbox/vnpay-ipn-results',
});
