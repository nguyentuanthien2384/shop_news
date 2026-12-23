import { test, expect } from '@playwright/test';
import { checkOrder } from './order-status.mjs';
import { payNCB, startVnpay } from './vnpay-ncb.mjs';

test('VNPAY Sandbox xác nhận đơn mẫu NCB trên localhost', async ({ page, baseURL }) => {
    await startVnpay(page);
    await page.getByText('Quay lại', { exact: true }).filter({ visible: true }).first().click();
    await page.getByText('Xác nhận hủy', { exact: true }).filter({ visible: true }).last().click();
    await page.waitForURL(url => url.origin === baseURL && url.pathname === '/thong-bao/');
    await expect(page.locator('.payment-label')).toContainText('Đã hủy giao dịch');
    await expect(page.locator('.receipt-status .order-status')).toHaveText('Chờ xác nhận');
    const code = await page.locator('#order-code').innerText();
    await checkOrder(page, code, 'cancelled');
    await page.getByRole('button', { name: 'Thanh toán qua VNPAY' }).click();
    const { transaction } = await payNCB(page, baseURL);
    await page.waitForURL(url => url.origin === baseURL && url.pathname === '/thong-bao/');
    const paid = page.getByRole('heading', { name: 'Đã thanh toán', exact: true });
    await expect(paid).toBeVisible();
    await page.reload();
    await expect(paid).toBeVisible();
    await expect(page.locator('#order-code')).toHaveText(code);
    await expect(page.locator('.receipt-status .order-status')).toHaveText('Đã xác nhận');
    await expect(page.getByText('Mã giao dịch VNPAY Sandbox ' + transaction)).toBeVisible();
    await checkOrder(page, code, 'confirmed');
    console.log('Đơn', await page.locator('#order-code').innerText(), '· VNPAY Sandbox', transaction);
});
