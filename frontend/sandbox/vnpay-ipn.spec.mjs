import { test, expect } from '@playwright/test';
import { payNCB, startVnpay } from './vnpay-ncb.mjs';
import { checkOrder } from './order-status.mjs';

test('VNPAY NCB cập nhật đơn khi đóng tab trước khi về localhost', async ({ page, context, browser, baseURL }) => {
    await startVnpay(page);
    const { transaction, code } = await payNCB(page, baseURL, { blockReturn: true });
    await page.close();
    expect(code).toMatch(/^[A-Z0-9]{1,10}$/);
    console.log('Đơn', code, '· NCB trả 00/00, đã chặn Return URL và đóng tab.');

    // Trang tra cứu không có phiên đặt hàng chỉ đọc trạng thái, không gọi querydr.
    const lookup = await browser.newPage({ baseURL, javaScriptEnabled: false });
    try {
        await lookup.goto('/kiem-tra-don-hang/');
        await lookup.locator('#code').fill(code);
        await expect.poll(async () => {
            await lookup.getByRole('button', { name: 'Tra cứu', exact: true }).click();
            await expect(lookup.locator('article h2')).toContainText(code);
            await expect(lookup.locator('.payment-label')).toHaveCount(0);
            return (await lookup.locator('.track .done').last().innerText()).trim();
        }, { intervals: [2000, 5000, 10000], timeout: 90000 }).toBe('Đã xác nhận');
    } finally {
        await lookup.close();
    }

    const receipt = await context.newPage();
    await receipt.goto('/thong-bao/?t=order&code=' + code);
    await expect(receipt.getByText('Mã giao dịch VNPAY Sandbox ' + transaction)).toBeVisible();
    await checkOrder(receipt, code, 'confirmed');
});
