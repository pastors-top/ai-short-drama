# 视觉基线资产 · styles

基线来源：`.doc/开发计划/前端工作台与视觉基线-说明.md:43-49`（2026-11-09 16:25 冻结），派单 `.temp/agents-20261110/dispatch-W1-R3-visual-baseline.md` 第 1 段逐字照抄。

调性：克制 · 专业 · 高密度信息。

## 本段交付文件

| 文件 | 说明 |
| --- | --- |
| `src/shared/styles/tokens.css` | 视觉基线变量：字体栈、字号、间距、圆角、配色、阴影、动效 |
| `src/shared/styles/bento.css` | Bento 12 列栅格与三类卡片密度 |
| `src/shared/styles/readme.md` | 本文件 |
| `designs/web-console-prototypes/templates/four-states.html` | 四态静态骨架（loading / empty / error / success） |

## 基线常量（逐字冻结）

| 项 | 值 |
| --- | --- |
| 中文长文字体 | `霞鹜文楷 / LXGW WenKai` |
| 界面字体 | `IBM Plex Sans` + `IBM Plex Mono` |
| 浅底 | `oklch(0.97 0.008 250)` |
| 深底 | `oklch(0.20 0.015 250)` |
| 主强调 | `oklch(0.62 0.14 250)` |
| 字号 | `clamp()` 流体 12 / 14 / 16 / 20 / 28 |
| 间距 | 4 / 8 / 12 / 16 / 24 / 32 |
| 栅格 | Bento 12 列；大卡跨 6、中卡跨 4、小格跨 3 |
| 卡片圆角 | 16 / 12 / 8px |
| 动效 | 仅状态变化用 ease-out-quart；`prefers-reduced-motion` 降级 |

## 变量命名表

### 字体

| 变量 | 值 |
| --- | --- |
| `--font-longform` | `"LXGW WenKai", "霞鹜文楷", serif` |
| `--font-ui` | `"IBM Plex Sans", sans-serif` |
| `--font-mono` | `"IBM Plex Mono", monospace` |
| `--font-feature-numeric` | `"tnum" 1, "lnum" 1` |

### 字号 / 行高 / 字重

| 变量 | 对应基准 |
| --- | --- |
| `--font-size-100` | 12 |
| `--font-size-200` | 14 |
| `--font-size-300` | 16 |
| `--font-size-400` | 20 |
| `--font-size-500` | 28 |
| `--line-height-longform` | 1.75 |
| `--line-height-ui` | 1.5 |
| `--line-height-tight` | 1.25 |
| `--font-weight-regular` | 400 |
| `--font-weight-medium` | 500 |
| `--font-weight-semibold` | 600 |

### 间距 / 圆角

| 变量 | 值 |
| --- | --- |
| `--space-1` | 4px（`0.25rem`） |
| `--space-2` | 8px（`0.5rem`） |
| `--space-3` | 12px（`0.75rem`） |
| `--space-4` | 16px（`1rem`） |
| `--space-6` | 24px（`1.5rem`） |
| `--space-8` | 32px（`2rem`） |
| `--radius-lg` | 16px（`1rem`） |
| `--radius-md` | 12px（`0.75rem`） |
| `--radius-sm` | 8px（`0.5rem`） |

### 配色

| 变量 | 含义 |
| --- | --- |
| `--color-bg` | 页面底色，`light-dark()` 双套 |
| `--color-surface` | 卡片底色 |
| `--color-surface-raised` | 抬升层底色 |
| `--color-border` | 默认描边 |
| `--color-border-strong` | 强描边 |
| `--color-text` | 正文 |
| `--color-text-muted` | 次要文本 |
| `--color-text-subtle` | 最弱文本 |
| `--color-accent` | 主强调 `oklch(0.62 0.14 250)` |
| `--color-accent-contrast` | 强调色上的文字 |
| `--color-accent-soft` | 强调色 `color-mix()` 派生底 |
| `--color-success` / `--color-warning` / `--color-danger` | 语义色基值 |
| `--color-success-soft` / `--color-warning-soft` / `--color-danger-soft` | 语义色 `color-mix()` 派生底 |
| `--color-success-border` / `--color-warning-border` / `--color-danger-border` | 语义色 `color-mix()` 派生描边 |

### 阴影 / 焦点 / 动效 / 布局

| 变量 | 含义 |
| --- | --- |
| `--shadow-card` | 单层低透明卡片阴影 |
| `--shadow-card-raised` | 单层低透明抬升阴影 |
| `--focus-ring-width` / `--focus-ring-offset` | 焦点环宽度与偏移 |
| `--motion-ease` | `cubic-bezier(0.165, 0.84, 0.44, 1)`（ease-out-quart），reduced-motion 下为 `linear` |
| `--motion-duration-fast` / `--motion-duration-base` / `--motion-duration-slow` | 120 / 180 / 260ms，reduced-motion 下归零 |
| `--grid-columns` | 12 |
| `--content-max-width` | 96rem |

### 栅格类

| 类 | 行为 |
| --- | --- |
| `.bento-grid` | `repeat(12, minmax(0, 1fr))`，`gap: var(--space-4)` |
| `.bento-card` | 卡片基类（描边 / 底色 / 单层阴影） |
| `.bento-card--lg` | 跨 6 列，圆角 `--radius-lg` |
| `.bento-card--md` | 跨 4 列，圆角 `--radius-md` |
| `.bento-card--sm` | 跨 3 列，圆角 `--radius-sm` |

## 状态

本目录维护运行时共用的视觉令牌、布局和工作台样式；由应用入口和页面引用，不依赖业务页面。历史基线交付说明保留在上文。
