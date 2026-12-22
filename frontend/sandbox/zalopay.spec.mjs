import { test, expect, devices } from '@playwright/test';
import { checkOrder } from './order-status.mjs';

test.use({ ...devices['Desktop Chrome'], locale: 'vi-VN' });

test('ZaloPay Sandbox xác nhận đơn mẫu qua thẻ ATM trên localhost', async ({ page, baseURL }) => {
    const gateway = 'https://qcgateway.zalopay.vn';
    const bank = 'https://qcsimulatorbankconnector.zalopay.vn';
    await page.goto('/thanh-toan/?mau=1');
    await expect(page.getByText('Chế độ thử nghiệm. Không chuyển tiền thật.')).toBeVisible();
    await page.locator('input[value="zalopay"]').check();
    await expect(page.locator('input[name="simulate"]')).toHaveCount(0);
    await page.getByRole('button', { name: 'Đặt hàng' }).click();
    await page.waitForURL(url => url.origin === gateway && url.pathname.startsWith('/pay/v2'));
    const cancel = page.getByText('Hủy giao dịch', { exact: true }).filter({ visible: true });
    await cancel.first().click();
    await cancel.last().click();
    await page.getByText('Về ngay', { exact: true }).click();
    await page.waitForURL(url => url.origin === baseURL && url.pathname === '/thong-bao/');
    await expect(page.locator('.payment-label')).toContainText('Đã hủy giao dịch');
    await expect(page.locator('.receipt-status .order-status')).toHaveText('Chờ xác nhận');
    const code = await page.locator('#order-code').innerText();
    await checkOrder(page, code, 'cancelled');
    await page.getByRole('button', { name: 'Thanh toán qua ZaloPay' }).click();
    await page.waitForURL(url => url.origin === gateway && url.pathname.startsWith('/pay/v2'));
    await page.getByText(/tài khoản nội địa/i).click();
    await page.waitForURL(url => url.origin === gateway && url.pathname.endsWith('/atm-one-form'));

    // Chỉ dùng thẻ ATM thử tại https://docs.zalopay.vn/vi/docs/developer-tools/test-instructions/testing/
    await page.getByPlaceholder('Nhập số thẻ').pressSequentially('9704540000000062', { delay: 55 });
    await page.getByPlaceholder(/Nhập tên trên thẻ/i).fill('NGUYEN VAN A');
    await page.getByPlaceholder('mm/yy').pressSequentially('1018', { delay: 60 });
    await expect(page.locator('#savePhoneNumber')).not.toBeChecked();
    await page.getByRole('button', { name: /Thanh toán/ }).click();
    await page.getByRole('button', { name: 'Tiếp tục thanh toán', exact: true }).click();
    await page.waitForURL(url => url.origin === bank && url.pathname === '/napas3/otp');
    await expect(page.getByText('Simulation', { exact: true })).toBeVisible();
    await page.getByPlaceholder('SMS OTP').fill('123456');

    const returned = page.waitForRequest(req => {
        const url = new URL(req.url());
        return url.origin === baseURL && url.pathname === '/thanh-toan/zalopay/return/';
    });
    await page.getByRole('button', { name: 'Submit' }).click();
    const params = new URL((await returned).url()).searchParams;
    expect(params.get('status')).toBe('1');
    await page.waitForURL(url => url.origin === baseURL && url.pathname === '/thong-bao/');
    const paid = page.getByRole('heading', { name: 'Đã thanh toán', exact: true });
    await expect(paid).toBeVisible({ timeout: 25000 });
    const receipt = page.getByText(/Mã giao dịch ZaloPay Sandbox [1-9]\d+/);
    const transaction = await receipt.locator('strong').innerText();
    await page.reload();
    await expect(paid).toBeVisible();
    await expect(page.locator('#order-code')).toHaveText(code);
    await expect(page.locator('.receipt-status .order-status')).toHaveText('Đã xác nhận');
    await expect(receipt).toContainText(transaction);
    await checkOrder(page, code, 'confirmed');
    console.log('Đơn', await page.locator('#order-code').innerText(), '· ZaloPay Sandbox', transaction);
});
