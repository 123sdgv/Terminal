# Windows 安装与启动

假设当前旧清理版位于：

```text
D:\各种小项目\Terminal\private_ai_terminal_frontend_cleanup_stage1
```

## 1. 解压为新的同级文件夹

不要覆盖旧目录。解压后应为：

```text
D:\各种小项目\Terminal\private_ai_terminal_frontend_rewrite_stage2
```

## 2. 复制旧 `.env`

先停止旧服务器，然后打开 PowerShell：

```powershell
Copy-Item `
  "D:\各种小项目\Terminal\private_ai_terminal_frontend_cleanup_stage1\.env" `
  "D:\各种小项目\Terminal\private_ai_terminal_frontend_rewrite_stage2\.env"
```

这会继续使用原来的 `PTA_DATA_DIR`、数据库和 API Key 安全存储。不要复制旧源码，也不要复制旧 `.venv`。

## 3. 首次安装

```powershell
cd "D:\各种小项目\Terminal\private_ai_terminal_frontend_rewrite_stage2"
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python scripts\db_manage.py upgrade
```

没有 `py -3.11` 时，把创建虚拟环境命令改为：

```powershell
python -m venv .venv
```

## 4. 启动

```powershell
python scripts\run_dev.py
```

浏览器打开：

```text
http://127.0.0.1:8000/
```

不要再打开旧地址：

```text
/static/v4_frontend_backend_adapter.html
```

第一次打开建议按 `Ctrl + F5` 强制刷新。

## 5. 以后启动

```powershell
cd "D:\各种小项目\Terminal\private_ai_terminal_frontend_rewrite_stage2"
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python scripts\run_dev.py
```

停止服务：在 PowerShell 中按 `Ctrl + C`。
