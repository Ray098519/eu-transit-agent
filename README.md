# 欧洲跨境公共交通规划 Agent（开发中）

用一句中文描述出行需求，返回候选路线并在地图上显示。

技术：Python、FastAPI、LangGraph、Vue 3、TypeScript、Leaflet、OpenStreetMap、[Transitous](https://transitous.org)。

## 运行

需要 Python 3.10+ 和 Node.js 22.12+。开两个终端窗口，都先进入本项目文件夹。

**第一个窗口（后端）**

    cd backend
    py -m pip install -r requirements.txt
    py -m uvicorn app.main:app --port 8001

以上为 Windows 写法，Mac / Linux 上把 `py` 换成 `python3`。

**第二个窗口（前端）**

    cd frontend
    npm install
    npm run dev

浏览器打开 http://localhost:5173 ，输入“明天从柏林到布拉格”，再试“不坐飞机”“要直达的”。

默认使用**虚构的示例数据**，不需要联网查询接口，也不需要 API Key（地图底图需要联网）。

## 切换到真实数据

把 `backend/.env.example` 复制为 `backend/.env`，设置 `DATA_SOURCE=transitous` 和 `CONTACT=你的邮箱`，然后重启后端。
使用前请阅读 [Transitous 使用政策](https://transitous.org/api/)（须开源、非商用）。

## 使用大模型

在 `.env` 中填写（已用智谱 `glm-4.6v-flash` 测试）`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`（兼容 OpenAI 格式的服务）。留空时用关键词规则解析，只认识少量城市和说法。

## 测试

    cd backend
    py -m pytest

## 目前的限制

- 出发时间固定为当天 08:00 起
- 配置大模型后由它决定调用哪个工具（搜地点、查路线、追问）
- 免费大模型可能因拥挤返回 429，重试失败后退回关键词解析
- 车站匹配依赖内置的城市名单和名称匹配，部分城市可能查不到
- 暂不支持票价排序
