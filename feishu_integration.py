#!/usr/bin/env python3
"""
飞书集成模块 - 增强版
支持多维表格（知识库）读写和飞书文档（日报）写入
"""

import os
import json
import time
import requests
from datetime import datetime
from typing import List, Dict, Any, Optional
import lark_oapi as lark
from lark_oapi.api.bitable.v1 import *
from lark_oapi.api.docx.v1 import *


def _retry(fn, max_retries=3, delay=2, backoff=2):
    """通用重试：遇到网络异常时自动重试"""
    last_err = None
    for attempt in range(max_retries):
        try:
            return fn()
        except (requests.ConnectionError, requests.Timeout, ConnectionResetError, OSError) as e:
            last_err = e
            if attempt < max_retries - 1:
                wait = delay * (backoff ** attempt)
                print(f"  [RETRY] 网络异常，{wait}s 后重试 ({attempt+1}/{max_retries}): {e}")
                time.sleep(wait)
    raise last_err


class FeishuIntegration:
    """飞书集成类 - 支持多维表格和文档操作"""

    def __init__(self, app_id: str = None, app_secret: str = None):
        """
        初始化飞书客户端

        Args:
            app_id: 飞书应用 App ID
            app_secret: 飞书应用 App Secret
        """
        self.app_id = app_id or os.getenv("FEISHU_APP_ID")
        self.app_secret = app_secret or os.getenv("FEISHU_APP_SECRET")

        if not self.app_id or not self.app_secret:
            raise ValueError(
                "飞书应用凭证未设置！请设置环境变量 FEISHU_APP_ID 和 FEISHU_APP_SECRET"
            )

        # 初始化飞书客户端
        self.client = lark.Client.builder() \
            .app_id(self.app_id) \
            .app_secret(self.app_secret) \
            .build()

    # ==================== 多维表格（Bitable）操作 ====================

    def parse_bitable_url(self, url: str) -> Dict[str, str]:
        """
        解析飞书多维表格 URL

        Args:
            url: 飞书多维表格 URL

        Returns:
            包含 app_token 和 table_id 的字典
        """
        app_token = url.split('/base/')[-1].split('?')[0]
        table_id = None
        if 'table=' in url:
            table_id = url.split('table=')[-1].split('&')[0]

        return {
            "app_token": app_token,
            "table_id": table_id
        }

    def read_bitable_records(self, bitable_url: str, page_size: int = 500) -> List[Dict[str, Any]]:
        """
        读取多维表格中的所有记录

        Args:
            bitable_url: 多维表格 URL
            page_size: 每页记录数

        Returns:
            记录列表
        """
        params = self.parse_bitable_url(bitable_url)
        app_token = params["app_token"]
        table_id = params["table_id"]

        print(f"正在读取多维表格...")
        print(f"  App Token: {app_token}")
        print(f"  Table ID: {table_id}")

        all_records = []
        page_token = None

        try:
            while True:
                request_builder = ListAppTableRecordRequest.builder() \
                    .app_token(app_token) \
                    .table_id(table_id) \
                    .page_size(page_size)

                if page_token:
                    request_builder = request_builder.page_token(page_token)

                list_request = request_builder.build()
                response = self.client.bitable.v1.app_table_record.list(list_request)

                if not response.success():
                    print(f"[FAIL] 读取失败: {response.msg} (code: {response.code})")
                    return all_records

                if response.data.items:
                    for item in response.data.items:
                        record = {
                            "record_id": item.record_id,
                            "fields": item.fields if hasattr(item, 'fields') else {}
                        }
                        all_records.append(record)

                # 检查是否还有更多数据
                if response.data.has_more:
                    page_token = response.data.page_token
                else:
                    break

            print(f"[OK] 成功读取 {len(all_records)} 条记录")
            return all_records

        except Exception as e:
            print(f"[FAIL] 读取多维表格失败: {str(e)}")
            return all_records

    def write_bitable_record(self, bitable_url: str, fields: Dict[str, Any]) -> Optional[str]:
        """
        向多维表格添加一条记录

        Args:
            bitable_url: 多维表格 URL
            fields: 字段数据

        Returns:
            记录ID，失败返回None
        """
        params = self.parse_bitable_url(bitable_url)
        app_token = params["app_token"]
        table_id = params["table_id"]

        try:
            request = CreateAppTableRecordRequest.builder() \
                .app_token(app_token) \
                .table_id(table_id) \
                .request_body(AppTableRecord.builder()
                              .fields(fields)
                              .build()) \
                .build()

            response = self.client.bitable.v1.app_table_record.create(request)

            if not response.success():
                print(f"[FAIL] 写入失败: {response.msg}")
                return None

            return response.data.record.record_id

        except Exception as e:
            print(f"[FAIL] 写入多维表格失败: {str(e)}")
            return None

    def batch_write_bitable_records(self, bitable_url: str, records_fields: List[Dict[str, Any]]) -> int:
        """
        批量写入多维表格记录

        Args:
            bitable_url: 多维表格 URL
            records_fields: 记录字段列表

        Returns:
            成功写入的记录数
        """
        success_count = 0

        for idx, fields in enumerate(records_fields, 1):
            record_id = self.write_bitable_record(bitable_url, fields)
            if record_id:
                success_count += 1
                print(f"[OK] [{idx}/{len(records_fields)}] 写入成功")
            else:
                print(f"[FAIL] [{idx}/{len(records_fields)}] 写入失败")

            # 避免请求过快
            time.sleep(0.1)

        return success_count

    # ==================== 知识库操作 ====================

    def read_knowledge_base(self, kb_url: str) -> List[Dict[str, Any]]:
        """
        读取知识库（多维表格）

        Args:
            kb_url: 知识库多维表格 URL

        Returns:
            知识库记录列表
        """
        records = self.read_bitable_records(kb_url)

        # 转换为标准格式
        # 实际字段名：
        # - "关键问题 (Question)" -> topic
        # - "事实与说明 (Description & Facts)" -> judgment
        # - "回答 (Answer)" -> answer
        # - "更改日期" -> date (时间戳格式)
        judgments = []
        for record in records:
            fields = record.get("fields", {})

            # 尝试多种可能的字段名
            topic = (fields.get("关键问题 (Question)") or
                     fields.get("关键问题") or
                     fields.get("话题") or
                     fields.get("topic", ""))

            judgment_text = (fields.get("事实与说明 (Description & Facts)") or
                            fields.get("事实与说明") or
                            fields.get("核心判断/信息") or
                            fields.get("judgment", ""))

            answer = (fields.get("回答 (Answer)") or
                     fields.get("回答") or
                     fields.get("answer", ""))

            # 处理日期（可能是时间戳）
            date_value = fields.get("更改日期", fields.get("date", ""))
            if isinstance(date_value, (int, float)):
                # 时间戳转换为日期字符串
                try:
                    date_value = datetime.fromtimestamp(date_value / 1000).strftime("%Y-%m-%d")
                except:
                    date_value = str(date_value)

            judgment = {
                "topic": topic,
                "judgment": judgment_text,
                "answer": answer,
                "date": date_value,
                "reason": fields.get("说明", fields.get("reason", ""))
            }
            # 过滤空记录
            if judgment["topic"] or judgment["judgment"]:
                judgments.append(judgment)

        return judgments

    def update_knowledge_base(self, kb_url: str, updates: List[Dict[str, Any]]) -> int:
        """
        更新知识库（添加新判断）

        Args:
            kb_url: 知识库多维表格 URL
            updates: 要添加的判断列表

        Returns:
            成功写入的记录数
        """
        print(f"\n正在更新知识库，共 {len(updates)} 条更新...")

        # 使用实际的字段名
        records_fields = []
        for update in updates:
            # 将日期转换为时间戳（毫秒）
            date_str = update.get("date", datetime.now().strftime("%Y-%m-%d"))
            try:
                date_obj = datetime.strptime(date_str, "%Y-%m-%d")
                date_timestamp = int(date_obj.timestamp() * 1000)
            except:
                date_timestamp = int(datetime.now().timestamp() * 1000)

            fields = {
                "关键问题 (Question)": update.get("topic", ""),
                "事实与说明 (Description & Facts)": update.get("judgment", ""),
                "回答 (Answer)": update.get("answer", update.get("topic", "")),  # 如果没有answer，用topic
                "更改日期": date_timestamp
            }
            records_fields.append(fields)

        success_count = self.batch_write_bitable_records(kb_url, records_fields)
        print(f"[OK] 知识库更新完成，成功 {success_count}/{len(updates)} 条")

        return success_count

    # ==================== 飞书文档（Docx）操作 ====================

    def parse_docx_url(self, url: str) -> str:
        """
        解析飞书文档 URL，提取 document_id。
        同时兼容普通云文档 `/docx/{document_id}` 与知识库节点 `/wiki/{node_token}`。
        """
        if '/docx/' in url:
            return url.split('/docx/')[-1].split('?')[0].split('#')[0]
        if '/wiki/' in url:
            node_token = url.split('/wiki/')[-1].split('?')[0].split('#')[0]
            if not hasattr(self, '_wiki_doc_cache'):
                self._wiki_doc_cache = {}
            if node_token in self._wiki_doc_cache:
                return self._wiki_doc_cache[node_token]
            token = self.get_tenant_token()
            if token:
                try:
                    resp = requests.get(
                        "https://open.feishu.cn/open-apis/wiki/v2/spaces/get_node",
                        headers={"Authorization": f"Bearer {token}"},
                        params={"token": node_token},
                        timeout=15,
                    )
                    data = resp.json()
                    obj_token = (data.get("data") or {}).get("node", {}).get("obj_token")
                    if obj_token:
                        self._wiki_doc_cache[node_token] = obj_token
                        return obj_token
                    print(f"[WARN] 解析飞书知识库节点失败 (code={data.get('code')}): {data.get('msg')}")
                except Exception as e:
                    print(f"[WARN] 解析飞书知识库节点异常: {e}")
            return node_token
        return url

    def get_document_info(self, docx_url: str) -> Dict[str, Any]:
        """
        获取文档信息

        Args:
            docx_url: 飞书文档 URL

        Returns:
            文档信息
        """
        document_id = self.parse_docx_url(docx_url)

        try:
            request = GetDocumentRequest.builder() \
                .document_id(document_id) \
                .build()

            response = self.client.docx.v1.document.get(request)

            if not response.success():
                print(f"[FAIL] 获取文档信息失败: {response.msg}")
                return {}

            doc = response.data.document
            return {
                "document_id": doc.document_id,
                "title": doc.title,
                "revision_id": doc.revision_id
            }

        except Exception as e:
            print(f"[FAIL] 获取文档信息失败: {str(e)}")
            return {}

    def get_document_blocks(self, docx_url: str) -> List[Dict[str, Any]]:
        """
        获取文档的所有块

        Args:
            docx_url: 飞书文档 URL

        Returns:
            文档块列表
        """
        document_id = self.parse_docx_url(docx_url)

        try:
            request = ListDocumentBlockRequest.builder() \
                .document_id(document_id) \
                .page_size(500) \
                .build()

            response = self.client.docx.v1.document_block.list(request)

            if not response.success():
                print(f"[FAIL] 获取文档块失败: {response.msg}")
                return []

            blocks = []
            if response.data.items:
                for item in response.data.items:
                    blocks.append({
                        "block_id": item.block_id,
                        "block_type": item.block_type,
                        "parent_id": item.parent_id
                    })

            return blocks

        except Exception as e:
            print(f"[FAIL] 获取文档块失败: {str(e)}")
            return []

    def get_tenant_token(self) -> Optional[str]:
        """获取 tenant_access_token（带重试）"""
        def _do():
            token_url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
            token_resp = requests.post(token_url, json={
                "app_id": self.app_id,
                "app_secret": self.app_secret
            }, timeout=15)
            return token_resp.json().get("tenant_access_token")
        try:
            return _retry(_do, max_retries=3, delay=2)
        except Exception as e:
            print(f"[FAIL] 获取 tenant_access_token 失败: {str(e)}")
            return None

    def create_rich_block(self, docx_url: str, block_type: int, elements: List[Dict],
                          parent_block_id: str = None, index: int = -1) -> Optional[str]:
        """
        创建富文本块（支持加粗、超链接等样式）

        Args:
            docx_url: 飞书文档 URL
            block_type: 块类型 (2=文本, 12=无序列表项, 3=标题1, 4=标题2, 5=标题3, 17=引用)
            elements: 文本元素列表，每个元素格式如：
                - 普通文本: {"text": "内容"}
                - 加粗文本: {"text": "内容", "bold": True}
                - 超链接: {"text": "显示文字", "link": "https://..."}
                - 加粗超链接: {"text": "显示文字", "link": "https://...", "bold": True}
            parent_block_id: 父块ID
            index: 插入位置

        Returns:
            新块ID
        """
        document_id = self.parse_docx_url(docx_url)
        if not parent_block_id:
            parent_block_id = document_id

        token = self.get_tenant_token()
        if not token:
            return None

        try:
            # 构建 text_run 元素
            text_elements = []
            for elem in elements:
                text_run = {"content": elem.get("text", "")}

                # 添加样式
                text_style = {}
                if elem.get("bold"):
                    text_style["bold"] = True
                if elem.get("link"):
                    # 只有有效的 URL 才添加链接
                    link_url = elem["link"]
                    if link_url and (link_url.startswith("http://") or link_url.startswith("https://")):
                        text_style["link"] = {"url": link_url}
                if text_style:
                    text_run["text_element_style"] = text_style

                text_elements.append({"text_run": text_run})

            text_content = {"elements": text_elements}

            # 构建块数据
            block_data = {"block_type": block_type}

            if block_type == 2:  # 文本块
                block_data["text"] = text_content
            elif block_type == 12:  # 无序列表项
                block_data["bullet"] = text_content
            elif block_type == 3:  # 标题1
                block_data["heading1"] = text_content
            elif block_type == 4:  # 标题2
                block_data["heading2"] = text_content
            elif block_type == 5:  # 标题3
                block_data["heading3"] = text_content
            elif block_type == 17:  # 引用块
                block_data["quote"] = text_content
            else:
                block_data["block_type"] = 2
                block_data["text"] = text_content

            request_data = {"children": [block_data]}
            if index >= 0:
                request_data["index"] = index

            url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/blocks/{parent_block_id}/children"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

            def _do_post():
                return requests.post(url, headers=headers, json=request_data, timeout=30)

            response = _retry(_do_post, max_retries=3, delay=2)
            result = response.json()

            if result.get("code") == 0:
                children = result.get("data", {}).get("children", [])
                return children[0].get("block_id") if children else None
            else:
                print(f"[FAIL] 创建富文本块失败: {result.get('msg')} (code: {result.get('code')})")
                if result.get("code") == 1770006:
                    import json as _json
                    print(f"  Request data: {_json.dumps(request_data, ensure_ascii=False)[:200]}")
                return None

        except Exception as e:
            print(f"[FAIL] 创建富文本块失败: {str(e)}")
            return None

    def create_source_table(self, docx_url: str, sources: List[Dict[str, str]],
                           parent_block_id: str = None, index: int = -1) -> Optional[str]:
        """
        创建来源链接展示块（使用带超链接的文本）

        Args:
            docx_url: 飞书文档 URL
            sources: 来源列表，每个元素为 {"title": "标题", "url": "链接"} 或 {"标题": "...", "链接": "..."}
            parent_block_id: 父块ID
            index: 插入位置

        Returns:
            最后一个块ID，失败返回None
        """
        document_id = self.parse_docx_url(docx_url)
        if not parent_block_id:
            parent_block_id = document_id

        token = self.get_tenant_token()
        if not token:
            return None

        last_block_id = None
        current_index = index

        try:
            # 先创建"来源："标签
            self.create_rich_block(
                docx_url,
                block_type=2,  # 普通文本块
                elements=[{"text": "来源：", "bold": False}],
                parent_block_id=parent_block_id,
                index=current_index
            )
            if current_index >= 0:
                current_index += 1

            # 为每个来源创建带超链接的文本
            for src in sources:
                link = src.get("链接", src.get("url", ""))
                title = src.get("标题", src.get("title", link[:50] if link else ""))
                if not link:
                    continue

                # 创建带超链接的文本块
                result = self.create_rich_block(
                    docx_url,
                    block_type=12,  # 无序列表项
                    elements=[{"text": title, "link": link}],
                    parent_block_id=parent_block_id,
                    index=current_index
                )
                if result:
                    last_block_id = result
                    if current_index >= 0:
                        current_index += 1
                    time.sleep(0.2)

            if last_block_id:
                print(f"  [OK] 创建 {len(sources)} 个来源链接")
            return last_block_id

        except Exception as e:
            print(f"  [WARN] 来源创建失败: {str(e)}")
            return None

    def create_source_links(self, docx_url: str, sources: List[Dict[str, str]],
                           parent_block_id: str = None, index: int = -1) -> Optional[str]:
        """
        创建来源链接展示块（所有链接合并到一行，用 | 分隔）

        Args:
            docx_url: 飞书文档 URL
            sources: 来源列表，每个元素为 {"title": "标题", "url": "链接"} 或 {"标题": "...", "链接": "..."}
            parent_block_id: 父块ID
            index: 插入位置

        Returns:
            块ID，失败返回None
        """
        document_id = self.parse_docx_url(docx_url)
        if not parent_block_id:
            parent_block_id = document_id

        token = self.get_tenant_token()
        if not token:
            return None

        try:
            # 构建一行包含所有链接的元素列表
            elements = [{"text": "来源：", "bold": True}]

            for i, src in enumerate(sources):
                link = src.get("链接", src.get("url", ""))
                title = src.get("标题", src.get("title", ""))
                src_type = src.get("类型", src.get("content_type", ""))

                # 如果没有标题，使用链接的前30个字符
                if not title and link:
                    title = link[:30] + "..." if len(link) > 30 else link

                if not link:
                    continue

                # 添加分隔符（第一个链接前不加）
                if i > 0:
                    elements.append({"text": " | "})

                # 添加内容类型标记
                if src_type == "深度分析":
                    elements.append({"text": "[深度] ", "bold": True})
                elif src_type == "新闻":
                    elements.append({"text": "[新闻] "})

                # 添加带超链接的文本
                elements.append({"text": title, "link": link})

            # 一次性创建包含所有链接的文本块
            result = self.create_rich_block(
                docx_url,
                block_type=2,  # 普通文本块
                elements=elements,
                parent_block_id=parent_block_id,
                index=index
            )

            if result:
                print(f"  [OK] 创建来源链接（{len(sources)}个）")
            return result

        except Exception as e:
            print(f"  [WARN] 来源链接创建失败: {str(e)}")
            return None

    def upload_image_from_url(self, image_url: str, document_id: str = None, timeout: int = 10) -> Optional[str]:
        """
        从外部URL下载图片并上传到飞书，获取 file_token

        Args:
            image_url: 外部图片URL
            document_id: 目标文档ID（必须提供）
            timeout: 下载超时时间（秒）

        Returns:
            飞书图片的 file_token，失败返回 None
        """
        if not document_id:
            print(f"  [WARN] 未指定目标文档ID")
            return None

        try:
            # 1. 下载外部图片
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                "Referer": image_url.split('/')[2] if '/' in image_url else ""
            }
            response = requests.get(image_url, headers=headers, timeout=timeout, stream=True)
            if response.status_code != 200:
                print(f"  [WARN] 图片下载失败: HTTP {response.status_code}")
                return None

            image_data = response.content
            if len(image_data) < 100:  # 图片太小，可能是错误响应
                print(f"  [WARN] 图片数据异常（太小）")
                return None

            # 从URL或Content-Type推断文件名和类型
            content_type = response.headers.get('Content-Type', 'image/jpeg')
            if 'png' in content_type or image_url.endswith('.png'):
                ext = 'png'
            elif 'gif' in content_type or image_url.endswith('.gif'):
                ext = 'gif'
            elif 'webp' in content_type or image_url.endswith('.webp'):
                ext = 'webp'
            else:
                ext = 'jpg'
            filename = f"image_{int(time.time())}.{ext}"

            # 2. 上传到飞书（使用 drive API，需指定目标文档）
            token = self.get_tenant_token()
            if not token:
                return None

            upload_url = "https://open.feishu.cn/open-apis/drive/v1/medias/upload_all"
            files = {
                'file': (filename, image_data, content_type)
            }
            data = {
                'file_name': filename,
                'parent_type': 'docx_image',
                'parent_node': document_id,
                'size': str(len(image_data))
            }
            upload_headers = {"Authorization": f"Bearer {token}"}

            upload_response = requests.post(upload_url, headers=upload_headers, files=files, data=data)
            result = upload_response.json()

            if result.get("code") == 0:
                file_token = result.get("data", {}).get("file_token")
                if file_token:
                    return file_token
                else:
                    print(f"  [WARN] 上传成功但未返回 file_token")
                    return None
            else:
                print(f"  [WARN] 图片上传失败: {result.get('msg')} (code: {result.get('code')})")
                return None

        except requests.Timeout:
            print(f"  [WARN] 图片下载超时: {image_url[:50]}...")
            return None
        except Exception as e:
            print(f"  [WARN] 图片上传异常: {str(e)}")
            return None

    def create_image_block(self, docx_url: str, file_token: str,
                           parent_block_id: str = None, index: int = -1) -> Optional[str]:
        """
        在文档中创建图片块

        Args:
            docx_url: 飞书文档 URL
            file_token: 飞书图片的 file_token
            parent_block_id: 父块ID
            index: 插入位置

        Returns:
            创建的块ID，失败返回 None
        """
        document_id = self.parse_docx_url(docx_url)
        if not parent_block_id:
            parent_block_id = document_id

        token = self.get_tenant_token()
        if not token:
            return None

        try:
            # 创建图片块
            block_data = {
                "block_type": 27,  # 图片块类型
                "image": {
                    "file_token": file_token  # 注意：必须用 file_token 而不是 token
                }
            }

            request_data = {"children": [block_data]}
            if index >= 0:
                request_data["index"] = index

            url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/blocks/{parent_block_id}/children"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

            response = requests.post(url, headers=headers, json=request_data)
            result = response.json()

            if result.get("code") == 0:
                children = result.get("data", {}).get("children", [])
                return children[0].get("block_id") if children else None
            else:
                print(f"  [WARN] 创建图片块失败: {result.get('msg')} (code: {result.get('code')})")
                return None

        except Exception as e:
            print(f"  [WARN] 创建图片块异常: {str(e)}")
            return None

    def add_images_to_document(self, docx_url: str, image_urls: List[str],
                               parent_block_id: str = None, index: int = -1,
                               max_images: int = 3) -> int:
        """
        批量添加图片到文档

        Args:
            docx_url: 飞书文档 URL
            image_urls: 图片URL列表
            parent_block_id: 父块ID
            index: 插入位置
            max_images: 最多添加几张图片

        Returns:
            成功添加的图片数量
        """
        if not image_urls:
            return 0

        document_id = self.parse_docx_url(docx_url)
        if not parent_block_id:
            parent_block_id = document_id

        success_count = 0
        current_index = index

        for img_url in image_urls[:max_images]:
            # 上传图片（需要传入文档ID）
            file_token = self.upload_image_from_url(img_url, document_id=document_id)
            if not file_token:
                continue

            # 创建图片块
            block_id = self.create_image_block(docx_url, file_token, parent_block_id, current_index)
            if block_id:
                success_count += 1
                if current_index >= 0:
                    current_index += 1
                time.sleep(0.3)

        if success_count > 0:
            print(f"  [OK] 添加 {success_count} 张图片")

        return success_count

    def create_document_block(self, docx_url: str, block_type: int, content: str,
                               parent_block_id: str = None, index: int = -1) -> Optional[str]:
        """
        在文档中创建新块 (使用 REST API)

        Args:
            docx_url: 飞书文档 URL
            block_type: 块类型 (2=文本, 3=标题1, 4=标题2, 5=标题3, 等)
            content: 块内容
            parent_block_id: 父块ID（默认为文档根块）
            index: 插入位置（-1表示末尾，>=0 表示具体位置）

        Returns:
            新块ID，失败返回None
        """
        document_id = self.parse_docx_url(docx_url)

        # 如果没有指定父块，使用文档ID
        if not parent_block_id:
            parent_block_id = document_id

        try:
            token = self.get_tenant_token()
            if not token:
                print("[FAIL] 获取 tenant_access_token 失败")
                return None

            # 构建块数据
            # 块类型映射：2=文本, 3=标题1, 4=标题2, 5=标题3, 等
            block_data = {
                "block_type": block_type,
            }

            # 根据块类型设置不同的字段
            text_content = {
                "elements": [
                    {
                        "text_run": {
                            "content": content
                        }
                    }
                ]
            }

            if block_type == 2:  # 文本块
                block_data["text"] = text_content
            elif block_type == 3:  # 标题1
                block_data["heading1"] = text_content
            elif block_type == 4:  # 标题2
                block_data["heading2"] = text_content
            elif block_type == 5:  # 标题3
                block_data["heading3"] = text_content
            elif block_type == 6:  # 标题4
                block_data["heading4"] = text_content
            elif block_type == 7:  # 标题5
                block_data["heading5"] = text_content
            elif block_type == 8:  # 标题6
                block_data["heading6"] = text_content
            elif block_type == 9:  # 标题7
                block_data["heading7"] = text_content
            else:
                # 默认文本块
                block_data["block_type"] = 2
                block_data["text"] = text_content

            # 构建请求数据
            request_data = {
                "children": [block_data]
            }

            # 如果指定了位置，添加 index
            if index >= 0:
                request_data["index"] = index

            # 使用 REST API 调用
            url = f"https://open.feishu.cn/open-apis/docx/v1/documents/{document_id}/blocks/{parent_block_id}/children"

            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json"
            }

            def _do_post():
                return requests.post(url, headers=headers, json=request_data, timeout=30)

            response = _retry(_do_post, max_retries=3, delay=2)
            result = response.json()

            if result.get("code") == 0:
                children = result.get("data", {}).get("children", [])
                if children:
                    return children[0].get("block_id")
                return None
            else:
                print(f"[FAIL] 创建文档块失败: {result.get('msg')} (code: {result.get('code')})")
                return None

        except Exception as e:
            print(f"[FAIL] 创建文档块失败: {str(e)}")
            return None

    def get_page_block_id(self, docx_url: str) -> Optional[str]:
        """
        获取文档的 page 块ID（文档的根内容块）

        Args:
            docx_url: 飞书文档 URL

        Returns:
            page 块ID
        """
        document_id = self.parse_docx_url(docx_url)

        try:
            # 获取文档块列表
            request = ListDocumentBlockRequest.builder() \
                .document_id(document_id) \
                .page_size(50) \
                .build()

            response = self.client.docx.v1.document_block.list(request)

            if not response.success():
                print(f"[FAIL] 获取文档块失败: {response.msg}")
                return None

            # 查找 page 类型的块（block_type=1）
            if response.data.items:
                for item in response.data.items:
                    if item.block_type == 1:  # page 块
                        return item.block_id
                # 如果没找到 page 块，返回第一个块
                return response.data.items[0].block_id

            return document_id

        except Exception as e:
            print(f"[FAIL] 获取 page 块失败: {str(e)}")
            return document_id

    def append_daily_report(self, docx_url: str, report: Dict[str, Any],
                            news_images: Dict[str, List[str]] = None) -> tuple:
        """
        将日报追加到飞书文档

        Args:
            docx_url: 飞书文档 URL
            report: 日报内容（JSON格式）
            news_images: 新闻URL到图片URL列表的映射（可选）

        Returns:
            是否成功
        """
        news_images = news_images or {}
        document_id = self.parse_docx_url(docx_url)
        date = report.get("报告日期", report.get("date", datetime.now().strftime("%Y-%m-%d")))

        print(f"\n正在将日报写入飞书文档...")
        print(f"  Document ID: {document_id}")
        print(f"  日期: {date}")

        try:
            # 获取 page 块ID
            page_block_id = self.get_page_block_id(docx_url)
            if not page_block_id:
                print("[FAIL] 无法获取文档 page 块")
                return None, None

            print(f"  Page Block ID: {page_block_id}")

            # 1. 自动识别文档顶部固定区（网页看板卡片 + 分隔线）之后的插入位置
            # 优先插在第一个二级日期标题之前，若无则插在第一条分隔线之后（默认 index=2）
            insert_index = 2
            try:
                existing_blocks = self.get_document_blocks(docx_url)
                top_blocks = [b for b in existing_blocks if b.get("parent_id") == page_block_id]
                first_h2 = next((i for i, b in enumerate(top_blocks) if b.get("block_type") == 4), None)
                first_div = next((i for i, b in enumerate(top_blocks) if b.get("block_type") == 22), None)
                if first_h2 is not None:
                    insert_index = first_h2
                elif first_div is not None:
                    insert_index = first_div + 1
                else:
                    insert_index = min(len(top_blocks), 2)
            except Exception:
                insert_index = 2
            date_title_id = self.create_document_block(
                docx_url,
                block_type=4,  # 二级标题
                content=date,
                parent_block_id=page_block_id,
                index=insert_index
            )

            if not date_title_id:
                print("[FAIL] 创建日期标题失败")
                return None, None

            print(f"[OK] 创建日期标题: {date}")
            time.sleep(0.3)

            # 当天内容全部作为「日期标题」块的子块写入（嵌套结构）。
            # 这样页面根块每天只新增 1 个块（日期标题），不会再撞 20000 子块上限。
            content_parent = date_title_id
            current_index = 0

            # 支持多种报告格式
            # 格式1: report 数组
            report_items = report.get("report", [])
            # 格式2: core_arguments 数组
            core_arguments = report.get("core_arguments", [])
            # 格式3: 中文 key 格式（如"竞品动态"、"AI技术突破"等）
            chinese_categories = ["竞品动态", "AI技术突破", "AI应用落地", "行业动态", "技术进展"]

            if report_items:
                # 格式1: report 数组
                for item in report_items:
                    category = item.get("category", "")
                    title = item.get("title", "")
                    content = item.get("content", "")
                    sources = item.get("sources", [])

                    section_title = f"{category}：{title}" if category and title else (category or title)
                    self.create_document_block(docx_url, block_type=5, content=section_title,
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    print(f"  [OK] 添加章节: {section_title[:50]}...")
                    time.sleep(0.3)

                    if content:
                        self.create_document_block(docx_url, block_type=2, content=content,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.3)

                    if sources:
                        sources_text = "来源：\n" + "\n".join([
                            f"- {s.get('name', '')}: {s.get('url', '')}"
                            for s in sources
                        ])
                        self.create_document_block(docx_url, block_type=2, content=sources_text,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.3)

            elif core_arguments:
                # 格式2: core_arguments 数组
                # 支持两种子格式：
                # 2a: 嵌套格式 {"category": "...", "points": [...]}
                # 2b: 扁平格式 {"title": "...", "content": "...", "links": [...]}
                for cat_item in core_arguments:
                    # 检测是否为扁平格式（直接有 title/content）
                    if cat_item.get("title") and not cat_item.get("points"):
                        # 格式2b: 扁平格式，类似核心报告
                        title = cat_item.get("title", "")
                        content = cat_item.get("content", "")
                        links = cat_item.get("links", [])

                        # 1. 标题用加粗正文
                        if title:
                            self.create_rich_block(
                                docx_url,
                                block_type=2,
                                elements=[{"text": title, "bold": True}],
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            print(f"  [OK] 添加分类: {title[:30]}...")
                            time.sleep(0.3)

                        # 2. 内容作为无序列表项（如果是字符串，拆分为句子）
                        if content:
                            # 把长内容按句号分段
                            sentences = [s.strip() for s in content.replace("；", "。").split("。") if s.strip()]
                            for sentence in sentences:
                                self.create_document_block(
                                    docx_url,
                                    block_type=14,  # 无序列表
                                    content=sentence + "。" if not sentence.endswith(("。", "！", "？")) else sentence,
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                                current_index += 1
                                time.sleep(0.2)

                        # 3. 来源链接
                        if links:
                            source_elements = []
                            for i, link in enumerate(links):
                                if isinstance(link, str):
                                    # 从链接提取域名作为标题
                                    import re
                                    domain_match = re.search(r'https?://([^/]+)', link)
                                    domain = domain_match.group(1) if domain_match else "链接"
                                    short_domain = domain[:15]
                                    if i > 0:
                                        source_elements.append({"text": " | "})
                                    source_elements.append({"text": short_domain, "link": link})
                                elif isinstance(link, dict):
                                    link_title = link.get("标题", link.get("title", "来源"))[:15]
                                    link_url = link.get("链接", link.get("url", ""))
                                    if i > 0:
                                        source_elements.append({"text": " | "})
                                    source_elements.append({"text": link_title, "link": link_url})

                            if source_elements:
                                self.create_rich_block(
                                    docx_url,
                                    block_type=2,
                                    elements=[{"text": "来源："}] + source_elements,
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                                current_index += 1
                                time.sleep(0.3)
                    else:
                        # 格式2a: 嵌套格式
                        category = cat_item.get("category", "")
                        self.create_document_block(docx_url, block_type=5, content=category,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        print(f"  [OK] 添加分类: {category[:30]}...")
                        time.sleep(0.3)

                        for point in cat_item.get("points", []):
                            title = point.get("title", "")
                            content = point.get("content", "")
                            sources = point.get("sources", [])

                            if title:
                                self.create_document_block(docx_url, block_type=2, content=f"【{title}】",
                                                          parent_block_id=content_parent, index=current_index)
                                current_index += 1
                                time.sleep(0.3)

                            if content:
                                self.create_document_block(docx_url, block_type=2, content=content,
                                                          parent_block_id=content_parent, index=current_index)
                                current_index += 1
                                time.sleep(0.3)

                            if sources:
                                sources_text = "来源：" + "、".join([s.get('name', '')[:20] for s in sources])
                                self.create_document_block(docx_url, block_type=2, content=sources_text,
                                                          parent_block_id=content_parent, index=current_index)
                                current_index += 1
                                time.sleep(0.3)

            elif (
                report.get("Always-On与AI硬件动态")
                or report.get("个人记忆与AI行业动态")
                or report.get("内容赛道动态")
                or report.get("AI行业动态")
                or report.get("观点与分析")
                or report.get("今天值得关注的产品")
                or report.get("产品榜单")
            ):
                # 格式X: 支持 Looki 新四模块格式，同时向下兼容原字节四模块格式
                # 尝试加载原始新闻数据以获取链接
                news_data = []
                try:
                    import os
                    news_file = os.path.join(os.path.dirname(__file__), "filtered_news.json")
                    if os.path.exists(news_file):
                        with open(news_file, 'r', encoding='utf-8') as f:
                            news_data = json.load(f)
                except:
                    pass

                if "Always-On与AI硬件动态" in report or "个人记忆与AI行业动态" in report:
                    modules = [
                        ("Always-On与AI硬件动态", report.get("Always-On与AI硬件动态", [])),
                        ("个人记忆与AI行业动态", report.get("个人记忆与AI行业动态", [])),
                        ("观点与分析", report.get("观点与分析", [])),
                    ]
                else:
                    modules = [
                        ("内容赛道动态", report.get("内容赛道动态", [])),
                        ("AI行业动态", report.get("AI行业动态", [])),
                        ("观点与分析", report.get("观点与分析", [])),
                    ]

                for module_name, items in modules:
                    # 固定输出一级标题，即使模块为空也展示
                    self.create_document_block(docx_url, block_type=5, content=module_name,
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    print(f"  [OK] 添加模块: {module_name}")
                    time.sleep(0.3)

                    if not items:
                        self.create_document_block(docx_url, block_type=2, content="暂无相关内容",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.1)
                        continue

                    for item in items:
                        # 论点内容用加粗正文
                        point = item.get("论点内容", "")
                        if point:
                            self.create_rich_block(
                                docx_url,
                                block_type=2,
                                elements=[{"text": point, "bold": True}],
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            print(f"    [OK] 论点: {point[:40]}...")
                            time.sleep(0.3)

                        # 论据用无序列表
                        evidences = item.get("论据", [])
                        for ev in evidences:
                            self.create_rich_block(
                                docx_url,
                                block_type=12,  # 无序列表项
                                elements=[{"text": ev}],
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            time.sleep(0.2)

                        # 来源 - 支持新格式（直接标题+链接）和旧格式（编号）
                        sources = item.get("来源", [])
                        source_nums = item.get("来源新闻编号", [])

                        if sources and isinstance(sources, list) and len(sources) > 0:
                            # 新格式：直接包含标题和链接
                            source_elements = [{"text": "来源: "}]
                            for i, src in enumerate(sources):
                                if isinstance(src, dict):
                                    title = src.get("标题", src.get("title", ""))[:25]
                                    url = src.get("链接", src.get("url", ""))
                                    if i > 0:
                                        source_elements.append({"text": " | "})
                                    if url:
                                        source_elements.append({"text": title, "link": url})
                                    else:
                                        source_elements.append({"text": title})

                            if len(source_elements) > 1:
                                self.create_rich_block(
                                    docx_url,
                                    block_type=2,
                                    elements=source_elements,
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                                current_index += 1
                                time.sleep(0.2)
                        elif source_nums and news_data:
                            # 旧格式：编号，需要从 news_data 解析
                            source_elements = [{"text": "来源: "}]
                            for i, num in enumerate(source_nums):
                                if 0 < num <= len(news_data):
                                    news_item = news_data[num - 1]
                                    title = news_item.get("title", f"新闻{num}")[:25]
                                    url = news_item.get("url", "")
                                    if i > 0:
                                        source_elements.append({"text": " | "})
                                    if url:
                                        source_elements.append({"text": title, "link": url})
                                    else:
                                        source_elements.append({"text": title})

                            if len(source_elements) > 1:
                                self.create_rich_block(
                                    docx_url,
                                    block_type=2,
                                    elements=source_elements,
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                                current_index += 1
                                time.sleep(0.2)

                        # 空行分隔
                        self.create_document_block(docx_url, block_type=2, content="",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.1)

                # 今天值得关注的产品模块（兼容旧字段“产品榜单”）
                product_list = report.get("今天值得关注的产品", {}) or report.get("产品榜单", {})
                if product_list:
                    self.create_document_block(docx_url, block_type=5, content="今天值得关注的产品",
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    print(f"  [OK] 添加模块: 今天值得关注的产品")
                    time.sleep(0.3)

                    # GitHub Trending上榜项目（四级标题）
                    github_trending = product_list.get("GitHub Trending上榜项目", [])
                    self.create_document_block(docx_url, block_type=6, content="GitHub Trending上榜项目",
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    time.sleep(0.2)

                    if github_trending:
                        # 表头
                        self.create_document_block(docx_url, block_type=2,
                                                  content="排名 | 项目名 | 介绍",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        self.create_document_block(docx_url, block_type=2,
                                                  content="—" * 40,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.1)
                        for item in github_trending:
                            rank = item.get("排名", "")
                            name = item.get("项目名", "") or item.get("产品名", "")
                            desc = item.get("项目介绍", "") or item.get("产品介绍", "")
                            url = item.get("链接", "")
                            self.create_rich_block(
                                docx_url,
                                block_type=2,
                                elements=[
                                    {"text": f"{rank} | "},
                                    {"text": name, "link": url, "bold": True},
                                    {"text": f" | {desc}"},
                                ],
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            time.sleep(0.1)
                    else:
                        self.create_document_block(docx_url, block_type=2,
                                                  content="暂无 GitHub Trending 数据",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1

                    # Product Hunt上榜产品（四级标题）
                    # 兼容新旧字段名："Product Hunt上榜产品" 和 "Product Hunt Top 10"
                    ph_top10 = product_list.get("Product Hunt上榜产品", []) or product_list.get("Product Hunt Top 10", [])

                    # 添加四级标题
                    self.create_document_block(docx_url, block_type=6, content="Product Hunt上榜产品",
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    time.sleep(0.2)

                    if ph_top10:
                        # 表格式展示：排名 | 产品名 | 介绍
                        # 先添加表头
                        self.create_document_block(docx_url, block_type=2,
                                                  content="排名 | 产品名 | 介绍",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.1)

                        # 添加分隔线
                        self.create_document_block(docx_url, block_type=2,
                                                  content="—" * 40,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.1)

                        for item in ph_top10:
                            rank = item.get("排名", "")
                            name = item.get("产品名", "") or item.get("项目名", "") or item.get("产品名称", "") or item.get("名称", "")
                            desc = item.get("产品介绍", "") or item.get("项目介绍", "") or item.get("一句话介绍", "") or item.get("一句话简介", "") or item.get("介绍", "")
                            url = item.get("链接", "")

                            # 表格行格式：排名 | 产品名（带链接） | 介绍
                            if url:
                                self.create_rich_block(
                                    docx_url,
                                    block_type=2,
                                    elements=[
                                        {"text": f"{rank} | "},
                                        {"text": name, "link": url, "bold": True},
                                        {"text": f" | {desc}"}
                                    ],
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                            else:
                                self.create_document_block(docx_url, block_type=2,
                                                          content=f"{rank} | {name} | {desc}",
                                                          parent_block_id=content_parent, index=current_index)
                            current_index += 1
                            time.sleep(0.1)
                    else:
                        self.create_document_block(docx_url, block_type=2, content="暂无 Product Hunt 数据",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1

                    # Kickstarter众筹产品（四级标题，有数据时展示）
                    ks_items = product_list.get("Kickstarter众筹产品", [])
                    if ks_items:
                        self.create_document_block(docx_url, block_type=6, content="Kickstarter众筹产品",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.2)
                        self.create_document_block(docx_url, block_type=2,
                                                  content="排名 | 产品名 | 介绍",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.1)
                        self.create_document_block(docx_url, block_type=2,
                                                  content="—" * 40,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.1)
                        for idx_ks, item in enumerate(ks_items, 1):
                            rank = item.get("排名", "") or idx_ks
                            name = item.get("产品名", "") or item.get("项目名", "") or item.get("产品名称", "") or item.get("名称", "")
                            desc = item.get("产品介绍", "") or item.get("项目介绍", "") or item.get("一句话介绍", "") or item.get("介绍", "")
                            url = item.get("链接", "")
                            if url:
                                self.create_rich_block(
                                    docx_url,
                                    block_type=2,
                                    elements=[
                                        {"text": f"{rank} | "},
                                        {"text": name, "link": url, "bold": True},
                                        {"text": f" | {desc}"}
                                    ],
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                            else:
                                self.create_document_block(docx_url, block_type=2,
                                                          content=f"{rank} | {name} | {desc}",
                                                          parent_block_id=content_parent, index=current_index)
                            current_index += 1
                            time.sleep(0.1)

                    # 近期融资产品（四级标题）
                    recent_funding = product_list.get("近期融资产品", [])
                    # 添加四级标题
                    self.create_document_block(docx_url, block_type=6, content="近期融资产品",
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    time.sleep(0.2)

                    if recent_funding:
                        for item in recent_funding:
                            name = item.get("产品名", "") or item.get("项目名", "") or item.get("产品名称", "") or item.get("名称", "")
                            desc = item.get("产品介绍", "") or item.get("项目介绍", "") or item.get("一句话介绍", "") or item.get("介绍", "")
                            round_info = item.get("融资轮次", "")
                            amount = item.get("融资金额", "")
                            investors = item.get("投资方", "")
                            url = item.get("链接", "")

                            # 第一行：产品名（加粗带链接）+ 融资信息
                            elements = []
                            if url:
                                elements.append({"text": name, "link": url, "bold": True})
                            else:
                                elements.append({"text": name, "bold": True})

                            # 添加融资信息
                            funding_parts = []
                            if round_info:
                                funding_parts.append(round_info)
                            if amount:
                                funding_parts.append(amount)
                            if funding_parts:
                                elements.append({"text": f"（{', '.join(funding_parts)}）"})
                            if investors:
                                elements.append({"text": f" | 投资方：{investors}"})

                            self.create_rich_block(
                                docx_url,
                                block_type=2,
                                elements=elements,
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            time.sleep(0.1)

                            # 第二行：产品介绍（单独一行，因为内容较长）
                            if desc:
                                self.create_document_block(docx_url, block_type=2, content=desc,
                                                          parent_block_id=content_parent, index=current_index)
                                current_index += 1
                                time.sleep(0.1)
                    else:
                        self.create_document_block(docx_url, block_type=2, content="暂无融资产品数据",
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1

                    # 其他值得关注的新产品（四级标题）
                    other_products = product_list.get("其他值得关注的新产品", [])
                    self.create_document_block(docx_url, block_type=6, content="其他值得关注的新产品",
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    time.sleep(0.2)

                    if other_products:
                        for item in other_products:
                            name = item.get("产品名", "") or item.get("项目名", "") or item.get("产品名称", "") or item.get("名称", "")
                            desc = item.get("产品介绍", "") or item.get("项目介绍", "") or item.get("一句话介绍", "") or item.get("一句话简介", "") or item.get("介绍", "")
                            url = item.get("链接", "")

                            if url:
                                self.create_rich_block(
                                    docx_url,
                                    block_type=2,
                                    elements=[{"text": name, "link": url, "bold": True}],
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                            else:
                                self.create_rich_block(
                                    docx_url,
                                    block_type=2,
                                    elements=[{"text": name, "bold": True}],
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                            current_index += 1
                            time.sleep(0.1)

                            if desc:
                                self.create_document_block(
                                    docx_url,
                                    block_type=2,
                                    content=desc,
                                    parent_block_id=content_parent,
                                    index=current_index
                                )
                                current_index += 1
                                time.sleep(0.1)
                    else:
                        self.create_document_block(
                            docx_url,
                            block_type=2,
                            content="暂无其他值得关注的新产品",
                            parent_block_id=content_parent,
                            index=current_index
                        )
                        current_index += 1

                    # 旧格式兼容：仅在没有顶层「对Looki的启发」时输出四级标题
                    inspiration = "" if report.get("对Looki的启发") else (product_list.get("对Looki的启发") or product_list.get("对我们的启发", ""))
                    inspiration_title = "对 Looki 的启发" if product_list.get("对Looki的启发") else "对我们的启发"
                    if inspiration:
                        self.create_document_block(docx_url, block_type=6, content=inspiration_title,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        time.sleep(0.2)
                        self.create_document_block(docx_url, block_type=2, content=inspiration,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1

                # 顶级收尾模块：对 Looki 的启发（与四大模块平级，位于全天最下方）
                top_insights = report.get("对Looki的启发")
                if top_insights:
                    self.create_document_block(docx_url, block_type=5, content="对 Looki 的启发",
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    time.sleep(0.2)
                    insight_list = top_insights if isinstance(top_insights, list) else [str(top_insights)]
                    for ins in insight_list:
                        if str(ins).strip():
                            self.create_rich_block(
                                docx_url,
                                block_type=12,
                                elements=[{"text": str(ins).strip()}],
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            time.sleep(0.15)
                        time.sleep(0.1)
                        print(f"  [OK] 添加: 对我们的启发")

            elif report.get("核心报告") or report.get("reports") or report.get("核心论点") or report.get("每日报告"):
                # 格式4: 核心报告/reports/核心论点/每日报告 数组格式（新版，支持加粗、无序列表、超链接）
                # 参考 prompt 要求:
                # - 核心判断用正文加粗，不用标题格式
                # - 分点用飞书无序列表排版
                # - 来源直接附在每条新闻下方
                reports_items = report.get("核心报告", report.get("reports", report.get("核心论点", report.get("每日报告", []))))
                for item in reports_items:
                    # 1. 核心判断用加粗正文（支持多种key格式）
                    core_judgment = item.get("论点内容", item.get("板块标题", item.get("论点标题", item.get("核心论点", item.get("core_judgment", "")))))
                    if core_judgment:
                        self.create_rich_block(
                            docx_url,
                            block_type=2,  # 普通文本块
                            elements=[{"text": core_judgment, "bold": True}],
                            parent_block_id=content_parent,
                            index=current_index
                        )
                        current_index += 1
                        print(f"  [OK] 添加核心判断: {core_judgment[:40]}...")
                        time.sleep(0.3)

                    # 2. 论据用无序列表（支持多种格式）
                    arguments = item.get("论据", item.get("内容", item.get("子论点及论据", item.get("论据及内容", item.get("arguments", [])))))

                    # 如果 arguments 是字符串，按分号分割成列表
                    if isinstance(arguments, str):
                        # 按分号或句号分割，去除空白
                        arguments = [s.strip() for s in arguments.replace("；", ";").split(";") if s.strip()]

                    # 收集所有来源链接（支持多种字段名）
                    all_sources = item.get("来源", item.get("附件原文链接", item.get("sources", [])))

                    for arg in arguments:
                        # 支持三种格式：字符串列表、简单对象、嵌套对象（带子论点和内容）
                        if isinstance(arg, str):
                            # 字符串格式
                            text = arg
                            arg_sources = []
                        elif isinstance(arg, dict):
                            # 对象格式
                            sub_point = arg.get("子论点", arg.get("sub_point", ""))
                            content = arg.get("内容", arg.get("details", arg.get("content", "")))
                            text = f"{sub_point}：{content}" if content else sub_point
                            # 获取该论据自己的来源
                            arg_sources = arg.get("来源", arg.get("sources", []))
                            # 合并到总来源
                            all_sources.extend(arg_sources)
                        else:
                            text = str(arg)
                            arg_sources = []

                        if text:
                            self.create_rich_block(
                                docx_url,
                                block_type=12,  # 无序列表项
                                elements=[{"text": text}],
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            time.sleep(0.2)

                    # 3. 在当前论点下直接显示来源
                    sources = all_sources if all_sources else item.get("来源", item.get("附件原文链接", item.get("sources", [])))
                    if sources:
                        # 去重
                        seen_urls = set()
                        unique_sources = []
                        for src in sources:
                            url = src.get("链接", src.get("url", ""))
                            if url and url not in seen_urls:
                                seen_urls.add(url)
                                unique_sources.append(src)

                        if unique_sources:
                            self.create_source_links(
                                docx_url,
                                unique_sources,
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            time.sleep(0.3)

                    # 添加空行分隔
                    self.create_document_block(docx_url, block_type=2, content="",
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    time.sleep(0.2)

                # 4. 图片插入功能暂时禁用
                    # 原因：飞书新版 docx API 创建图片块时 token 为空，图片无法正常显示
                    # 保留图片读取和多模态分析功能，仅禁用文档插入
                    # if news_images:
                    #     all_images = []
                    #     for src in unique_sources:
                    #         url = src.get("链接", src.get("url", ""))
                    #         if url in news_images:
                    #             for img_url in news_images[url][:2]:
                    #                 if img_url not in all_images:
                    #                     all_images.append(img_url)
                    #     if all_images:
                    #         print(f"  正在添加 {len(all_images[:6])} 张相关图片...")
                    #         added = self.add_images_to_document(...)
                    #         current_index += added

                # 警告部分已移除（暂不输出判断建议）

            elif report.get("核心内容"):
                # 格式5: 核心内容格式（中文key版，支持加粗、无序列表、超链接）
                # 参考 prompt 要求:
                # - 核心判断用正文加粗，不用标题格式，不超过50字
                # - 分点用飞书无序列表排版
                # - 来源用飞书超链接呈现，不写"原文链接"文字
                core_items = report.get("核心内容", [])
                for item in core_items:
                    # 1. 板块作为三级标题
                    category = item.get("板块", "")
                    if category:
                        self.create_document_block(docx_url, block_type=5, content=category,
                                                  parent_block_id=content_parent, index=current_index)
                        current_index += 1
                        print(f"  [OK] 添加板块: {category[:40]}...")
                        time.sleep(0.3)

                    # 2. 核心论点用加粗正文（不用标题格式）
                    core_point = item.get("核心论点", "")
                    if core_point:
                        # 使用 create_rich_block 创建加粗文本
                        self.create_rich_block(
                            docx_url,
                            block_type=2,  # 普通文本块
                            elements=[{"text": core_point, "bold": True}],
                            parent_block_id=content_parent,
                            index=current_index
                        )
                        current_index += 1
                        time.sleep(0.3)

                    # 3. 论据及内容用无序列表
                    arguments = item.get("论据及内容", [])

                    # 如果是字符串，按数字序号分割（如 "1. xxx 2. xxx 3. xxx"）
                    if isinstance(arguments, str):
                        import re
                        # 按 "数字. " 模式分割，保留内容
                        parts = re.split(r'(?=\d+\.\s)', arguments)
                        # 去掉每个部分开头的序号（如 "1. " "2. "）
                        arguments = []
                        for p in parts:
                            p = p.strip()
                            if p:
                                # 去掉开头的 "数字. " 或 "数字、"
                                p = re.sub(r'^\d+[\.\、]\s*', '', p)
                                if p:
                                    arguments.append(p)

                    for arg in arguments:
                        # 使用 block_type=12 创建无序列表项
                        self.create_rich_block(
                            docx_url,
                            block_type=12,  # 无序列表项
                            elements=[{"text": arg}],
                            parent_block_id=content_parent,
                            index=current_index
                        )
                        current_index += 1
                        time.sleep(0.2)

                    # 4. 来源链接用超链接呈现
                    sources = item.get("附件原文链接", item.get("附件链接", []))
                    if sources:
                        # 构建超链接元素列表
                        link_elements = []
                        for i, src in enumerate(sources):
                            if isinstance(src, dict):
                                title = src.get("标题", src.get("title", f"来源{i+1}"))[:20]
                                url = src.get("链接", src.get("url", ""))
                            else:
                                title = f"来源{i+1}"
                                url = str(src)
                            if url:
                                if i > 0:
                                    link_elements.append({"text": " | "})
                                link_elements.append({"text": title, "link": url})

                        if link_elements:
                            self.create_rich_block(
                                docx_url,
                                block_type=2,
                                elements=link_elements,
                                parent_block_id=content_parent,
                                index=current_index
                            )
                            current_index += 1
                            time.sleep(0.3)

                    # 添加空行分隔
                    self.create_document_block(docx_url, block_type=2, content="",
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    time.sleep(0.2)

                # 警告部分已移除（暂不输出判断建议）

            else:
                # 格式3: 中文 key 格式
                for category in chinese_categories:
                    items = report.get(category, [])
                    if not items:
                        continue

                    # 添加分类标题
                    self.create_document_block(docx_url, block_type=5, content=category,
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    print(f"  [OK] 添加分类: {category}...")
                    time.sleep(0.3)

                    for item in items:
                        # 获取论点
                        point = item.get("论点", item.get("title", item.get("sub_topic", "")))
                        # 获取论据/内容
                        content = item.get("论据", item.get("content", item.get("details", "")))
                        # 获取来源
                        source_link = item.get("来源链接", item.get("sources", ""))

                        if point:
                            self.create_document_block(docx_url, block_type=2, content=f"• {point}",
                                                      parent_block_id=content_parent, index=current_index)
                            current_index += 1
                            time.sleep(0.3)

                        if content:
                            self.create_document_block(docx_url, block_type=2, content=f"  {content}",
                                                      parent_block_id=content_parent, index=current_index)
                            current_index += 1
                            time.sleep(0.3)

                        if source_link:
                            if isinstance(source_link, list):
                                source_text = "来源：" + " | ".join([str(s)[:50] for s in source_link])
                            else:
                                source_text = f"来源：{str(source_link)[:80]}"
                            self.create_document_block(docx_url, block_type=2, content=source_text,
                                                      parent_block_id=content_parent, index=current_index)
                            current_index += 1
                            time.sleep(0.3)

            # 添加知识库更新（如果有）
            knowledge_updates = report.get("knowledge_updates", [])
            if knowledge_updates:
                self.create_document_block(docx_url, block_type=5, content="知识库更新",
                                          parent_block_id=content_parent, index=current_index)
                current_index += 1
                time.sleep(0.3)

                for update in knowledge_updates:
                    update_text = f"• {update.get('topic', '')}: {update.get('judgment', '')}"
                    self.create_document_block(docx_url, block_type=2, content=update_text,
                                              parent_block_id=content_parent, index=current_index)
                    current_index += 1
                    time.sleep(0.3)

            # 添加分隔线
            self.create_document_block(docx_url, block_type=2, content="─" * 50,
                                      parent_block_id=content_parent, index=current_index)
            current_index += 1

            print(f"[OK] 日报写入完成")
            # 返回「日期标题」块ID作为后续板块（播客/Twitter）的父块，
            # 让它们也嵌套在当天日期标题下，而非平铺到页面根块。
            return current_index, date_title_id

        except Exception as e:
            print(f"[FAIL] 写入日报失败: {str(e)}")
            return None, None


    # ==================== 播客板块写入日报 ====================

    def append_podcast_section(self, docx_url: str, podcast_results: list,
                                parent_block_id: str = None, start_index: int = -1) -> int:
        """
        将播客总结以「精选播客更新」模块写入日报文档

        Args:
            docx_url: 飞书日报文档 URL
            podcast_results: podcast_processor.run_podcast_for_daily() 的返回值
            parent_block_id: 父块ID
            start_index: 插入位置

        Returns:
            写入后的 index 位移
        """
        import re as _re

        if not podcast_results:
            return 0

        document_id = self.parse_docx_url(docx_url)
        if not parent_block_id:
            parent_block_id = self.get_page_block_id(docx_url) or document_id

        idx = start_index
        written = 0

        # 模块标题
        self.create_document_block(docx_url, block_type=5, content="精选播客更新",
                                    parent_block_id=parent_block_id, index=idx)
        if idx >= 0:
            idx += 1
        written += 1
        time.sleep(0.3)

        for ep in podcast_results:
            summary = ep.get("summary", "")
            if not summary:
                continue

            # 论点行：【播客名】标题
            self.create_rich_block(
                docx_url, block_type=2,
                elements=[{"text": f"【{ep['podcast_name']}】{ep['title']}", "bold": True}],
                parent_block_id=parent_block_id, index=idx
            )
            if idx >= 0:
                idx += 1
            written += 1
            time.sleep(0.3)

            # 解析总结内容，去掉 markdown 符号，按段落写入
            # 清理 markdown：去掉 ###、####、**text**、序号
            clean = summary
            clean = _re.sub(r'#{1,6}\s*', '', clean)  # 去掉 # 标题标记
            clean = _re.sub(r'\*\*(.+?)\*\*', r'\1', clean)  # 去掉加粗 **
            clean = _re.sub(r'（总字数：\d+）', '', clean)  # 去掉字数统计

            # 按段落分割（空行或标题行分隔）
            sections = _re.split(r'\n(?=\d+\.\s|\w)', clean)

            for section in clean.split('\n'):
                line = section.strip()
                if not line:
                    continue

                # 段落标题（如"核心主题"、"主要观点"等），支持直接出现或带编号
                SECTION_KEYWORDS = r'核心主题|主要观点|关键数据或案例|关键数据|内容行业视角|值得深入研究的方向|值得深入研究|Summary|结构化总结'
                section_title_match = _re.match(
                    rf'^(?:\d+[\.\、]\s*)?({SECTION_KEYWORDS})[：:\s]*(.*)', line
                )

                if section_title_match:
                    title_text = section_title_match.group(1)
                    rest = section_title_match.group(2).strip()
                    self.create_rich_block(
                        docx_url, block_type=2,
                        elements=[{"text": title_text, "bold": True}],
                        parent_block_id=parent_block_id, index=idx
                    )
                    if idx >= 0:
                        idx += 1
                    written += 1
                    time.sleep(0.15)
                    if rest:
                        self.create_rich_block(
                            docx_url, block_type=12,
                            elements=[{"text": rest}],
                            parent_block_id=parent_block_id, index=idx
                        )
                        if idx >= 0:
                            idx += 1
                        written += 1
                        time.sleep(0.15)
                elif line.startswith('-') or line.startswith('*') or _re.match(r'^\d+[\.\、]', line):
                    # bullet point 内容
                    bullet_text = _re.sub(r'^[-*]\s*', '', line)
                    bullet_text = _re.sub(r'^\d+[\.\、]\s*', '', bullet_text)
                    bullet_text = bullet_text.strip('; ；')
                    if bullet_text:
                        self.create_rich_block(
                            docx_url, block_type=12,
                            elements=[{"text": bullet_text}],
                            parent_block_id=parent_block_id, index=idx
                        )
                        if idx >= 0:
                            idx += 1
                        written += 1
                        time.sleep(0.15)
                else:
                    # 普通文本
                    self.create_document_block(docx_url, block_type=2, content=line,
                                                parent_block_id=parent_block_id, index=idx)
                    if idx >= 0:
                        idx += 1
                    written += 1
                    time.sleep(0.15)

            # 来源链接
            source_elements = [{"text": "来源: ", "bold": True}]
            added = 0
            if ep.get("feishu_doc_url"):
                source_elements.append({"text": "转录全文", "link": ep["feishu_doc_url"]})
                added += 1
            if ep.get("link"):
                if added:
                    source_elements.append({"text": " | "})
                source_elements.append({"text": "节目主页", "link": ep["link"]})
                added += 1
            if ep.get("audio_url"):
                if added:
                    source_elements.append({"text": " | "})
                source_elements.append({"text": "原始音频", "link": ep["audio_url"]})
                added += 1

            if added:
                self.create_rich_block(
                    docx_url, block_type=2, elements=source_elements,
                    parent_block_id=parent_block_id, index=idx
                )
                if idx >= 0:
                    idx += 1
                written += 1
                time.sleep(0.3)

            # 空行分隔
            self.create_document_block(docx_url, block_type=2, content="",
                                        parent_block_id=parent_block_id, index=idx)
            if idx >= 0:
                idx += 1
            written += 1
            time.sleep(0.1)

        print(f"  [OK] 写入 {len(podcast_results)} 个播客到日报（共 {written} 个块）")
        return written

    def append_twitter_opinions_section(self, docx_url: str, opinion_results: list,
                                         parent_block_id: str = None, start_index: int = -1) -> int:
        """
        将 Twitter 舆情分析以「今日热点的 Twitter 讨论」模块写入日报文档

        Args:
            docx_url: 飞书日报文档 URL
            opinion_results: analyze_event_opinions() 返回的结果列表
            parent_block_id: 父块ID
            start_index: 插入位置

        Returns:
            写入的块数量
        """
        if not opinion_results:
            return 0

        document_id = self.parse_docx_url(docx_url)
        if not parent_block_id:
            parent_block_id = self.get_page_block_id(docx_url) or document_id

        idx = start_index
        written = 0

        # 模块标题（三级标题）
        self.create_document_block(docx_url, block_type=5, content="今日热点的 Twitter 讨论",
                                    parent_block_id=parent_block_id, index=idx)
        if idx >= 0:
            idx += 1
        written += 1
        time.sleep(0.3)

        for result in opinion_results:
            analysis = result.get('analysis', {})
            if not analysis:
                continue

            event_info = result.get('event_info', {})
            event = result.get('event', '')
            tweet_count = result.get('tweet_count', 0)

            # 事件标题（四级标题）
            self.create_document_block(docx_url, block_type=6, content=event,
                                        parent_block_id=parent_block_id, index=idx)
            if idx >= 0:
                idx += 1
            written += 1
            time.sleep(0.2)

            # 选择理由
            reason = event_info.get('reason', '')
            if reason:
                self.create_rich_block(docx_url, block_type=2,
                                        elements=[
                                            {"text": "为什么关注：", "bold": True},
                                            {"text": reason},
                                        ],
                                        parent_block_id=parent_block_id, index=idx)
                if idx >= 0:
                    idx += 1
                written += 1
                time.sleep(0.15)

            # 信息来源
            sources = event_info.get('sources', [])
            if sources:
                source_elements = [{"text": "信息来源：", "bold": True}]
                for si, src in enumerate(sources):
                    if si > 0:
                        source_elements.append({"text": " | "})
                    source_elements.append({"text": src['title'][:50], "link": src['url']})
                self.create_rich_block(docx_url, block_type=2,
                                        elements=source_elements,
                                        parent_block_id=parent_block_id, index=idx)
                if idx >= 0:
                    idx += 1
                written += 1
                time.sleep(0.15)

            # 事件概述
            overview = analysis.get('事件概述', '')
            if overview:
                self.create_rich_block(docx_url, block_type=2,
                                        elements=[
                                            {"text": "事件概述：", "bold": True},
                                            {"text": overview},
                                        ],
                                        parent_block_id=parent_block_id, index=idx)
                if idx >= 0:
                    idx += 1
                written += 1
                time.sleep(0.15)

            self.create_document_block(docx_url, block_type=2,
                                        content=f"（基于 {tweet_count} 条 Twitter 讨论分析）",
                                        parent_block_id=parent_block_id, index=idx)
            if idx >= 0:
                idx += 1
            written += 1
            time.sleep(0.15)

            # 讨论维度
            dimensions = analysis.get('讨论维度', [])
            for di, dim in enumerate(dimensions, 1):
                dim_name = dim.get('维度', '')
                opinions = dim.get('观点', [])

                self.create_rich_block(docx_url, block_type=2,
                                        elements=[{"text": f"维度{di}：{dim_name}", "bold": True}],
                                        parent_block_id=parent_block_id, index=idx)
                if idx >= 0:
                    idx += 1
                written += 1
                time.sleep(0.15)

                for opinion in opinions:
                    stance = opinion.get('立场', '')
                    authors = ', '.join(opinion.get('代表博主', []))
                    evidence = opinion.get('佐证', '')

                    self.create_rich_block(docx_url, block_type=12,
                                            elements=[
                                                {"text": stance, "bold": True},
                                                {"text": f"  —— {authors}" if authors else ""},
                                            ],
                                            parent_block_id=parent_block_id, index=idx)
                    if idx >= 0:
                        idx += 1
                    written += 1
                    time.sleep(0.1)

                    if evidence:
                        self.create_document_block(docx_url, block_type=2,
                                                    content=f"    {evidence}",
                                                    parent_block_id=parent_block_id, index=idx)
                        if idx >= 0:
                            idx += 1
                        written += 1
                        time.sleep(0.1)

                    # 引用推文链接
                    ref_links = opinion.get('引用链接', [])
                    if ref_links:
                        link_elements = [{"text": "    来源推文：", "bold": True}]
                        for li, link in enumerate(ref_links):
                            if li > 0:
                                link_elements.append({"text": " | "})
                            link_elements.append({"text": f"推文{li+1}", "link": link})
                        self.create_rich_block(docx_url, block_type=2,
                                                elements=link_elements,
                                                parent_block_id=parent_block_id, index=idx)
                        if idx >= 0:
                            idx += 1
                        written += 1
                        time.sleep(0.1)

            # 舆论总结
            summary = analysis.get('舆论总结', '')
            if summary:
                self.create_rich_block(docx_url, block_type=2,
                                        elements=[
                                            {"text": "📊 舆论总结：", "bold": True},
                                            {"text": summary},
                                        ],
                                        parent_block_id=parent_block_id, index=idx)
                if idx >= 0:
                    idx += 1
                written += 1
                time.sleep(0.15)

            # 热门推文 Top 3
            top_tweets = result.get('top_tweets', [])[:3]
            if top_tweets:
                self.create_rich_block(docx_url, block_type=2,
                                        elements=[{"text": "🔥 热门推文", "bold": True}],
                                        parent_block_id=parent_block_id, index=idx)
                if idx >= 0:
                    idx += 1
                written += 1
                time.sleep(0.15)

                for t in top_tweets:
                    text = t['text'][:200].replace('\n', ' ')
                    self.create_rich_block(docx_url, block_type=12,
                                            elements=[
                                                {"text": f"{t['author']}", "link": t['url'], "bold": True},
                                                {"text": f" (❤{t['favorite_count']} 🔄{t['retweet_count']})  {text}"},
                                            ],
                                            parent_block_id=parent_block_id, index=idx)
                    if idx >= 0:
                        idx += 1
                    written += 1
                    time.sleep(0.1)

            # 空行分隔
            self.create_document_block(docx_url, block_type=2, content="",
                                        parent_block_id=parent_block_id, index=idx)
            if idx >= 0:
                idx += 1
            written += 1
            time.sleep(0.1)

        print(f"  [OK] 写入 {len(opinion_results)} 个事件的 Twitter 舆情分析（共 {written} 个块）")
        return written

    # ==================== 播客转录文档操作 ====================

    def create_folder(self, folder_name: str, parent_token: str = None) -> Optional[str]:
        """
        在飞书云盘创建文件夹

        Args:
            folder_name: 文件夹名称
            parent_token: 父文件夹 token（None 表示根目录）

        Returns:
            新文件夹的 token，失败返回 None
        """
        token = self.get_tenant_token()
        if not token:
            return None

        try:
            url = "https://open.feishu.cn/open-apis/drive/v1/files/create_folder"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            body = {"name": folder_name}
            if parent_token:
                body["folder_token"] = parent_token

            resp = _retry(lambda: requests.post(url, headers=headers, json=body, timeout=30))
            result = resp.json()
            if result.get("code") == 0:
                folder_token = result.get("data", {}).get("token")
                print(f"[OK] 创建文件夹「{folder_name}」: {folder_token}")
                return folder_token
            else:
                print(f"[FAIL] 创建文件夹失败: {result.get('msg')} (code: {result.get('code')})")
                return None
        except Exception as e:
            print(f"[FAIL] 创建文件夹异常: {str(e)}")
            return None

    def create_transcript_document(self, title: str, folder_token: str = None) -> Optional[str]:
        """
        在飞书创建一篇新文档（用于存放播客转录）

        Args:
            title: 文档标题
            folder_token: 存放的文件夹 token（None 表示根目录）

        Returns:
            新文档的 document_id，失败返回 None
        """
        token = self.get_tenant_token()
        if not token:
            return None

        try:
            url = "https://open.feishu.cn/open-apis/docx/v1/documents"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            body = {"title": title}
            if folder_token:
                body["folder_token"] = folder_token

            resp = _retry(lambda: requests.post(url, headers=headers, json=body, timeout=30))
            result = resp.json()
            if result.get("code") == 0:
                doc_id = result.get("data", {}).get("document", {}).get("document_id")
                print(f"[OK] 创建文档「{title}」: {doc_id}")
                return doc_id
            else:
                print(f"[FAIL] 创建文档失败: {result.get('msg')} (code: {result.get('code')})")
                return None
        except Exception as e:
            print(f"[FAIL] 创建文档异常: {str(e)}")
            return None

    def add_document_member(self, document_id: str, email: str, role: str = "full_access") -> bool:
        """
        给文档添加成员权限

        Args:
            document_id: 文档 ID
            email: 用户飞书邮箱
            role: 权限类型 "full_access"=管理者, "edit"=编辑, "view"=查看

        Returns:
            是否成功
        """
        token = self.get_tenant_token()
        if not token:
            return False

        try:
            url = f"https://open.feishu.cn/open-apis/drive/v1/permissions/{document_id}/members"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            params = {"type": "docx", "need_notification": False}
            body = {
                "member_type": "email",
                "member_id": email,
                "perm": role,
            }

            resp = _retry(lambda: requests.post(url, headers=headers, params=params, json=body, timeout=30))
            result = resp.json()
            if result.get("code") == 0:
                print(f"[OK] 已添加成员 {email}（权限: {role}）")
                return True
            else:
                print(f"[FAIL] 添加成员失败: {result.get('msg')} (code: {result.get('code')})")
                return False
        except Exception as e:
            print(f"[FAIL] 添加成员异常: {str(e)}")
            return False

    def set_document_public_permission(self, document_id: str,
                                        link_share_entity: str = "tenant_readable") -> bool:
        """
        设置文档的链接分享权限（L2：组织内获得链接的人可查看）

        Args:
            document_id: 文档 ID
            link_share_entity: tenant_readable=组织内可查看, tenant_editable=组织内可编辑,
                               anyone_readable=互联网可查看, closed=仅受邀请的人
        """
        token = self.get_tenant_token()
        if not token:
            return False

        try:
            url = f"https://open.feishu.cn/open-apis/drive/v2/permissions/{document_id}/public"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            params = {"type": "docx"}
            body = {"link_share_entity": link_share_entity}

            resp = _retry(lambda: requests.patch(url, headers=headers, params=params, json=body, timeout=30))
            result = resp.json()
            if result.get("code") == 0:
                print(f"[OK] 已设置公开权限: {link_share_entity}")
                return True
            else:
                print(f"[FAIL] 设置公开权限失败: {result.get('msg')} (code: {result.get('code')})")
                return False
        except Exception as e:
            print(f"[FAIL] 设置公开权限异常: {str(e)}")
            return False

    def write_transcript_to_document(self, document_id: str, episode: dict,
                                      transcript: str, summary: str) -> bool:
        """
        将播客转录内容写入飞书文档

        Args:
            document_id: 目标文档 ID
            episode: 节目信息 dict（含 title, podcast_name, published, link, audio_url）
            transcript: 转录全文
            summary: AI 总结

        Returns:
            是否成功
        """
        fake_url = f"https://open.feishu.cn/docx/{document_id}"

        try:
            page_block_id = self.get_page_block_id(fake_url)
            if not page_block_id:
                return False

            idx = 0

            # 元信息块
            meta_lines = [
                f"播客：{episode.get('podcast_name', '')}",
                f"发布时间：{episode.get('published', '')}",
            ]
            link = episode.get("link", "")
            if link:
                meta_lines.append(f"节目链接：{link}")

            for line in meta_lines:
                self.create_document_block(fake_url, 2, line, page_block_id, idx)
                idx += 1
                time.sleep(0.1)

            # 分隔线
            self.create_document_block(fake_url, 2, "─" * 40, page_block_id, idx)
            idx += 1

            # 总结标题 + 内容
            self.create_document_block(fake_url, 4, "总结", page_block_id, idx)
            idx += 1
            self.create_document_block(fake_url, 2, summary or "（总结生成失败）", page_block_id, idx)
            idx += 1

            self.create_document_block(fake_url, 2, "─" * 40, page_block_id, idx)
            idx += 1

            # 完整转录标题
            self.create_document_block(fake_url, 4, "完整转录", page_block_id, idx)
            idx += 1

            # 转录内容按行写入（每批 100 行合并为一个段落，减少 API 调用）
            lines = [l for l in transcript.split("\n") if l.strip()]
            chunk_size = 100
            for i in range(0, len(lines), chunk_size):
                chunk = "\n".join(lines[i:i + chunk_size])
                self.create_document_block(fake_url, 2, chunk, page_block_id, idx)
                idx += 1
                time.sleep(0.15)

            print(f"[OK] 转录内容已写入文档 {document_id}")
            return True

        except Exception as e:
            print(f"[FAIL] 写入转录文档失败: {str(e)}")
            return False


def test_knowledge_base():
    """测试知识库读写"""
    kb_url = os.getenv("FEISHU_KNOWLEDGE_BASE_URL", "")
    if not kb_url:
        print("请先设置环境变量 FEISHU_KNOWLEDGE_BASE_URL")
        return
    feishu = FeishuIntegration()
    judgments = feishu.read_knowledge_base(kb_url)
    print(f"读取到 {len(judgments)} 条判断")


def test_document():
    """测试文档操作"""
    docx_url = os.getenv("FEISHU_DAILY_REPORT_URL", "")
    if not docx_url:
        print("请先设置环境变量 FEISHU_DAILY_REPORT_URL")
        return
    feishu = FeishuIntegration()
    info = feishu.get_document_info(docx_url)
    print(f"文档信息: {info}")
    blocks = feishu.get_document_blocks(docx_url)
    print(f"文档块数量: {len(blocks)}")


def main():
    """主函数 - 读取环境变量中的凭证与文档 URL 进行只读连通性测试"""
    test_document()


if __name__ == "__main__":
    main()
