# port-sheriff

端口被谁占了？一条命令给出 **PID + 进程名 + 监听地址**，确认后可以当场结束它。Windows / Linux / macOS 同一套命令。

零依赖，只用标准库。

## 它解决什么

本地起服务最常见的翻车现场：

```text
Error: listen EADDRINUSE: address already in use :::8080
```

然后就开始 `netstat -ano | findstr 8080` → 复制 PID → `tasklist | findstr 1234` → `taskkill /PID 1234 /F`，四步手工活。`port-sheriff` 把它压成一步，并且**先看后杀**。

## 特性

- **跨平台**：Windows 解析 `netstat -ano` + `tasklist /FO CSV`；Linux/macOS 优先 `ss -lntup`，没有 `ss` 就退回 `lsof`。
- **默认只看本机监听**：过滤掉外网地址的噪声，`--all` 才显示全部。
- **杀死前先列出来**：`--kill` 会先打印表格再动手，不会盲杀。
- **IPv6 兼容**：`[::]:8080`、`:::8080`、`0.0.0.0:8080` 都能正确取端口。
- **中文输出、纯标准库**：拷到任何一台机器上，`python port_sheriff.py` 就能跑。

## 用法

```bash
# 所有监听端口
python port_sheriff.py

# 谁占了 8080
python port_sheriff.py 8080

# 确认后结束它
python port_sheriff.py 8080 --kill

# 连外网监听一起看
python port_sheriff.py --all
```

输出示例：

```text
  端口  协议       PID  进程                     监听地址
-------------------------------------------------------
  3000  tcp       9124  node.exe                 0.0.0.0
  8080  tcp      15320  python.exe               0.0.0.0
 5432  tcp       4012  postgres.exe             127.0.0.1
```

## 参数

| 参数 | 说明 |
| --- | --- |
| `port` | 只看这个端口 |
| `--kill` | 结束占用者（Windows 用 `taskkill /F`，其他平台发 `SIGTERM`） |
| `--all` | 不过滤监听地址 |

## 边界与取舍

- **只做 TCP 监听**：UDP 占用（DNS、部分游戏服务）不在范围，需要的话改 `netstat -ano -p udp`。
- **`--kill` 不做二次确认**：它是 CLI，交互确认会破坏脚本化；请在敲回车前看清 PID。
- **权限**：结束系统进程或别的用户的进程需要管理员 / sudo，脚本会明确提示失败原因而不是静默。
- **`ss` 无权限时 PID 为空**：普通用户看别人的进程会拿到 `-1`，用 `sudo` 重跑。

## License

MIT
