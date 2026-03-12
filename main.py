"""
astrbot-lark 飞书云文档插件
提供飞书云文档 API 调用等功能
"""
import asyncio
import json
from typing import Optional

from astrbot.api.event import filter as event_filter
from astrbot.api.event import AstrMessageEvent
from astrbot.api.all import Context, Star, register, AstrBotConfig, logger
from astrbot.core.message.message_event_result import MessageChain
from astrbot.api.message_components import Plain


@register("astrbot-lark", "你的名字", "飞书云文档 API 调用", "1.0.0")
class LarkPlugin(Star):
    """飞书云文档插件"""
    
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config or {}
        
        # 飞书配置
        self.app_id = self.config.get("app_id", "")
        self.app_secret = self.config.get("app_secret", "")
        
        # 缓存
        self.access_token: Optional[str] = None
        self.token_expires_at: float = 0
        
        logger.info("飞书云文档插件已加载")
    
    async def get_access_token(self) -> Optional[str]:
        """获取飞书 access_token"""
        import time
        
        # 检查缓存的 token 是否有效
        if self.access_token and time.time() < self.token_expires_at:
            return self.access_token
        
        if not self.app_id or not self.app_secret:
            logger.warning("飞书 app_id 或 app_secret 未配置")
            return None
        
        try:
            import aiohttp
            url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
            payload = {
                "app_id": self.app_id,
                "app_secret": self.app_secret
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload) as resp:
                    data = await resp.json()
                    
                    if data.get("code") == 0:
                        self.access_token = data.get("tenant_access_token")
                        # 提前 5 分钟过期
                        self.token_expires_at = time.time() + data.get("expire", 7200) - 300
                        return self.access_token
                    else:
                        logger.error(f"获取飞书 token 失败：{data}")
                        return None
        except Exception as e:
            logger.error(f"获取飞书 token 异常：{e}")
            return None
    
    async def _request(self, method: str, url: str, **kwargs) -> dict:
        """发送飞书 API 请求"""
        token = await self.get_access_token()
        if not token:
            return {"error": "未获取到 access_token"}
        
        headers = kwargs.get("headers", {})
        headers["Authorization"] = f"Bearer {token}"
        headers["Content-Type"] = "application/json"
        kwargs["headers"] = headers
        
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.request(method, url, **kwargs) as resp:
                    return await resp.json()
        except Exception as e:
            logger.error(f"飞书 API 请求异常：{e}")
            return {"error": str(e)}

    @event_filter.llm_tool(name="lark_get_document_content")
    async def get_document_content(self, event: AstrMessageEvent, document_id: str):
        '''获取飞书云文档的内容。

        Args:
            document_id(string): 云文档的 ID，通常在文档链接中
        '''
        # 使用 raw_content API 直接获取纯文本内容
        url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/raw_content"
        result = await self._request("GET", url)

        if result.get("code") == 0:
            content_text = result.get("data", {}).get("content", "")
            return f"文档内容获取成功：\n{content_text[:2000]}" if content_text else "文档内容为空"
        else:
            return f"获取文档失败：{result.get('msg', '未知错误')}"

    @event_filter.llm_tool(name="lark_create_document")
    async def create_document(self, event: AstrMessageEvent, title: str, content: str = ""):
        '''创建一个新的飞书云文档。

        Args:
            title(string): 文档标题
            content(string, optional): 文档初始内容（可选）
        '''
        url = "https://open.feishu.cn/open-apis/docx/v1/documents"
        payload = {
            "title": title,
            "document": {
                "title": title
            }
        }

        result = await self._request("POST", url, json=payload)

        if result.get("code") == 0:
            data = result.get("data", {})
            document_id = data.get("document", {}).get("document_id")

            # 如果有初始内容，创建文本块
            if content and document_id:
                # 先获取文档结构，找到 Page block ID
                get_url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/blocks"
                get_result = await self._request("GET", get_url)
                
                page_block_id = document_id  # 默认使用 document_id
                if get_result.get("code") == 0:
                    items = get_result.get("data", {}).get("items", [])
                    for item in items:
                        if item.get("type") == "page":
                            page_block_id = item.get("block_id", document_id)
                            break
                
                block_url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/blocks/{page_block_id}/children"
                block_payload = {
                    "children": [
                        {
                            "type": "text",
                            "text": {
                                "elements": [
                                    {
                                        "type": "text_run",
                                        "text_run": {
                                            "content": content
                                        }
                                    }
                                ]
                            }
                        }
                    ],
                    "index": -1  # 添加到末尾
                }
                block_result = await self._request("POST", block_url, json=block_payload)
                if block_result.get("code") != 0:
                    return f"文档创建成功，但添加内容失败：{block_result.get('msg', '未知错误')}"

            doc_url = f"https://feishu.cn/doc/{document_id}"
            return f"文档创建成功！\n标题：{title}\n链接：{doc_url}"
        else:
            return f"创建文档失败：{result.get('msg', '未知错误')}"

    @event_filter.llm_tool(name="lark_list_documents")
    async def list_documents(self, event: AstrMessageEvent, folder_token: str = "", page_size: int = 20):
        '''获取指定文件夹下的文件列表。

        Args:
            folder_token(string, optional): 文件夹的 token，不填则列出根目录。注意：需要获取文件夹 token 才能列出其中的文件
            page_size(int, optional): 每页数量，默认 20，最大 50
        '''
        # 使用 Drive API 列出文件夹内容
        url = "https://open.feishu.cn/open-apis/drive/v1/files"
        params = {
            "page_size": min(page_size, 50)
        }
        # 如果提供了 folder_token，添加到参数中
        if folder_token:
            params["parent_token"] = folder_token

        result = await self._request("GET", url, params=params)

        if result.get("code") == 0:
            items = result.get("data", {}).get("items", [])
            if not items:
                return "暂无文件"

            file_list = []
            for item in items:
                name = item.get("name", "无标题")
                file_type = item.get("type", "")
                # 修复：Drive API 返回的是 obj_token 而不是 token
                token = item.get("obj_token", item.get("token", ""))
                url_link = item.get("url", "")

                if file_type == "folder":
                    file_list.append(f"📁 [{name}] (文件夹，token: {token})")
                elif file_type == "docx":
                    file_list.append(f"📄 [{name}]({url_link}) - 飞书文档")
                elif file_type == "sheet":
                    file_list.append(f"📊 [{name}]({url_link}) - 电子表格")
                elif file_type == "bitable":
                    file_list.append(f"📋 [{name}]({url_link}) - 多维表格")
                elif file_type == "mindnote":
                    file_list.append(f"🧠 [{name}]({url_link}) - 思维导图")
                else:
                    file_list.append(f"📎 [{name}]({url_link}) - {file_type}")

            return f"文件列表（共{len(items)}项）：\n" + "\n".join(file_list)
        else:
            return f"获取文件列表失败：{result.get('msg', '未知错误')}"

    @event_filter.llm_tool(name="lark_append_document_content")
    async def append_document_content(self, event: AstrMessageEvent, document_id: str, content: str):
        '''向飞书云文档追加内容（添加到文档末尾）。

        Args:
            document_id(string): 云文档的 ID
            content(string): 要追加的内容
        '''
        # 先获取文档结构，找到 Page 块
        get_url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/blocks"
        get_result = await self._request("GET", get_url)

        if get_result.get("code") != 0:
            return f"获取文档失败：{get_result.get('msg', '未知错误')}"

        # 获取 Page 块 ID (通常是第一个类型为 page 的块)
        items = get_result.get("data", {}).get("items", [])
        page_block_id = document_id  # 默认使用 document_id 作为 page 块 ID

        for item in items:
            if item.get("type") == "page":
                page_block_id = item.get("block_id", document_id)
                break

        # 追加内容到 Page 块
        create_url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/blocks/{page_block_id}/children"
        payload = {
            "children": [
                {
                    "type": "text",
                    "text": {
                        "elements": [
                            {
                                "type": "text_run",
                                "text_run": {
                                    "content": content
                                }
                            }
                        ]
                    }
                }
            ],
            "index": -1  # 添加到末尾
        }

        result = await self._request("POST", create_url, json=payload)

        if result.get("code") == 0:
            return "内容追加成功！"
        else:
            return f"追加内容失败：{result.get('msg', '未知错误')}"

    @event_filter.command("lark_test")
    async def test_command(self, event: AstrMessageEvent):
        """测试命令"""
        await event.send(MessageChain().message("飞书云文档插件正在运行中~"))
    
    async def terminate(self):
        """插件卸载时的清理"""
        logger.info("飞书云文档插件已卸载")
