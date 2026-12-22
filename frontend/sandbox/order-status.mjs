import { expect } from '@playwright/test';

// Đối chiếu biên nhận, API và trang tra cứu trong cùng phiên đặt hàng.
export async function checkOrder(page, code, outcome) {
    const paid = outcome === 'confirmed';
    const payment = {
        confirmed: 'Đã thanh toán',
        cancelled: 'Đã hủy giao dịch',
        failed: 'Thanh toán thất bại',
        expired: 'Phiên hết hạn, chưa xác nhận thanh toán',
    }[outcome];
    expect(payment).toBeDefined();
    const status = paid ? 'Đã xác nhận' : 'Chờ xác nhận';
    const response = await page.request.get(`/thanh-toan/${code}/trang-thai/`);
    expect(response.ok()).toBeTruthy();
    const data = await response.json();
    expect(data).toMatchObject({
        paid, payment_status: outcome, status: paid ? 'confirm' : 'order', status_label: status,
    });
    if (outcome === 'failed') expect(data.state).toBe('retry');
    if (outcome === 'expired') expect(data.state).toBe('expired');
    await expect(page.locator('.payment-label strong')).toHaveText(payment);
    await expect(page.locator('.receipt-status .order-status')).toHaveText(status);
    const lookup = await page.context().newPage();
    try {
        await lookup.goto('/kiem-tra-don-hang/');
        await lookup.locator('#code').fill(code);
        await lookup.getByRole('button', { name: 'Tra cứu', exact: true }).click();
        await expect(lookup.locator('article h2')).toContainText(code);
        await expect(lookup.locator('.payment-label strong')).toHaveText(payment);
        await expect(lookup.locator('.track .done').last()).toHaveText(status);
    } finally {
        await lookup.close();
    }
}
