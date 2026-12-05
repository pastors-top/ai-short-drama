# 前端

本目录直接作为 Vue 3 + Vite 前端工程根目录。

## 常用命令

在本目录执行 `npm install` 安装依赖，`npm run dev` 启动开发服务，`npm run build` 执行类型检查和生产构建。在仓库根目录也可以使用 `npm --prefix frontend run build`。

## 目录职责

- `src/app`：应用入口、外壳和路由。
- `src/features`：按业务组织的页面和功能。
- `src/shared`：公共请求、会话基础设施和样式。
- `index.html`、`vite.config.ts`、`tsconfig*.json`：工程入口与构建配置。
- `node_modules`、`dist`：依赖和构建产物，不维护目录说明。

各维护目录使用 `readme.md` 说明职责与依赖边界。静态原型位于 `designs/web-console-prototypes`，不参与应用构建。后端通过 HTTP API 访问，开发代理目标由 `PLATFORM_API_URL` 配置。
