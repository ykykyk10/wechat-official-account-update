# 封面修复计划 — 从正文上传再设封面

> **For Hermes:** 用 Claude Code CLI 修改 `_publish_with_playwright` 主流程。

**目标：** 将直接上传封面的策略改为「先上传封面图到正文 → 再从正文选择设封面」

**问题：** 当前 `_publish_with_playwright()` 调用 `_upload_cover_to_wechat()` 直接上传封面，但用户在草稿箱中看不到封面图。直接上传方式不可靠。

**方案：** 已有 `_upload_image_to_body()` 和 `_set_cover_from_body()` 两个函数，只需在主流程中替换调用。

---

### Task 1: 修改 Step 5 主流程

**Objective:** 替换直接上传为正文上传→从正文选择的两步流程

**Files:**
- Modify: `src/wechat_publisher.py:231-254`

**修改内容：**

将当前（231-254行）：

```python
            # ── Step 5: Upload cover image (direct upload, skip body-cover flow) ──
            #
            # Strategy: Direct cover upload via the WeChat editor's cover settings.
            # We do NOT use the "从正文选择" dialog approach because:
            #   - The dialog state is tightly coupled to the cover commit
            #   - Closing the dialog (any method) reverts the cover selection
            #   - Direct file upload is more reliable
            logger.info("[Step 5/6] Uploading cover image...")
            if cover_path:
                # First ensure no stray dialogs are open
                try:
                    await page.keyboard.press("Escape")
                    await page.wait_for_timeout(1000)
                except Exception:
                    pass

                # Try direct cover upload
                cover_ok = await _upload_cover_to_wechat(page, cover_path)
                if cover_ok:
                    logger.info("Cover uploaded successfully!")
                else:
                    logger.warning("Direct cover upload failed, article will save without cover")
            else:
                logger.warning("No cover to upload, skipping")
```

替换为：

```python
            # ── Step 5: Upload cover image via body → cover-from-body flow ──
            #
            # Flow:
            #   1. Upload cover image into editor body (正文) via toolbar 图片 → 本地上传
            #   2. Click cover settings → "从正文选择" → pick image → set as cover
            logger.info("[Step 5/6] Setting cover image via body upload...")
            if cover_path:
                # Step 5a: Upload image to editor body
                body_ok = await _upload_image_to_body(page, cover_path)
                if body_ok:
                    logger.info("Image uploaded to body, now setting cover from body...")
                    # Step 5b: Set cover from body images
                    cover_ok = await _set_cover_from_body(page)
                    if cover_ok:
                        logger.info("Cover set successfully via body upload + cover-from-body!")
                    else:
                        logger.warning("Cover-from-body selection failed, article will save without cover")
                else:
                    logger.warning("Body image upload failed, skipping cover")
            else:
                logger.warning("No cover to upload, skipping")
```

**检验方式：** 运行 E2E 发布测试，在草稿箱中验证封面图是否存在。

### Task 2: 更新测试（如适用）

**Objective:** 如果有现有测试，确认测试不因函数签名变化而破坏。本次修改不改变任何函数的签名，只改变主流程中的调用顺序，所以已有测试不受影响。

---

## 回退方案

如果正文上传→从正文选择流程仍然不生效，可回退到直接上传方式。回退步骤：把 Task 1 的替换反向操作即可，代码无其他依赖。
