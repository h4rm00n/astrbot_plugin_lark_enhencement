# astrbot-lark

飞书云文档插件 for AstrBot

## 功能特性

- 飞书云文档API调用
- 文档创建、读取、追加
- 调用飞书 Open API

## 安装

将插件文件夹复制到 AstrBot 的插件目录即可。

## 配置

在 AstrBot 后台配置以下参数：

| 参数 | 说明 |
|------|------|
| app_id | 飞书应用 App ID |
| app_secret | 飞书应用 App Secret |

## 获取飞书配置

1. 访问 [飞书开放平台](https://open.feishu.cn/)
2. 创建应用并获取 App ID 和 App Secret
3. 配置应用的权限（云文档相关权限）
4. 发布应用

## 使用

配置完成后，使用 `/lark_test` 命令测试插件是否正常工作。

## 许可证

MIT