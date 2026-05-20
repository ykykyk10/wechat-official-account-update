# wechat_publish 审查裁决

> **项目**: wechat_publish | **分支**: devlop-2026-05-16-1316

## 审查结论: **REJECTED — 拒绝合入**

| 检查项 | 状态 | 说明 |
|--------|------|------|
| 🔒 安全扫描 | ❌ FAIL | `batch_qingyan_drafts.py` 仍硬编码真实 QQ 邮箱地址 |
| 🧪 测试门禁 | ⏭️ 跳过 | 项目中无测试文件 |
| 📐 Lint/质量 | ✅ PASS | Ruff 检查全部通过 |
| 🔍 独立审阅 | ❌ RESOLVED | 发现 1 安全 + 1 逻辑错误 + 5 建议 |
| 🧹 交付物完整 | ✅ OK | 核心模块完整，入口可用 |

---

## 上次审查修复情况

### ✅ 已修复
| 问题 | 状态 |
|------|------|
| `scripts/cover_generator.py` 冗余代码 | ✅ 已重构为 19 行兼容包装器 |
| `batch_qingyan_drafts.py` 硬编码 QQ 授权码 | ✅ 已替换为 `***` 占位符 |
| `wechat_auth_capture.py` 裸 `except:` | ✅ 已改为 `except Exception:` |
| `docker-compose.yml` 缺少 `./src` 挂载 | ✅ 已添加 |
| Dockerfile 缺少中文字体 | ✅ 已添加 `fonts-noto-cjk-extra` |

### ❌ 未修复
| 问题 | 严重度 | 说明 |
|------|--------|------|
| `batch_qingyan_drafts.py:28` 硬编码邮箱 | 🔴 关键 | `EMAIL_ACCOUNT = "839766330@qq.com"` — 仍在源码中 |
| `wechat_auth_capture.py` 路径指向旧目录 | 🟡 中 | fallback 走 `~/.hermes/workspace/wechat_publish` 而非 `-dev` |
| README.md/README.en.md 内容过时 | 🟡 中 | 仍引用 `~/claude_workspace/wechat_publish` |
| `.dockerignore` 无效 | 🟡 中 | 在根目录，但 build context 是 `./docker` |
| `beautifulsoup4` 未使用 | 🔵 低 | Dockerfile 安装但代码中无任何 import |
| 无测试覆盖 | 🔵 低 | 零测试文件 |
| `batch_qingyan_drafts.py` IMAP 逻辑重复 | 🔵 低 | 与 `email_extractor.py` 重复 |

---

## 🔴 安全 — FAIL

**1. `scripts/batch_qingyan_drafts.py` 第 28 行：硬编码邮箱地址**

```python
EMAIL_ACCOUNT = "839766330@qq.com"       # ← 真实 QQ 邮箱未删除
EMAIL_PASSWORD="***"                      # ← 密码已改为占位符 ✅
```

上次审查指出邮箱和密码均为硬编码。密码已修复，但**邮箱地址仍留在源码中**。虽然邮箱地址不算高敏感度凭据，但说明该脚本尚未完全迁移到 `config.json` 配置模式。

---

## 🟡 逻辑错误 — FAIL

**1. `scripts/wechat_auth_capture.py` 第 15-16 行：路径指向错误的工作区**

```python
if os.path.isdir("/app/scripts"):
    BASE_DIR = "/app"
else:
    BASE_DIR = os.path.expanduser("~/.hermes/workspace/wechat_publish")  # ← 错误
```

当前开发目录是 `~/.hermes/workspace-dev/wechat_publish`，但 fallback 指向了非 `-dev` 的旧目录。在宿主机直接运行时，认证数据会被读写到错误位置，导致登录状态不一致。

---

## 建议（非阻塞）

1. **`batch_qingyan_drafts.py` IMAP 逻辑重复** — `fetch_email()` 与 `src/email_extractor.py` 中的提取逻辑高度相似，应复用
2. **Dockerfile 清理** — `beautifulsoup4` 已无任何代码引入，应移除
3. **`.dockerignore` 清理** — 要么移到 `docker/.dockerignore`，要么确认 build context 应改为 `.` 并修正路径
4. **README 更新** — 两个 README 文件需要重写以反映新 `src/` 架构
5. **测试** — `content_processor`, `email_extractor`, `cover_generator` 的核心函数适合单元测试

---

## 📋 待执行操作（按优先级）

### 🔴 必须修复（否则不合入）

1. **删除 `batch_qingyan_drafts.py` 中的硬编码邮箱地址**
   ```python
   # 改为从 config.json 读取
   from src.config import get
   EMAIL_ACCOUNT = get("EMAIL_ACCOUNT")
   EMAIL_PASSWORD = get("EMAIL_PASSWORD")
   QINGYAN_FOLDER = get("QINGYAN_FOLDER")
   ```

2. **修正 `wechat_auth_capture.py` 的 fallback 路径**
   ```python
   BASE_DIR = os.path.expanduser("~/.hermes/workspace-dev/wechat_publish")
   ```
   或更好：直接导入 `src.config` 的路径常量。

### 🟡 建议修复

3. **更新 README.md / README.en.md** — 使用新路径和新架构
4. **移除或重新定位 `.dockerignore`**
5. **Dockerfile 移除未使用的 `beautifulsoup4`**

### 🔵 后续优化

6. 添加 pytest 单元测试
7. `batch_qingyan_drafts.py` 复用 `src/email_extractor.py` 的 IMAP 逻辑
