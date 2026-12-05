# 数据库与基础服务

`docker-compose.yml` 默认仅发布回环地址，适用于服务端本机访问。Windows 后端连接另一台服务器时，还需要发布服务器的局域网地址。

在数据库服务器上设置 `POSTGRES_LAN_ADDRESS` 为服务器局域网 IP，并加载 `docker-compose.lan.yml`：

```sh
POSTGRES_LAN_ADDRESS=192.168.95.100 docker compose --env-file .env --env-file versions.env -f docker-compose.yml -f docker-compose.lan.yml up -d postgres
```

该覆盖文件增加局域网绑定，并保留基础文件的回环入口。不要通过删除数据卷来重建数据库。密码放在服务器私有 `.env`，不写入 Compose 源文件。

本项目 Windows 后端当前连接 `192.168.95.100:15433/postgres`。数据库凭据由环境变量或 `backend/.env.properties` 提供。本机不需要安装 PostgreSQL 服务。
