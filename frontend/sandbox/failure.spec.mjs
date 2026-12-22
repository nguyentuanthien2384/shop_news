import { test, expect } from '@playwright/test';
import { checkOrder } from './order-status.mjs';

// Đợi chính cổng thử đóng phiên, không sửa đồng hồ, chữ ký hay dữ liệu trong đơn.
for (const method of ['vnpay', 'zalopay']) {
    test(`${method} báo thất bại khi hết hạn và cho thử lại cùng đơn`, async ({ page, baseURL }) => {
        const vnpay = method === 'vnpay';
        const host = vnpay ? 'https://sandbox.vnpayment.vn' : 'https://qcgateway.zalopay.vn';
        const name = vnpay ? 'VNPAY' : 'ZaloPay';
        await page.goto('/thanh-toan/?mau=1');
        await expect(page.getByText('Chế độ thử nghiệm. Không chuyển tiền thật.')).toBeVisible();
        await page.locator(`input[value="${method}"]`).check();
        await page.getByRole('button', { name: 'Đặt hàng' }).click();
        await page.waitForURL(url => url.origin === host, { timeout: 30000 });
        const back = await page.waitForRequest(request => {
            const url = new URL(request.url());
            return url.origin === baseURL && url.pathname === `/thanh-toan/${method}/return/`;
        }, { timeout: 16 * 60 * 1000 });
        const params = new URL(back.url()).searchParams;
        if (vnpay) {
            expect(params.get('vnp_TransactionStatus')).toBe('02');
            expect(['11', '15']).toContain(params.get('vnp_ResponseCode'));
        } else {
            expect(params.get('status')).toBe('-49');
        }
        await page.waitForURL(url => url.origin === baseURL && url.pathname === '/thong-bao/');
        const failed = page.getByRole('heading', { name: 'Thanh toán thất bại', exact: true });
        await expect(failed).toBeVisible({ timeout: 25000 });
        const code = await page.locator('#order-code').innerText();
        await page.reload();
        await expect(failed).toBeVisible();
        await checkOrder(page, code, 'failed');
        await expect(page.getByRole('button', { name: 'Thanh toán qua ' + name })).toBeVisible();
        await expect(page.locator('.sandbox-transaction')).toHaveCount(0);
    });
}
