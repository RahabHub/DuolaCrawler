/**
 * 全局加载组件 — 统一骨架屏。
 * Author: Rahab
 */

import { Skeleton, Card } from "antd";

function PageLoading() {
  return (
    <Card>
      <Skeleton active paragraph={{ rows: 8 }} />
    </Card>
  );
}

export default PageLoading;
