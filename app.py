import streamlit as st
import json
import os
import re  # 保留正则，作为最后防线
from openai import OpenAI
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from tool import calc_exercise_calories

st.set_page_config(page_title="全能 AI 私教", page_icon="🏋️")
st.title("🏋️ 全能 AI 私教 ")

# 尝试从后台 Secrets 读取，读不到则显示输入框
try:
    api_key = st.secrets["ZHIPU_API_KEY"]
except:
    with st.sidebar:
        st.header("设置")
        api_key = st.text_input("请输入智谱 API Key", type="password")

if not api_key:
    st.info("请先在左侧输入 API Key！")
    st.stop()

# 换回智谱接口
client = OpenAI(
    api_key=api_key, 
    base_url="https://open.bigmodel.cn/api/paas/v4/" 
)

# ================= 1. 升级版：TF-IDF 本地向量检索 =================
@st.cache_resource(show_spinner="正在构建本地向量索引...")
def init_rag_engine():
    try:
        if not os.path.exists("data/book.md"): return None, None, []
        with open("data/book.md", "r", encoding="utf-8") as f:
            text = f.read()
        
        # 按段落切片
        paragraphs = [p.strip() for p in text.split("\n\n") if len(p.strip()) > 10]
        
        # 🚨 核心：使用 TF-IDF 算法把文字变成向量矩阵
        vectorizer = TfidfVectorizer()
        tfidf_matrix = vectorizer.fit_transform(paragraphs)
        
        return vectorizer, tfidf_matrix, paragraphs
    except Exception as e:
        return None, None, []

def vector_search(query, top_k=2):
    vectorizer, tfidf_matrix, paragraphs = init_rag_engine()
    if vectorizer is None or tfidf_matrix is None: return ""
    
    # 将用户的提问也变成向量
    query_vec = vectorizer.transform([query])
    
    # 计算“用户提问”与“书籍段落”的余弦相似度
    similarities = cosine_similarity(query_vec, tfidf_matrix).flatten()
    
    # 找到相似度最高的前 2 个段落索引
    top_indices = similarities.argsort()[-top_k:][::-1]
    
    # 如果最高相似度大于0.05，说明匹配到了
    if similarities[top_indices[0]] > 0.05:
        return "\n".join([paragraphs[i] for i in top_indices])
    
    return ""

# =======================================================

tools = [
    {
        "type": "function", 
        "function": {
            "name": "calc_exercise_calories", 
            "description": "计算运动消耗。必须传入运动类型、时长、体重、坡度和速度", 
            "parameters": {
                "type": "object", 
                "properties": {
                    "exercise_type": {"type": "string"}, 
                    "duration_min": {"type": "number"}, 
                    "weight": {"type": "number"}, 
                    "incline": {"type": "number"}, 
                    "speed": {"type": "number"}
                }, 
                "required": ["exercise_type", "duration_min", "weight"]
            }
        }
    }
]

if "messages" not in st.session_state:
    st.session_state.messages = []

# UI 渲染优化：只渲染人类对话，防止绿框重复
for msg in st.session_state.messages:
    role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", None)
    content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)
    if role in ["user", "assistant"] and isinstance(content, str):
        with st.chat_message(role):
            st.markdown(content)

if prompt := st.chat_input("今天练了什么？或者想问书上怎么说的？"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.spinner("教练思考中..."):
        # 调用 TF-IDF 检索
        context = vector_search(prompt)
        
        system_prompt = (
            f"你是一个专业的健身和营养教练。请优先根据以下参考资料回答问题：\n{context}\n\n"
            f"【最高指令】：\n"
            f"1. 如果用户询问运动消耗，你必须调用 calc_exercise_calories 工具！\n"
            f"2. 如果用户询问食物的热量，请直接使用你自带的常识估算。"
        )
        current_messages = [{"role": "system", "content": system_prompt}] + st.session_state.messages

        try:
            # 用回永久免费的 glm-4-flash
            response = client.chat.completions.create(
                model="glm-4-flash", 
                messages=current_messages, 
                tools=tools,
                tool_choice="auto" 
            )
            response_msg = response.choices[0].message
            
            if response_msg.tool_calls:
                current_messages.append(response_msg)
                
                for tool_call in response_msg.tool_calls:
                    try:
                        args = json.loads(tool_call.function.arguments)
                    except:
                        args = {}
                        
                    res = ""
                    if tool_call.function.name == "calc_exercise_calories":
                        ex_type = args.get("exercise_type", "快走")
                        dur = args.get("duration_min", 30)
                        wt = args.get("weight", 70)
                        inc = args.get("incline", 0)
                        spd = args.get("speed", 0)
                        
                        # 👇 核心防线：强行正则提取（保证大模型偷懒时数据也对）
                        if "爬坡" in prompt or "跑步" in prompt:
                            ex_type = "爬坡"
                        if "坡度" in prompt:
                            match = re.search(r'坡度(\d+)', prompt)
                            if match: inc = int(match.group(1))
                        if "速度" in prompt:
                            match = re.search(r'速度([\d\.]+)', prompt)
                            if match: spd = float(match.group(1))
                            
                        res = calc_exercise_calories(ex_type, dur, wt, inc, spd)
                    
                    st.success(f"📊 数据核对：{res}")
                    
                    current_messages.append({
                        "role": "tool", 
                        "tool_call_id": tool_call.id, 
                        "content": f"{res}。请直接复述结果，不要修改数字！"
                    })
                
                # 防止输出代码格式
                current_messages.append({"role": "system", "content": "请直接用自然语言回答，千万不要在回复中输出任何工具调用的格式或代码！"})
                
                final_res = client.chat.completions.create(model="glm-4-flash", messages=current_messages)
                ans = final_res.choices[0].message.content
            else:
                ans = response_msg.content
                
            st.session_state.messages.append({"role": "assistant", "content": ans})
            with st.chat_message("assistant"):
                st.markdown(ans)
                
        except Exception as e:
            st.error(f"大模型抽风了，请再试一次。错误：{e}")