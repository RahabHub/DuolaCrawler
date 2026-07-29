/**
 * 简易词云组件 — HTML5 Canvas 螺旋布局。
 * 不依赖第三方库，稳定可靠。
 * Author: Rahab
 */

import { useRef, useEffect } from "react";

interface Word {
  text: string;
  value: number;
}

interface Props {
  words: Word[];
  width?: number;
  height?: number;
}

const COLORS = ["#1677ff", "#e74c3c", "#52c41a", "#fa8c16", "#722ed1", "#13c2c2", "#eb2f96"];

function WordCloud({ words, width = 500, height = 260 }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || words.length === 0) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    ctx.scale(dpr, dpr);

    ctx.clearRect(0, 0, width, height);

    const maxVal = words[0].value;
    const minVal = words[words.length - 1].value;
    const placed: { x: number; y: number; w: number; h: number }[] = [];

    const fontSize = (v: number) => Math.max(12, Math.min(38, 12 + ((v - minVal) / Math.max(maxVal - minVal, 1)) * 26));

    for (const w of words) {
      const size = fontSize(w.value);
      const color = COLORS[Math.floor(Math.random() * COLORS.length)];
      const angle = (Math.random() - 0.5) * 0.5; // ±0.25 rad ≈ ±14°

      ctx.font = `${size}px "PingFang SC", "Microsoft YaHei", sans-serif`;
      ctx.fillStyle = color;
      const metrics = ctx.measureText(w.text);
      const tw = metrics.width + 6;
      const th = size + 4;

      let cx = width / 2 + (Math.random() - 0.5) * 60;
      let cy = height / 2 + (Math.random() - 0.5) * 20;
      let placed_ok = false;

      for (let r = 1; r < Math.max(width, height); r += 3) {
        for (let a = 0; a < Math.PI * 2; a += 0.3) {
          const tx = width / 2 + Math.cos(a) * r - tw / 2;
          const ty = height / 2 + Math.sin(a) * r * 0.6 - th / 2;
          const overlaps = placed.some(
            (p) => tx < p.x + p.w && tx + tw > p.x && ty < p.y + p.h && ty + th > p.y
          );
          if (!overlaps) {
            cx = tx;
            cy = ty;
            placed_ok = true;
            break;
          }
        }
        if (placed_ok) break;
      }

      if (placed_ok) {
        ctx.save();
        ctx.translate(cx + tw / 2, cy + th / 2);
        ctx.rotate(angle);
        ctx.fillText(w.text, -tw / 2 + 3, -th / 2 + size * 0.8);
        ctx.restore();
        placed.push({ x: cx, y: cy, w: tw, h: th });
      }
    }
  }, [words, width, height]);

  if (words.length === 0) return null;

  return <canvas ref={canvasRef} style={{ width: "100%", height: "auto" }} />;
}

export default WordCloud;
