# Cover Upload Fix Plan v2

> **For Hermes:** Follow coder-development-pipeline: notify user → wait confirmation → execute.

**Goal:** 修复封面上传失败问题 — 从正文选择流程 false positive 跳过文件上传，导致草稿箱无封面。

**Root Cause (from test 2026-05-20 17:55):**
- `_set_cover_from_body` 的裁剪弹窗等待选择器 `.cover-outer, .js_cover_outer` 不匹配微信编辑器DOM
- Fallback 盲等后 JS evaluate 找到页面上其他"确认"按钮（false positive）
- `confirm_clicked=True` → 函数返回 `True` → 文件上传 fallback 被跳过
- 封面实际未设置

**Fix Strategy:** 将"从正文选择"降级为 bonus 尝试，**始终执行文件上传主流程**。

---

### Task 1: 修改 cover 上传主流程

**Objective:** 从正文选择后不再跳过文件上传，确保文件上传始终执行。

**Files:**
- Modify: `src/wechat_publisher.py` — `_publish_with_playwright` 中的 cover 上传步骤

**Change:**
```python
# 当前代码（有 bug）：
cover_ok = await _set_cover_from_body(page)
if not cover_ok:
    logger.info("从正文选择 failed, falling back to file upload")
    await _upload_cover_to_wechat(page, cover_path)
else:
    logger.info("Cover set via '从正文选择'")

# 改为：从正文选择尝试后，始终执行文件上传
await _set_cover_from_body(page)
await _upload_cover_to_wechat(page, cover_path)
```

---

### Task 2: 修复从正文选择的确认按钮 false positive

**Objective:** 防止 JS evaluate 点到页面其他"确认"按钮。

**Files:**
- Modify: `src/wechat_publisher.py` — `_set_cover_from_body` 中的 confirm 步骤当 `cover_outer` 未找到时跳过 locator 和 JS evaluate

**Change:**
如果 `cover_outer` 是 `None`（弹窗未找到），跳过 Playwright locator 和 JS evaluate 的 confirm 按钮查找，直接 `return False`。避免 false positive。

---

### Task 3: 添加封面设置后的验证日志

**Objective:** 在 `_upload_cover_to_wechat` 的各策略成功后打印更有区分度的日志，方便判断哪个策略生效。

**Files:**
- Modify: `src/wechat_publisher.py`

---

### 测试策略

1. `pytest tests/ -v` — 全部通过
2. Docker 发布测试 — 运行 `publish.py`，发布后检查草稿箱是否有封面
3. 用户登录 mp.weixin.qq.com 查看草稿箱确认
