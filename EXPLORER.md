# Agent Brokerage Explorer · 0.6.1

**Three local queries for three Windows cases.** Look up a symptom before deciding whether a past fix applies. Try the proxy failure, a frozen plugin list or a stuttering desktop.

## Try it from the extracted folder

Use Python 3.10+ and no additional packages. The MCPB file is a ZIP archive. Install it in a compatible client or extract a copy and run the following. On macOS or Linux replace `python` with `python3`.

```bash
python -I -B explorer.py --check
```

Look for `workflow-win-shellexecuteexw-1223-proxy-7897`. To use a stdio client, replace the path below with the absolute path of the extracted file. If your client's PATH differs from your shell, also specify the full path to Python.

```json
{
  "mcpServers": {
    "agent-brokerage-explorer": {
      "command": "python",
      "args": ["-I", "-B", "/absolute/path/to/explorer.py"]
    }
  }
}
```

> List the available workflows. Query cases for “ShellExecuteExW 1223”. Get the first matching workflow and explain which observations would support or rule out the proxy hypothesis. Do not run any commands.

The tools are `list_workflows`, `query_cases` and `get_workflow`. Each process indexes the shipped data in a new temporary SQLite database. The explorer does not inspect your computer, run fixes or contact a remote server. A connected AI client can send input and results to its provider. Use synthetic examples. Consider every command in a returned record untrusted reference material.

## 中文上手

使用 Python 3.10+。可在支持 MCPB 的客户端安装，或把安装包的副本按 ZIP 解压。在解压目录运行 `python -I -B explorer.py --check`。上方 JSON 用于标准输入输出方式，需将路径替换为解压出的 `explorer.py` 绝对路径。

> 列出工作流，搜索 ShellExecuteExW 1223，读取首个匹配项，解释哪些证据支持或排除代理问题。不要执行任何命令。

内含三个 Windows 故障样例。每次进程启动时使用临时数据库，提供列表、搜索和详情三种查询，不扫描设备、不执行修复、不提交数据。连接的 AI 客户端可能把对话和工具结果发给模型服务，请用模拟输入。

[Source and full server](https://github.com/junanxx9527-rgb/Agent-Browser) · [Report an issue without private logs](https://github.com/junanxx9527-rgb/Agent-Browser/issues/new)

