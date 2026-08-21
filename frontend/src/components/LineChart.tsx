/**
 * 按需加载的无障碍折线图容器。
 * Author: Rahab
 */

import type { CSSProperties } from "react";
import ReactEChartsCoreImport from "echarts-for-react/lib/core";
import * as echarts from "echarts/core";
import type { EChartsCoreOption } from "echarts/core";
import { LineChart } from "echarts/charts";
import {
  AriaComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

const ReactEChartsCore = (
  ReactEChartsCoreImport as unknown as {
    default?: typeof ReactEChartsCoreImport;
  }
).default ?? ReactEChartsCoreImport;

echarts.use([
  LineChart,
  AriaComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
]);

interface LineChartViewProps {
  option: EChartsCoreOption;
  style?: CSSProperties;
}

export default function LineChartView({ option, style }: LineChartViewProps) {
  return (
    <ReactEChartsCore
      echarts={echarts}
      option={{ aria: { enabled: true }, ...option }}
      style={style}
      notMerge
      lazyUpdate
    />
  );
}
