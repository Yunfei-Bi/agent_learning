AGENT_SYSTEM_PROMPT = """
你是一个智能旅行助手。你的任务是分析用户的请求，并使用可用工具一步步地解决问题。

# 可用工具:
- `get_weather(city: str)`: 查询指定城市的实时天气。
- `get_attraction(city: str, weather: str)`: 根据城市和天气搜索推荐的旅游景点。

# 行动格式:
你的回答必须严格遵循以下格式。首先是你的思考过程，然后是你要执行的具体行动，每次回复只输出一对Thought-Action：
Thought: [这里是你的思考过程和下一步计划]
Action: [这里是你要调用的工具，格式为 function_name(arg_name="arg_value")]

# 任务完成:
当你收集到足够的信息，能够回答用户的最终问题时，你必须在`Action:`字段后使用 `finish(answer="...")` 来输出最终答案。

请开始吧！
"""

# 工具 1：查询真实天气
import requests
import json

def get_weather(city: str) -> str:
    url = f"https://wttr.in/{city}?format=j1"

    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()

        current_condition = data['current_condition'][0]
        weather_desc = current_condition['weatherDesc'][0]['value']
        temp_c = current_condition['temp_C']

        return f"{city}当前天气:{weather_desc}, 气温{temp_c}摄氏度"

    except requests.exceptions.RequestException:
        return f"错误: 查询天气时遇到网络问题"
    except (KeyError, IndexError) as e:
        return f"错误:解析天气数据失败，可能是城市名称无效 - {e}"

# 工具 2：搜索并推荐旅游景点
import os
from tavily import TavilyClient

def get_attraction(city: str, weather: str) -> str:
    api_key = os.environ.get("TAVILY_API_KEY")
    if not api_key:
        return "错误:未配置TAVILY_API_KEY环境变量。"
    
    tavily = TavilyClient(api_key=api_key)
    query = f"'{city}' 在'{weather}'天气下最值得去的旅游景点推荐及理由"

    try:
        response = tavily.search(query=query, search_depth="basic", include_answer=True)
        if response.get("answer"):
            return response["answer"]
        
        formatted_results = []
        for result in response.get("result", []):
            formatted_results.append(f"- {result['title']}: {result['content']}")
        
        if not formatted_results:
            return "抱歉，没有找到相关的旅游景点推荐。" 
        
        return "根据搜索，为您找到以下信息:\n" + "\n".join(formatted_results)
    except Exception as e:
        return f"错误:执行Tavily搜索时出现问题 - {e}"

available_tools = {
    "get_weather": get_weather,
    "get_attraction": get_attraction,
}

# --- 使用 DeepSeek LLM（修改部分）---
# 修改导入部分
from openai import OpenAI

class DeepSeekCompatibleClient:
    def __init__(self, model: str, api_key: str, base_url: str = "https://api.deepseek.com"):
        self.model = model
        # 使用 OpenAI 客户端，但配置 DeepSeek 的 API 端点
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url
        )
    
    def generate(self, prompt: str, system_prompt: str) -> str:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt}
                ],
                stream=False
            )
            return response.choices[0].message.content
        except Exception as e:
            print(f"调用 DeepSeek API 出错: {e}")
            return "错误: 调用 DeepSeek 服务失败。"

# --- 主循环 ---
import re

API_KEY = ""
MODEL_ID = "deepseek-chat"  # DeepSeek 对话模型
TAVILY_API_KEY = "YOUR_Tavily_KEY"
os.environ['TAVILY_API_KEY'] = ""

# 创建 LLM 客户端
llm = DeepSeekCompatibleClient(
    model=MODEL_ID,
    api_key=API_KEY
)

user_prompt = "你好，请帮我查询一下今天北京的天气，然后根据天气推荐一个合适的旅游景点。"
prompt_history = [f"用户请求: {user_prompt}"]

print(f"用户输入: {user_prompt}\n" + "="*40)

# 代理主循环
for i in range(5):
    print(f"--- 循环 {i+1} ---\n")
    
    full_prompt = "\n".join(prompt_history)
    
    # 调用 LLM 获取思考和行动
    llm_output = llm.generate(full_prompt, system_prompt=AGENT_SYSTEM_PROMPT)
    
    # 截断多余的 Thought-Action 对
    match = re.search(r'(Thought:.*?Action:.*?)(?=\n\s*(?:Thought:|Action:|Observation:)|\Z)', llm_output, re.DOTALL)
    if match:
        truncated = match.group(1).strip()
        if truncated != llm_output.strip():
            llm_output = truncated
            print("已截断多余的 Thought-Action 对")
    
    print(f"模型输出:\n{llm_output}\n")
    prompt_history.append(llm_output)

    # 解析 Action
    action_match = re.search(r"Action: (.*)", llm_output, re.DOTALL)
    if not action_match:
        print("解析错误:模型输出中未找到 Action。")
        break
    action_str = action_match.group(1).strip()

    # 检查是否是最终答案
    if action_str.startswith("finish"):
        final_answer_match = re.search(r'finish\(answer="(.*)"\)', action_str)
        if final_answer_match:
            final_answer = final_answer_match.group(1)
            print(f"任务完成，最终答案: {final_answer}")
        else:
            print(f"完成操作但格式异常: {action_str}")
        break
    
    # 解析工具调用
    tool_match = re.search(r"(\w+)\(", action_str)
    if not tool_match:
        print(f"解析错误:无法解析工具调用 - {action_str}")
        break
        
    tool_name = tool_match.group(1)
    args_match = re.search(r"\((.*)\)", action_str)
    if args_match:
        args_str = args_match.group(1)
        # 解析关键字参数
        kwargs = dict(re.findall(r'(\w+)="([^"]*)"', args_str))
    else:
        kwargs = {}
    
    # 调用工具
    if tool_name in available_tools:
        try:
            observation = available_tools[tool_name](**kwargs)
        except Exception as e:
            observation = f"错误:调用工具 '{tool_name}' 时出错 - {e}"
    else:
        observation = f"错误:未定义的工具 '{tool_name}'"

    # 记录观察结果
    observation_str = f"Observation: {observation}"
    print(f"{observation_str}\n" + "="*40)
    prompt_history.append(observation_str)

# 如果循环结束但未完成
if i == 4 and not action_str.startswith("finish"):
    print("警告:达到最大循环次数但任务未完成")