import { expect } from '@playwright/test';

const gateway = 'https://sandbox.vnpayment.vn';
const onGateway = path => url => url.origin === gateway && url.pathname.endsWith(path);

export async function startVnpay(page) {
    await page.goto('/thanh-toan/?mau=1');
    await expect(page.getByText('Chế độ thử nghiệm. Không chuyển tiền thật.')).toBeVisible();
    await page.locator('input[value="vnpay"]').check();
    await expect(page.locator('input[name="simulate"]')).toHaveCount(0);
    await page.getByRole('button', { name: 'Đặt hàng' }).click();
    await page.waitForURL(onGateway('/Transaction/PaymentMethod.html'));
}

export async function payNCB(page, baseURL, { blockReturn = false } = {}) {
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

    const isReturn = url => url.origin === baseURL && url.pathname === '/thanh-toan/vnpay/return/';
    let returned;
    if (blockReturn) {
        // Chặn ngay phản hồi 302 của cổng trước khi Chromium đi theo Location.
        // Chặn cả điều hướng trực tiếp trong trường hợp cổng dùng JavaScript.
        let capture;
        returned = new Promise(resolve => { capture = resolve; });
        await page.route(url => url.origin === gateway || isReturn(url), async route => {
            const url = new URL(route.request().url());
            if (isReturn(url)) {
                await route.abort();
                return capture(url);
            }
            const response = await route.fetch({ maxRedirects: 0 });
            const target = new URL(response.headers().location || '/', url);
            if (isReturn(target)) {
                await route.abort();
                return capture(target);
            }
            await route.fulfill({ response });
        });
    } else {
        returned = page.waitForRequest(req => isReturn(new URL(req.url()))).then(req => new URL(req.url()));
    }
    await page.getByRole('button', { name: 'Thanh toán', exact: true }).click();
    const params = (await returned).searchParams;
    expect(params.get('vnp_ResponseCode')).toBe('00');
    expect(params.get('vnp_TransactionStatus')).toBe('00');
    const transaction = params.get('vnp_TransactionNo');
    expect(transaction).toMatch(/^[1-9]\d{0,14}$/);
    return { transaction, code: params.get('vnp_OrderInfo').split(' ').at(-1) };
}
