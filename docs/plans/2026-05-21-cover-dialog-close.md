# WeChat 封面修复计划 — 弹窗未关闭导致封面不保存

> **问题:** 草稿箱中封面图不显示。测试时编辑器右侧面板显示封面预览，但保存草稿后封面丢失。

**根因分析（Zhipu Vision 诊断确认）：**
- `_set_cover_from_body()` 点击"下一步"后封面在编辑器中设置成功（右侧面板显示预览+✅）
- 但"选择图片"弹窗保持打开状态，未关闭
- 代码继续执行"保存为草稿"时，弹窗中的封面变更未被提交到表单状态
- 结果：草稿保存成功但没有封面

**修复方案：**
在 `_set_cover_from_body()` 成功设置封面后，关闭弹窗再返回。这样封面变更已被提交，后续保存草稿时能正确持久化。

---

### Task 1: 在封面设置成功后关闭弹窗

**Objective:** `_set_cover_from_body()` 在确认封面已设置后，关闭"选择图片"弹窗再返回。

**Files:**
- Modify: `src/wechat_publisher.py` — `_set_cover_from_body` 函数尾部

**改动逻辑：**
封面设置成功后（`cover_set=True`）：
1. 尝试点击"取消"按钮关闭"选择图片"弹窗
2. 如果"取消"找不到，尝试按 Escape 键
3. 等待弹窗关闭
4. 再次验证封面是否还在（确保关闭弹窗没有撤销封面设置）
5. 最后返回

**代码：**
```python
# Step 6: Close the dialog if still open, so the cover change gets committed
if cover_set:
    logger.info("封面已设置，关闭弹窗以提交变更...")
    dialog_closed = False
    
    # Try clicking 取消 button
    for cancel_text in ["取消", "关闭"]:
        try:
            cancel_btn = page.locator(f"button:has-text('{cancel_text}')").first
            if await cancel_btn.count() > 0 and await cancel_btn.is_visible():
                await cancel_btn.click(timeout=3000)
                logger.info("Clicked cancel/dialog-close: %s", cancel_text)
                dialog_closed = True
                break
        except Exception:
            pass
    
    if not dialog_closed:
        # Try Escape key
        try:
            await page.keyboard.press("Escape")
            logger.info("Pressed Escape to close dialog")
            dialog_closed = True
        except Exception:
            pass
    
    await page.wait_for_timeout(2000)
    
    # Re-verify cover is still set after closing dialog
    cover_still_set = await page.evaluate(
        """() => {
            const ca = document.querySelector('.setting-group__cover_primary, .js_cover_preview_area');
            if (!ca) return false;
            return ca.querySelector('img') !== null ||
                (ca.style.backgroundImage && ca.style.backgroundImage !== 'none');
        }"""
    )
    if cover_still_set:
        logger.info("Cover still present after closing dialog")
    else:
        logger.warning("Cover lost after closing dialog - will retry")
        cover_set = False  # Will be caught by the outer main flow fallback
```

---

### Task 2: 发布主流程中保存草稿前确保弹窗已关闭

**Objective:** 在 publish 函数的 Step 6（保存草稿）前，增加弹窗关闭兜底。

**Files:**
- Modify: `src/wechat_publisher.py` — `publish` 函数 Step 5 → Step 6 之间

**改动逻辑：**
在 `_set_cover_from_body()` 完成后、保存草稿前，增加一段兜底代码，确保没有任何弹窗遮挡，然后再点"保存为草稿"。

```python
# Before Step 6: ensure no dialog is blocking
logger.info("确保弹窗已关闭，准备保存草稿...")
try:
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(1000)
except Exception:
    pass

# Step 6: Save draft
...
```

---

### Task 3: 运行测试验证

**Objective:** 在 Docker 中运行完整发布流程，用 Zhipu Vision 分析新截图，确认弹窗已关闭且封面被持久化。

**Files:**
- 无代码修改

**验证步骤：**
1. 构建 Docker 镜像
2. 运行 `wechat_qingyan_publish.py`
3. 检查日志中"弹窗已关闭"确认信息
4. 用 Zhipu Vision 分析 `cover_set_success` 截图 — 确认没有弹窗遮挡
5. 用户去草稿箱目视验证封面

---

### Task 4: 运行质量门禁 + 生成交接单

**Objective:** 完成完整管线。

**验证：**
- `pytest tests/ -v` → 74 passed
- `ruff check .` → 0 errors
- 覆盖率基线 → 不下降
- 生成 review 交接单 JSON
- 飞书通知
