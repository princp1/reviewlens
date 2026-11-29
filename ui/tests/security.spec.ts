import { test, expect } from '@playwright/test';
import { LoginPage } from '../pages/LoginPage';
import { RegisterPage } from '../pages/RegisterPage';
import { NewAnalysisPage } from '../pages/NewAnalysisPage';

test.describe('Аудит безопасности UI (OWASP: SEC-05 — SEC-08)', () => {
  test.beforeEach(async ({ page }) => {
    // Любой вызов alert()/confirm()/prompt() при XSS считается провалом теста
    page.on('dialog', async (dialog) => {
      const msg = dialog.message();
      await dialog.dismiss();
      throw new Error(`Обнаружена XSS-уязвимость! Сработал диалог браузера: ${msg}`);
    });
  });

  test('SEC-05: Неавторизованный пользователь не имеет доступа к приватным страницам и чужому анализу', async ({
    page,
  }) => {
    const protectedRoutes = ['/analysis/new', '/history', '/profile', '/analysis/999999'];

    for (const route of protectedRoutes) {
      await page.goto(route);
      await expect(page).toHaveURL(/\/login/);
    }
  });

  test('SEC-06: Форма регистрации отклоняет XSS-пейлоады в email без выполнения скрипта', async ({
    page,
  }) => {
    const registerPage = new RegisterPage(page);
    await registerPage.goto();

    const xssPayloads = [
      '<script>alert("XSS")</script>@test.ru',
      '"><img src=x onerror=alert(1)>@test.ru',
    ];

    for (const payload of xssPayloads) {
      await registerPage.fillForm(payload, 'ValidPassword123', 'ValidPassword123');
      await registerPage.submit();

      // Остаёмся на /register, переход в рабочую зону не происходит
      await expect(page).toHaveURL(/\/register/);
    }
  });

  test('SEC-07: Форма авторизации безопасно обрабатывает XSS и SQLi пейлоады', async ({ page }) => {
    const loginPage = new LoginPage(page);
    await loginPage.goto();

    await loginPage.fillForm('"><script>alert(1)</script>', "' OR 1=1 --");
    await loginPage.submit();

    await expect(page).toHaveURL(/\/login/);
  });

  test('SEC-08: Форма создания анализа блокирует javascript: схему и безопасно экранирует XSS в URL', async ({
    page,
  }) => {
    const analysisPage = new NewAnalysisPage(page);
    await analysisPage.loginByAccount();
    await analysisPage.goto();

    // 1. Опасная схема javascript: должна блокироваться клиентской валидацией
    await analysisPage.urlInput.fill('javascript:alert(document.cookie)');
    await analysisPage.submitButton.click();
    await expect(page).toHaveURL(/\/analysis\/new/);

    // 2. Валидный домен Otzovik с XSS-хвостом: не должен вызывать alert() ни на странице результата, ни в истории
    await analysisPage.urlInput.fill('https://otzovik.com/reviews/test/"><script>alert(1)</script>');
    await analysisPage.submitButton.click();
    await expect(page).toHaveURL(/\/analysis\/(new|\d+)/);

    // Дополнительно проверяем Stored XSS при рендеринге списка в истории
    await page.goto('/history');
    await expect(page.locator('body')).toBeVisible();
  });
});