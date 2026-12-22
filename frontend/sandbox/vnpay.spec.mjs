import { test, expect } from '@playwright/test';
import { checkOrder } from './order-status.mjs';

test('VNPAY Sandbox xác nhận đơn mẫu NCB trên localhost', async ({ page, baseURL }) => {
    const gateway = 'https://sandbox.vnpayment.vn';
    const onGateway = path => url => url.origin === gateway && url.pathname.endsWith(path);
    await page.goto('/thanh-toan/?mau=1');
    await expect(page.getByText('Chế độ thử nghiệm. Không chuyển tiền thật.')).toBeVisible();
    await page.locator('input[value="vnpay"]').check();
    await expect(page.locator('input[name="simulate"]')).toHaveCount(0);
    await page.getByRole('button', { name: 'Đặt hàng' }).click();
    await page.waitForURL(onGateway('/Transaction/PaymentMethod.html'));
    await page.getByText('Quay lại', { exact: true }).filter({ visible: true }).first().click();
    await page.getByText('Xác nhận hủy', { exact: true }).filter({ visible: true }).last().click();
    await page.waitForURL(url => url.origin === baseURL && url.pathname === '/thong-bao/');
    await expect(page.locator('.payment-label')).toContainText('Đã hủy giao dịch');
    await expect(page.locator('.receipt-status .order-status')).toHaveText('Chờ xác nhận');
    const code = await page.locator('#order-code').innerText();
    await checkOrder(page, code, 'cancelled');
    await page.getByRole('button', { name: 'Thanh toán qua VNPAY' }).click();
    await page.waitForURL(onGateway('/Transaction/PaymentMethod.html'));
    await page.getByText('Thẻ nội địa và tài khoản ngân hàng', { exact: true }).click();
    await page.locator('button[value="NCB"]:visible').click();

    // Dữ liệu thử công khai của VNPAY tại https://sandbox.vnpayment.vn/apis/vnpay-demo/
    await page.waitForURL(onGateway('/Ncb/Transaction/Index.html'));
    await page.getByRole('textbox', { name: 'Số thẻ' }).pressSequentially('9704198526191432198', { delay: 40 });
    await page.getByPlaceholder(/Nhập tên/).filter({ visible: true }).fill('NGUYEN VAN A');
    await page.getByPlaceholder('MM/YY').filter({ visible: true }).pressSequentially('0715', { delay: 50 });
    await page.getByText('Tiếp tục', { exact: true }).filter({ visible: true }).click();
    const agree = page.getByText(/Đồng ý.*Tiếp tục/i).filter({ visible: true });
    const otp = page.getByPlaceholder('Nhập mã OTP');
    await agree.or(otp).first().waitFor({ state: 'visible' });
    if (await agree.isVisible()) await agree.click();
    await page.waitForURL(onGateway('/Ncb/Transaction/Confirm.html'));
    await otp.pressSequentially('123456', { delay: 60 });

    const returned = page.waitForRequest(req => {
        const url = new URL(req.url());
        return url.origin === baseURL && url.pathname === '/thanh-toan/vnpay/return/';
    });
    await page.getByRole('button', { name: 'Thanh toán', exact: true }).click();
    const params = new URL((await returned).url()).searchParams;
    expect(params.get('vnp_ResponseCode')).toBe('00');
    expect(params.get('vnp_TransactionStatus')).toBe('00');
    const transaction = params.get('vnp_TransactionNo');
    expect(transaction).toMatch(/^[1-9]\d{0,14}$/);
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
