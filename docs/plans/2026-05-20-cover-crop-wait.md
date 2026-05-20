# Cover Crop Wait Fix Implementation Plan

> **For Hermes:** Follow coder-development-pipeline: notify user → wait confirmation → execute via Claude Code.

**Goal:** 修复封面上传流程中，\"从正文选择\"图片后编辑封面弹窗裁剪等待不足导致草稿箱无封面截图的问题。

**Root Cause:** `_set_cover_from_body()` 点击正文图片后，微信弹出编辑封面弹窗（裁剪框），需要 ~3 秒生成裁剪预览。当前代码只用 `wait_for_timeout(3000)` 盲等，没有主动等待裁剪预览图加载完成就去点确认按钮，导致确认按钮可能不存在或点击失效。

**Tech Stack:** Python 3 + Playwright (async)

---

### Task 1: 添加裁剪预览等待逻辑

**Objective:** 在点击正文图片后，主动等待编辑封面弹窗中的裁剪预览区域加载完成，再尝试点击确认按钮。

**Files:**
- Modify: `src/wechat_publisher.py:462` — 在 line 462 的 `wait_for_timeout(3000)` 之后，添加主动等待裁剪预览的逻辑

**Step 1: 分析弹窗结构**

在点击正文图片后，微信会打开一个编辑封面弹窗（`.js_cover_outer` 或 `.cover-outer` 类），其中包含：
- 裁剪预览图（`img` 标签，其 `src` 初始为空或 loading，裁剪完成后更新为真实图片 URL）
- 确定/取消按钮（`.js_confirm` 或文本为"确定"的按钮）

**Step 2: 编写等待裁剪完成的 Helper 函数**

在 `_set_cover_from_body` 中添加主动等待逻辑：
- 等待编辑封面弹窗可见（`.cover-outer` 或可用的 CSS 选择器）
- 等待裁剪预览图中的 `img` 加载完成（`naturalWidth > 0 && complete`）
- 设置超时 10 秒，超时则 `warning` 日志但继续尝试点确认按钮

**Step 3: 代码变更**

在 line 462 的 `await page.wait_for_timeout(3000)` 之后，替换为：

```python
# Wait for the cover editing dialog crop preview to finish
# The dialog takes ~3 seconds to crop and display the selected image
try:
    # Wait for the cover editing dialog to appear
    cover_outer = page.locator(".cover-outer, .js_cover_outer").first
    await cover_outer.wait_for(state="visible", timeout=8000)
    logger.info("Cover editing dialog appeared")

    # Wait for the crop preview image to load
    # The img inside has its src set to a blob/data URL when cropping completes
    await page.wait_for_function(
        """() => {
            const imgs = document.querySelectorAll('.cover-outer img, .js_cover_outer img');
            for (const img of imgs) {
                if (img.complete && img.naturalWidth > 0) return true;
            }
            return false;
        }""",
        timeout=10000,
    )
    logger.info("Crop preview image loaded successfully")
except Exception as e:
    logger.warning("Cover crop did not complete within timeout: %s", e)
```

**Step 4: 优化确认按钮查找**

当前确认按钮查找使用 JS evaluate 遍历 DOM，可以增加 Playwright locator 方式优先查找：

```python
# 先检查是否有可见的确定按钮在编辑封面弹窗内
try:
    confirm_btn = cover_outer.locator("button, a, span", has_text="确定").first
    if await confirm_btn.count() > 0 and await confirm_btn.is_visible():
        await confirm_btn.click(timeout=3000)
        confirm_clicked = True
except Exception:
    pass  # fallback to existing JS evaluate
```

---

### Task 2: 增加图片体上传后的等待健壮性

**Objective:** `_upload_image_to_article_body` 中 `set_input_files` 后固定等 5 秒，改为等待图片出现在编辑器的 DOM 中。

**Files:**
- Modify: `src/wechat_publisher.py:372-374` — 增强上传后的等待

**Step 1: 添加图片加载确认**

```python
await page.locator('input[type="file"]').first.set_input_files(image_path)
logger.info("Image file set on body file input")

# Wait for the uploaded image to appear in the editor body
try:
    # Wait for image to appear in editor's content area
    await page.wait_for_function(
        """() => {
            const imgs = document.querySelectorAll('.rich_media_area_extra img, .rich_media_content img');
            for (const img of imgs) {
                if (img.complete && img.naturalWidth > 0) return true;
            }
            // Also check the image count increased
            return false;
        }""",
        timeout=15000,
    )
    logger.info("Uploaded image confirmed visible in editor body")
    await page.wait_for_timeout(2000)  # extra settle time
except Exception as e:
    logger.warning("Uploaded image not confirmed in editor body: %s", e)
    await page.wait_for_timeout(5000)  # fallback to blind wait
```

---

### Task 3: 日志改善 — 将关键调试日志提到 INFO 级别

**Objective:** 在修复问题后，确保裁剪等待流程的日志在默认 INFO 级别可见，方便下次排查。

**Files:**
- Modify: `src/wechat_publisher.py` — 新增日志行

**Step 1: 添加关键日志**

在 `_set_cover_from_body` 的各关键阶段添加 `logger.info()`：
- "等待编辑封面弹窗裁剪预览..."
- "裁剪预览已完成，查找确认按钮..."
- "确认按钮点击成功（位于裁剪弹窗内）"

---

### 测试策略

本次修改不改变功能逻辑，只增加等待健壮性。验证方式：
1. 运行存量单元测试：`pytest tests/ -v` — 应全部通过
2. **环境（Docker）内 E2E 测试**：无法在无微信登录态下自动化验证，需在 Docker 中实际发布确认草稿箱有封面

```bash
cd /home/yangkun/.hermes/workspace-dev/wechat_publish

# 单元测试
pytest tests/ -v

# Docker E2E 测试（需登录态）
docker compose run --rm wechat-publisher python3 /app/scripts/publish.py
```

---

## 依赖关系

```
Task 1 (裁剪等待) ──→ 核心修复
Task 2 (上传确认) ──→ 增强健壮性
Task 3 (日志改善) ──→ 辅助调试
```

Task 3 可嵌入 Task 1 中一并完成，无需独立执行。
Task 2 是可选优化，若不想改变已有稳定逻辑可跳过。

---

## 回退方案

如果新增的主动等待逻辑导致问题（如选择器不匹配），现有 `wait_for_timeout(3000)` 仍然保留作为 fallback。代码结构保证：

```python
try:
    # 新逻辑：主动等待裁剪
    ...
except Exception:
    logger.warning("Active wait failed, falling back to blind wait")
    await page.wait_for_timeout(3000)  # existing fallback
```
