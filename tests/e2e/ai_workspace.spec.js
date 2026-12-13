const { test, expect } = require('@playwright/test');

test('AI workspace CRUD, search and context inspector work offline', async ({ page }) => {
  await page.goto('/');
  await page.evaluate(() => window.go && window.go('ai'));
  await expect(page.locator('#chat-input')).toBeVisible();

  // New conversation then rename through the UI.
  await page.click('text=+ Cuộc trò chuyện mới');
  await expect(page.locator('#chat-convs')).toContainText('Cuộc trò chuyện mới');
  await page.click('#chat-convs >> text=Đổi tên');
  await page.fill('#chat-rename-input', 'Kịch bản kiểm thử');
  await page.click('#chat-rename-modal >> text=Lưu');
  await expect(page.locator('#chat-convs')).toContainText('Kịch bản kiểm thử');

  // Search filters the list locally.
  await page.fill('#chat-search', 'Kịch bản');
  await page.waitForTimeout(300);
  await expect(page.locator('#chat-convs')).toContainText('Kịch bản kiểm thử');

  // Context inspector runs entirely locally — no AI call.
  await page.fill('#chat-input', 'hoa hồng của sản phẩm này');
  await page.evaluate(() => window.previewChatContext && window.previewChatContext());
  await expect(page.locator('#chat-context-preview')).toContainText('Ước tính input tokens');

  // Archive then restore.
  await page.locator("#chat-convs .chat-conv").first().locator("[data-action=menu]").click();
  await page.locator("#conversation-menu [data-action=archive]").click();
  await page.waitForTimeout(300);
  await page.fill('#chat-search', '');
  await page.click('text=Đã lưu trữ');
  await expect(page.locator('#chat-archived')).toContainText('Kịch bản kiểm thử');
});

test('AI workspace is full-screen: business nav hidden, result panel collapsed by default', async ({ page }) => {
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  // Only the conversation sidebar + chat remain; the primary business nav is gone.
  await expect(page.locator('#shell')).toHaveClass(/ai-focus/);
  await expect(page.locator('.sidebar')).toBeHidden();
  const chatWidth = await page.locator('.ai-main').evaluate(el => el.getBoundingClientRect().width);
  expect(chatWidth).toBeGreaterThan(500);
  // The result panel is closed until an explicit toggle (or a real report).
  await expect(page.locator('#ai-result-panel')).toBeHidden();
  await page.click('#ai-result-toggle');
  await expect(page.locator('#ai-result-panel')).toBeVisible();
  await page.click('#ai-result-toggle');
  await expect(page.locator('#ai-result-panel')).toBeHidden();
  // Skill buttons live inside a compact Tools popover, not the main area.
  await expect(page.locator('#chat-tools')).toBeHidden();
  await page.click('#chat-tools-toggle');
  await expect(page.locator('#chat-tools')).toBeVisible();
  await expect(page.locator('#chat-tools')).toContainText('Nghiên cứu');
  // Technical details are behind the advanced toggle.
  await expect(page.locator('#chat-detail')).toBeHidden();
  // Toggling tools is an explicit action with an accessible expanded state.
  await expect(page.locator('#chat-tools-toggle')).toHaveAttribute('aria-expanded', 'true');
  await page.click('#chat-tools-toggle');
  await expect(page.locator('#chat-tools')).toBeHidden();
  await expect(page.locator('#chat-tools-toggle')).toHaveAttribute('aria-expanded', 'false');
});

test('connection manager opens inside AI workspace and shows backend state without generating', async ({ page }) => {
  let chatCalls = 0;
  await page.route('**/api/ai/chat', route => { chatCalls += 1; route.abort(); });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  await expect(page.locator('#ai-connect-manager')).toBeVisible();
  await page.click('#ai-connect-manager');
  await expect(page.locator('.conn-drawer')).toBeVisible();
  await expect(page.locator('.conn-drawer')).toContainText('Khả năng đã xác minh');
  await expect(page.locator('.conn-drawer')).toContainText('NOT VERIFIED / BLOCKED');
  await expect(page.locator('.conn-drawer')).toContainText('Không có API công khai');
  await expect(page.locator('#chat-input')).toBeVisible();
  await page.click('.conn-drawer header button');
  await expect(page.locator('.conn-drawer')).toHaveCount(0);
  expect(chatCalls).toBe(0);
});

