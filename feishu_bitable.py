#!/usr/bin/env python3
"""
飞书多维表格集成模块
用于将筛选后的新闻写入飞书多维表格
"""

import os
import json
from typing import List, Dict, Any
import lark_oapi as lark
from lark_oapi.api.bitable.v1 import *
import time


class FeishuBitable:
    """飞书多维表格操作类"""

    def __init__(self, app_id: str = None, app_secret: str = None):
        """
        初始化飞书客户端

        Args:
            app_id: 飞书应用 App ID，如果不传则从环境变量 FEISHU_APP_ID 读取
            app_secret: 飞书应用 App Secret，如果不传则从环境变量 FEISHU_APP_SECRET 读取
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

    def parse_bitable_url(self, url: str) -> Dict[str, str]:
        """
        解析飞书多维表格 URL，提取 app_token 和 table_id

        Args:
            url: 飞书多维表格 URL
                例如: https://example.feishu.cn/base/{app_token}?table={table_id}&view={view_id}

        Returns:
            包含 app_token 和 table_id 的字典
        """
        # 从 URL 中提取参数
        # URL 格式: /base/{app_token}?table={table_id}&view={view_id}

        # 提取 app_token (在 /base/ 之后)
        app_token = url.split('/base/')[-1].split('?')[0]

        # 提取 table_id (在 table= 之后)
        table_id = None
        if 'table=' in url:
            table_id = url.split('table=')[-1].split('&')[0]

        return {
            "app_token": app_token,
            "table_id": table_id
        }

    def clear_all_records(self, app_token: str, table_id: str) -> bool:
        """
        清空多维表格中的所有记录

        Args:
            app_token: 多维表格的 app_token
            table_id: 表格 ID

        Returns:
            是否成功
        """
        try:
            print(f"\n正在清空飞书多维表格...")

            # 先获取所有记录
            list_request = ListAppTableRecordRequest.builder() \
                .app_token(app_token) \
                .table_id(table_id) \
                .page_size(500) \
                .build()

            list_response = self.client.bitable.v1.app_table_record.list(list_request)

            if not list_response.success():
                print(f"✗ 获取记录列表失败: {list_response.msg}")
                return False

            if not list_response.data.items:
                print("✓ 表格已经是空的")
                return True

            # 批量删除所有记录
            record_ids = [item.record_id for item in list_response.data.items]
            print(f"找到 {len(record_ids)} 条记录，正在批量删除...")

            # 使用批量删除 API，每次最多删除 500 条
            batch_size = 500
            deleted_count = 0

            for i in range(0, len(record_ids), batch_size):
                batch_ids = record_ids[i:i + batch_size]

                try:
                    # 尝试使用批量删除 API
                    from lark_oapi.api.bitable.v1 import BatchDeleteAppTableRecordRequest, BatchDeleteAppTableRecordRequestBody

                    batch_delete_request = BatchDeleteAppTableRecordRequest.builder() \
                        .app_token(app_token) \
                        .table_id(table_id) \
                        .request_body(BatchDeleteAppTableRecordRequestBody.builder()
                                      .records(batch_ids)
                                      .build()) \
                        .build()

                    batch_delete_response = self.client.bitable.v1.app_table_record.batch_delete(batch_delete_request)

                    if batch_delete_response.success():
                        deleted_count += len(batch_ids)
                        print(f"已删除 {deleted_count}/{len(record_ids)} 条记录...")
                    else:
                        print(f"✗ 批量删除失败: {batch_delete_response.msg}，尝试逐条删除...")
                        # 降级为逐条删除
                        for record_id in batch_ids:
                            delete_request = DeleteAppTableRecordRequest.builder() \
                                .app_token(app_token) \
                                .table_id(table_id) \
                                .record_id(record_id) \
                                .build()
                            self.client.bitable.v1.app_table_record.delete(delete_request)
                            deleted_count += 1
                        time.sleep(0.1)

                except Exception as e:
                    print(f"批量删除异常: {e}，尝试逐条删除...")
                    # 降级为逐条删除
                    for record_id in batch_ids:
                        delete_request = DeleteAppTableRecordRequest.builder() \
                            .app_token(app_token) \
                            .table_id(table_id) \
                            .record_id(record_id) \
                            .build()
                        self.client.bitable.v1.app_table_record.delete(delete_request)
                        deleted_count += 1
                        time.sleep(0.05)

            print(f"✓ 成功清空 {deleted_count} 条记录")
            return True

        except Exception as e:
            print(f"\n✗ 清空表格失败: {str(e)}")
            return False

    def get_tenant_token(self) -> str:
        """获取 tenant_access_token"""
        import requests
        try:
            token_url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
            token_resp = requests.post(token_url, json={
                "app_id": self.app_id,
                "app_secret": self.app_secret
            })
            return token_resp.json().get("tenant_access_token", "")
        except Exception as e:
            print(f"✗ 获取 tenant_access_token 失败: {str(e)}")
            return ""

    def create_view(self, app_token: str, table_id: str, view_name: str = None) -> str:
        """
        创建新的表格视图

        Args:
            app_token: 多维表格的 app_token
            table_id: 表格 ID
            view_name: 视图名称，默认使用当前日期时间

        Returns:
            新创建的视图 ID，失败返回空字符串
        """
        import requests
        from datetime import datetime

        if not view_name:
            view_name = datetime.now().strftime("%Y-%m-%d %H:%M")

        try:
            token = self.get_tenant_token()
            if not token:
                print("✗ 获取 token 失败，无法创建视图")
                return ""

            url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/views"
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json"
            }
            data = {
                "view_name": view_name,
                "view_type": "grid"  # 表格视图
            }

            response = requests.post(url, headers=headers, json=data)
            result = response.json()

            if result.get("code") == 0:
                view_id = result.get("data", {}).get("view", {}).get("view_id", "")
                print(f"✓ 创建新视图成功: {view_name} (ID: {view_id})")
                return view_id
            else:
                print(f"✗ 创建视图失败: {result.get('msg')} (code: {result.get('code')})")
                return ""

        except Exception as e:
            print(f"✗ 创建视图失败: {str(e)}")
            return ""

    def add_records(self, app_token: str, table_id: str, records: List[Dict[str, Any]]) -> bool:
        """
        批量添加记录到飞书多维表格

        Args:
            app_token: 多维表格的 app_token
            table_id: 表格 ID
            records: 记录列表，每个记录是一个字典，格式如：
                {
                    "url": "https://example.com",
                    "title": "新闻标题",
                    "tag": "AI_Technology",
                    "summary": "新闻摘要"
                }

        Returns:
            是否成功
        """
        try:
            print(f"\n正在写入飞书多维表格...")
            print(f"App Token: {app_token}")
            print(f"Table ID: {table_id}")
            print(f"记录数: {len(records)}")

            # 转换记录格式为飞书多维表格 API 需要的格式
            # 飞书多维表格的字段格式: {"fields": {"字段名": "值"}}

            for idx, record in enumerate(records, 1):
                # 构建字段数据
                # 注意：字段名需要与飞书多维表格中的字段名完全一致
                url_value = record.get("url", "")

                # 尝试两种 URL 格式，根据字段类型自动适配
                # 如果字段是"URL"类型，使用对象格式；如果是"文本"类型，使用字符串
                fields = {
                    "标题": record.get("title", ""),
                    "tag": record.get("tag", ""),
                    "url": url_value,  # 先尝试文本格式
                    "总结": record.get("summary", "")
                }

                # 创建请求
                request = CreateAppTableRecordRequest.builder() \
                    .app_token(app_token) \
                    .table_id(table_id) \
                    .request_body(AppTableRecord.builder()
                                  .fields(fields)
                                  .build()) \
                    .build()

                # 发送请求
                response = self.client.bitable.v1.app_table_record.create(request)

                # 检查响应
                if not response.success():
                    print(f"✗ 第 {idx} 条记录写入失败: {response.msg}")
                    print(f"  错误码: {response.code}")
                    print(f"  记录: {record.get('title', '')}")
                    continue

                print(f"✓ 第 {idx}/{len(records)} 条记录写入成功: {record.get('title', '')[:50]}...")

            print(f"\n所有记录写入完成！")
            return True

        except Exception as e:
            print(f"\n✗ 写入飞书多维表格失败: {str(e)}")
            return False

    def write_news_to_bitable(self, bitable_url: str, news_list: List[Dict[str, Any]], clear_before_write: bool = False, create_new_view: bool = True) -> bool:
        """
        将新闻列表写入飞书多维表格

        Args:
            bitable_url: 飞书多维表格 URL
            news_list: 新闻列表
            clear_before_write: 是否在写入前清空表格（默认为 False）
            create_new_view: 是否创建新视图（默认为 True）

        Returns:
            是否成功
        """
        from datetime import datetime

        # 解析 URL
        params = self.parse_bitable_url(bitable_url)
        app_token = params["app_token"]
        table_id = params["table_id"]

        if not app_token or not table_id:
            print("✗ 无法从 URL 中解析 app_token 或 table_id")
            return False

        # 创建新视图（以当前日期时间命名，确保唯一）
        if create_new_view:
            view_name = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            view_id = self.create_view(app_token, table_id, view_name)
            if view_id:
                print(f"  新视图已创建: view_id={view_id}")

        # 如果需要，先清空表格
        if clear_before_write:
            self.clear_all_records(app_token, table_id)

        # 写入记录
        return self.add_records(app_token, table_id, news_list)


def main():
    """测试函数"""
    # 测试解析 URL
    test_url = os.getenv("FEISHU_BITABLE_URL", "")
    if not test_url:
        print("请先设置环境变量 FEISHU_BITABLE_URL")
        return

    bitable = FeishuBitable()
    params = bitable.parse_bitable_url(test_url)

    print("解析结果:")
    print(f"  App Token: {params['app_token']}")
    print(f"  Table ID: {params['table_id']}")

    # 测试写入
    test_records = [
        {
            "url": "https://test.com/news1",
            "title": "测试新闻1",
            "tag": "AI_Technology",
            "summary": "这是一条测试新闻"
        }
    ]

    bitable.write_news_to_bitable(test_url, test_records)


if __name__ == "__main__":
    main()
