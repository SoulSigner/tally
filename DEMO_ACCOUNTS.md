# Tally 演示账号

> 仅用于本地合成数据与作品演示。密码是开发默认值，生产环境不得使用。

| 邮箱 | 密码 | 租户 | 角色 | 用途 |
|---|---|---|---|---|
| `analyst@acme.test` | `tally-demo-2026` | `acme-retail` | analyst | 主演示账号：发起对账、看报告/证据 |
| `admin@acme.test` | `tally-demo-2026` | `acme-retail` | admin | 审计、评测、运维指标 |
| `analyst@globex.test` | `tally-demo-2026` | `globex-demo` | analyst | 第二租户：验证跨租户隔离 |

## 说明

- 账号只存在于本地 `platform.users`，随 seed 数据重置。
- 登录时选择与账号匹配的角色：分析师账号选“分析师”，管理员账号选“管理员”；
  角色不匹配会返回统一 401。
- 租户和角色来自用户表与 JWT，请求体不能指定。
- 自助注册默认创建到 `acme-retail`，角色为 `analyst`。
- 生产环境必须替换密码哈希、JWT secret、数据库凭据和 DeepSeek key。