test('image mode is capability-gated and switching modes generates nothing', async ({ page }) => {
  let chatCalls = 0;
  await page.route('**/api/ai/chat', route => { chatCalls += 1; route.abort(); });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  await page.click('#mode-image');
  await expect(page.locator('#mode-image')).toHaveClass(/active/);
  await expect(page.locator('#ai-mode-hint')).toContainText('chưa có image model được xác minh');
  await expect(page.locator('#mode-chat')).not.toHaveClass(/active/);
  expect(chatCalls).toBe(0);
});

test('saved result reopens in FULL text and converts to a real content draft', async ({ page }) => {
  const fullText = 'BÁO CÁO ĐẦY ĐỦ\n' + 'Dòng phân tích có nguồn và thời điểm. '.repeat(220) + '\nKẾT THÚC-BÁO-CÁO';
  expect(fullText.length).toBeGreaterThan(4000);
  const saved = await page.request.post('/api/ai/saved-results', { data: {
    result_id: 'e2e-result-full', title: 'Báo cáo E2E đầy đủ', content: fullText,
    source: 'e2e', conversation_id: '', task_id: '', product_id: '',
  }});
  expect(saved.ok()).toBeTruthy();

  await page.goto('/#ai');
  await page.waitForSelector('#saved-results');
  await page.click('#saved-results >> text=Báo cáo E2E đầy đủ');
  await expect(page.locator('#saved-result-modal')).toBeVisible();
  // Full text, not a 4000-char truncation.
  await expect(page.locator('#saved-result-body')).toContainText('KẾT THÚC-BÁO-CÁO');
  await expect(page.locator('#saved-result-body')).toContainText('Dòng phân tích có nguồn và thời điểm.');

  // Save to content creates a REAL draft row and opens the Content view with it.
  await page.click('#saved-result-modal >> text=Lưu vào nội dung');
  await expect(page.locator('#st-versions')).toContainText('KẾT THÚC-BÁO-CÁO', { timeout: 10000 });
  await expect(page.locator('#st-versions')).toContainText('Nội dung đầy đủ');
});

test('Hỏi AI and Nghiên cứu sâu share one chat pipeline with explicit scope confirmation', async ({ page }) => {
  let chatCalls = 0;
  await page.route('**/api/ai/chat', route => {
    chatCalls += 1;
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
      ok: true, text: 'Câu trả lời dùng chung pipeline.', state: 'COMPLETED',
      task_id: 'e2e-mode-task', request_id: 'e2e-mode-req', mode: 'ECO'}) });
  });
  await page.goto('/#ai');
  await page.waitForSelector('#chat-input');
  await expect(page.locator('#mode-chat')).toHaveClass(/active/);
  await page.click('#mode-deep');
  await expect(page.locator('#ai-mode-hint')).toContainText('dữ liệu AFFtool đã lưu');
  await page.fill('#chat-input', 'Cơ hội ngành hàng?');
  await page.click('#chat-send');
  await expect(page.locator('#ai-scope-confirm')).toBeVisible();
  expect(chatCalls).toBe(0);
  await page.click('#chat-send');
  expect(chatCalls).toBe(0);
  await page.click('#ai-scope-confirm');
  await expect(page.locator('#chat-msgs')).toContainText('Câu trả lời dùng chung pipeline.');
  expect(chatCalls).toBe(1);
});

test('research handoff carries research ID and evidence with zero generation on navigation', async ({ page }) => {
  let chatCalls = 0;
  await page.route('**/api/ai/chat', route => { chatCalls += 1; route.abort(); });
  await page.goto('/#research');
  await page.waitForFunction(() => typeof window.handoffResearchToAI === 'function');
  await page.evaluate(() => {
    window._aiResearchHandoff = {
      research_id: 'research-e2e', goal: 'nghiên cứu đồ gia dụng', scope: { category: 'đồ gia dụng' },
      snapshot: { products: [{ id: 1, name: 'Nồi chiên', platform: 'shopee' }], reviews: [] },
      data_version: 'v1'
    };
    window.handoffResearchToAI();
  });
  await expect(page.locator('#chat-input')).toHaveValue(/research-e2e/);
  await expect(page.locator('#mode-deep')).toHaveClass(/active/);
  await expect(page.locator('#ai-mode-hint')).toContainText('evidence snapshot');
  expect(chatCalls).toBe(0); // only UI navigation, no generation
});


