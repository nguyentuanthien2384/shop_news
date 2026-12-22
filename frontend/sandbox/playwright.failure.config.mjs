import { defineConfig } from '@playwright/test';
import sandbox from './playwright.config.mjs';

export default defineConfig({
    ...sandbox,
    testMatch: 'failure.spec.mjs',
    timeout: 18 * 60 * 1000,
    fullyParallel: true,
    workers: 2,
    outputDir: '../../.sandbox/failed-payment-results',
});
