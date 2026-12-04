"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, returns

# returns 提供 /api/returns/* 固定路径，先注册以免被资源路由的动态段抢先匹配
ROUTERS = [returns, resource]
