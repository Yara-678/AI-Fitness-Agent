import streamlit as st
import json
import os
from openai import OpenAI
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from tool import calc_calories_engine # 注意：这里引入了新的通用引擎名字

st.set_page_config(page_title="全能 AI 私教", page_icon="🏋️")
st.title("🏋️ 全能 AI 私教 ")

try:
    api_key = st.secrets["ZHIPU_API_KEY"]
except:
    with st.sidebar:
        st.header("设置")
        api_key = st.text_input("请输入智谱 API Key", type="password")

if not api_key:
    st.info("请先在左侧输入 API Key！")
    st.stop()

client = OpenAI(
    api_key=api_key, 
    base_url="https://open.bigmodel.cn/api/paas/v4/" 
)

# ================= 1. TF-IDF 本地向量检索 =================
@st.cache_resource(show_spinner="正在构建本地向量索引...")
def init_rag_engine():
    try:
        if not os.path.exists("data/book.md"): return None, None, []
        with open("data/book.md", "r", encoding="utf-8") as f:
            text = f.read()
        paragraphs = [p.strip() for p in text.split("\n\n") if len(p.strip()) > 10]
        vectorizer = TfidfVectorizer()
        tfidf_matrix = vectorizer.fit_transform(paragraphs)
        return vectorizer, tfidf_matrix, paragraphs
    except Exception as e:
        return None, None, []

def vector_search(query, top_k=2):
    vectorizer, tfidf_matrix, paragraphs = init_rag_engine()
    if vectorizer is None or tfidf_matrix is None: return ""
    query_vec = vectorizer.transform([query])
    similarities = cosine_similarity(query_vec, tfidf_matrix).flatten()
    top_indices = similarities.argsort()[-top_k:][::-1]
    if similarities[top_indices[0]] > 0.05:
        return "\n".join([paragraphs[i] for i in top_indices])
    return ""
# =======================================================

# 👇 终极武器：只定义参数，让大模型自己当专家算 METs
tools = [
    {
        "type": "function", 
        "function": {
            "name": "calc_calories_engine", 
            "description": "底层热量计算器。你（大模型）必须先根据用户的运动描述，利用你自带的专业运动医学知识，估算出合理的 METs（代谢当量）系数，然后调用此工具。", 
            "parameters": {
                "type": "object", 
                "properties": {
                    "mets": {
                        "type": "number", 
                        "description": "代谢当量。例如：慢跑约9.8，游泳约8.0，瑜伽约2.5。如果用户提到坡度，请在基础METs上每度增加0.15。"
                    }, 
                    "duration_min": {"type": "number", "description": "运动时长（分钟）"}, 
                    "weight": {"type": "number", "description": "体重（kg）"}
                }, 
                "required": ["mets", "duration_min", "weight"]
            }
        }
    }
]

if "messages" not in st.session_state:
    st.session_state.messages = []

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
        context = vector_search(prompt)
        system_prompt = (
            f"你是一个专业的健身和营养教练。请优先根据以下参考资料回答问题：\n{context}\n\n"
            f"【最高指令】：\n"
            f"1. 如果用户询问运动消耗，你必须调用 calc_calories_engine 工具，并自己填入正确的 METs 系数！\n"
            f"2. 如果用户询问食物的热量，请直接使用你自带的常识估算。"
        )
        current_messages = [{"role": "system", "content": system_prompt}] + st.session_state.messages

        try:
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
                    if tool_call.function.name == "calc_calories_engine":
                        # 👇 直接拿大模型自己算好的 mets 去计算，无任何正则干预！
                        res = calc_calories_engine(
                            args.get("mets", 4.0), 
                            args.get("duration_min", 30), 
                            args.get("weight", 70)
                        )
                    
                    st.success(f"📊 数据核对：{res}")
                    
                    current_messages.append({
                        "role": "tool", 
                        "tool_call_id": tool_call.id, 
                        "content": f"{res}。请直接复述结果，不要修改数字！"
                    })
                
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