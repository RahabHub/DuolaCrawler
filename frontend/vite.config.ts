/**
 * 前端构建与依赖分包配置。
 * Author: Rahab
 */

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          const moduleId = id.replaceAll("\\", "/");
          if (!moduleId.includes("node_modules")) return undefined;
          if (moduleId.includes("/zrender/")) return "charts-renderer";
          if (moduleId.includes("/echarts/lib/chart/")) return "charts-series";
          if (moduleId.includes("/echarts/lib/component/")) return "charts-components";
          if (moduleId.includes("/echarts/")) return "charts-core";
          if (moduleId.includes("react-markdown") || moduleId.includes("remark-") || moduleId.includes("micromark")) return "markdown";
          const antdPart = moduleId.split("/antd/es/")[1]?.split("/")[0];
          if (antdPart) return `antd-${antdPart}`;
          if (moduleId.includes("/@ant-design/")) return "design-foundation";
          const rcPackage = moduleId.match(/\/node_modules\/(rc-[^/]+)/)?.[1];
          if (rcPackage) return `ui-${rcPackage}`;
          if (moduleId.includes("react") || moduleId.includes("scheduler")) return "react-runtime";
          return "vendor";
        },
      },
    },
  },
});
